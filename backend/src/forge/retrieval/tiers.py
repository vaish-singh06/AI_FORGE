"""Source tiers from ``backend/config/source_tiers.yaml`` (M3 P4, ADR-014 D14).

The file is read-only configuration, validated when the app or worker starts: an invalid file
stops start-up with a message naming the problem (AC-P4.2). Order of matching, first wins:

1. ``paths``: host + path prefix (``*`` = one segment). Tied to a host, so ``evil.com/pricing``
   gains nothing;
2. ``exact``: the host itself, ``www.`` ignored. Subdomains do not inherit;
3. ``suffix``: ``*.gov`` matches ``nasa.gov`` and ``a.nasa.gov`` at a label boundary only;
4. otherwise ``T4``.

Hosts are compared label by label after lower-casing and IDNA, so a look-alike such as
``docs.python.org.evil.com`` is ``T4`` (AC-P4.3). The matching rule is returned for
``sources.tier_rule``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

DEFAULT_TIERS_FILE = Path(__file__).resolve().parents[3] / "config" / "source_tiers.yaml"
Tier = Literal["T1", "T2", "T3", "T4"]
_LABEL = r"(?!-)[a-z0-9-]{1,63}(?<!-)"
_HOST = re.compile(rf"^{_LABEL}(\.{_LABEL})+$")
_SUFFIX = re.compile(rf"^\*\.{_LABEL}(\.{_LABEL})*$")
_PATH = re.compile(r"^/([A-Za-z0-9._~\-]+|\*)?(/([A-Za-z0-9._~\-]+|\*))*$")


class TierConfigError(RuntimeError):
    """The tier file is missing or invalid. Start-up stops with this message."""


def _host(value: str) -> str:
    value = value.strip().lower()
    if not _HOST.match(value):
        raise ValueError(f"{value!r} is not a host name (no scheme, path or port)")
    return value


class _PathRule(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    host: str
    path: Annotated[str, Field(min_length=1, max_length=200)]
    tier: Tier

    @field_validator("host")
    @classmethod
    def _valid_host(cls, v: str) -> str:
        return _host(v)

    @field_validator("path")
    @classmethod
    def _valid_path(cls, v: str) -> str:
        if not _PATH.match(v) or v == "/":
            raise ValueError(f"{v!r} is not a path prefix like /pricing or /*/*/issues")
        return v.rstrip("/")


class _TierFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    version: Literal[1]
    exact: dict[Tier, list[str]] = Field(default_factory=dict)
    suffix: dict[Tier, list[str]] = Field(default_factory=dict)
    paths: list[_PathRule] = Field(default_factory=list)

    @field_validator("exact")
    @classmethod
    def _valid_exact(cls, v: dict[Tier, list[str]]) -> dict[Tier, list[str]]:
        return {tier: [_host(h) for h in hosts] for tier, hosts in v.items()}

    @field_validator("suffix")
    @classmethod
    def _valid_suffix(cls, v: dict[Tier, list[str]]) -> dict[Tier, list[str]]:
        out: dict[Tier, list[str]] = {}
        for tier, items in v.items():
            for s in items:
                if not _SUFFIX.match(s.strip().lower()):
                    raise ValueError(f"{s!r} is not a suffix like *.gov or *.ac.in")
            out[tier] = [s.strip().lower() for s in items]
        return out


@dataclass(frozen=True)
class SourceTiers:
    exact: dict[str, tuple[str, str]]  # host → (tier, rule)
    suffix: tuple[tuple[str, str, str], ...]  # (".gov", tier, rule), longest first
    paths: dict[str, tuple[tuple[tuple[str, ...], str, str], ...]]  # host → (segments, tier, rule)

    def classify(self, url: str) -> tuple[str, str]:
        """``(tier, rule)`` for a URL. Unknown or unparsable → ``("T4", "default")``."""
        try:
            parts = urlsplit(url)
            host = (parts.hostname or "").rstrip(".")
            host = host.encode("idna").decode("ascii").lower()
        except (ValueError, UnicodeError):
            return "T4", "default"
        if not host:
            return "T4", "default"
        bare = host.removeprefix("www.")
        segments = tuple(s for s in parts.path.split("/") if s)
        for prefix, tier, rule in self.paths.get(bare, ()):
            if len(segments) >= len(prefix) and all(
                p in ("*", s) for p, s in zip(prefix, segments, strict=False)
            ):
                return tier, rule
        if bare in self.exact:
            return self.exact[bare]
        for ending, tier, rule in self.suffix:
            if bare.endswith(ending):
                return tier, rule
        return "T4", "default"


def parse_tiers(text: str, *, source: str = "source_tiers.yaml") -> SourceTiers:
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise TierConfigError(f"{source}: not valid YAML ({exc})") from exc
    if not isinstance(raw, dict):
        raise TierConfigError(f"{source}: expected a mapping with version, exact, suffix, paths")
    try:
        cfg = _TierFile.model_validate(raw)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(x) for x in first["loc"])
        raise TierConfigError(f"{source}: {where}: {first['msg']}") from exc
    exact: dict[str, tuple[str, str]] = {}
    for tier, hosts in cfg.exact.items():
        for h in hosts:
            bare = h.removeprefix("www.")
            if bare in exact:
                raise TierConfigError(f"{source}: {bare} is listed twice (in {exact[bare][0]})")
            exact[bare] = (tier, f"exact:{bare}")
    suffixes: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    for tier, items in cfg.suffix.items():
        for s in items:
            if s in seen:
                raise TierConfigError(f"{source}: suffix {s} is listed twice")
            seen.add(s)
            suffixes.append((s[1:], tier, f"suffix:{s}"))  # "*.gov" → ".gov"
    suffixes.sort(key=lambda x: -len(x[0]))  # most specific first
    paths: dict[str, list[tuple[tuple[str, ...], str, str]]] = {}
    for r in cfg.paths:
        segs = tuple(s for s in r.path.split("/") if s)
        paths.setdefault(r.host.removeprefix("www."), []).append(
            (segs, r.tier, f"path:{r.host}{r.path}")
        )
    for rules in paths.values():
        rules.sort(key=lambda x: -len(x[0]))  # longest prefix first
    return SourceTiers(exact, tuple(suffixes), {h: tuple(v) for h, v in paths.items()})


@lru_cache(maxsize=4)
def load_tiers(path: Path = DEFAULT_TIERS_FILE) -> SourceTiers:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise TierConfigError(f"Cannot read source tiers file {path}: {exc.strerror}") from exc
    return parse_tiers(text, source=str(path))


def is_evidence(tier: str, status: str, *, include_t4: bool = False) -> bool:
    """Whether a source counts as evidence for M4: usable text and, by default, not T4."""
    return status == "ok" and (include_t4 or tier != "T4")

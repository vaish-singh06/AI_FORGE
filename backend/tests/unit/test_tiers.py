"""M3 P4: source tiers (AC-P4.1 to AC-P4.3)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from forge.core.config import Settings
from forge.retrieval.tiers import (
    DEFAULT_TIERS_FILE,
    TierConfigError,
    is_evidence,
    load_tiers,
    parse_tiers,
)

SMALL = """
version: 1
exact:
  T1: [docs.python.org, www.postgresql.org]
  T2: [github.com]
  T3: [stackoverflow.com]
suffix:
  T1: ["*.gov", "*.ac.in"]
  T3: ["*.github.io"]
paths:
  - {host: github.com, path: /pricing, tier: T1}
  - {host: github.com, path: /*/*/issues, tier: T3}
"""


@pytest.mark.parametrize(
    ("url", "tier", "rule"),
    [
        # exact (www. ignored both ways), subdomains do not inherit
        ("https://docs.python.org/3/library/", "T1", "exact:docs.python.org"),
        ("https://www.docs.python.org/3/", "T1", "exact:docs.python.org"),
        ("https://postgresql.org/docs/", "T1", "exact:postgresql.org"),
        ("https://DOCS.Python.ORG./x", "T1", "exact:docs.python.org"),
        ("https://mail.docs.python.org/", "T4", "default"),
        # suffix at a label boundary
        ("https://nasa.gov/", "T1", "suffix:*.gov"),
        ("https://data.nasa.gov/a", "T1", "suffix:*.gov"),
        ("https://iitb.ac.in/", "T1", "suffix:*.ac.in"),
        ("https://someone.github.io/post", "T3", "suffix:*.github.io"),
        # path rules beat the host's exact rule; "*" is one segment
        ("https://github.com/pricing", "T1", "path:github.com/pricing"),
        ("https://github.com/pricing/teams", "T1", "path:github.com/pricing"),
        ("https://github.com/a/b/issues/12", "T3", "path:github.com/*/*/issues"),
        ("https://github.com/a/issues", "T2", "exact:github.com"),
        ("https://github.com/pricingx", "T2", "exact:github.com"),
        ("https://github.com/a/b", "T2", "exact:github.com"),
        ("https://stackoverflow.com/q/1", "T3", "exact:stackoverflow.com"),
        ("https://unknown.example/", "T4", "default"),
    ],
)
def test_each_rule_type_and_the_rule_is_recorded(url: str, tier: str, rule: str) -> None:
    assert parse_tiers(SMALL).classify(url) == (tier, rule)  # AC-P4.1


@pytest.mark.parametrize(
    "url",
    [
        "https://docs.python.org.evil.com/",  # look-alike: real name as a prefix
        "https://evil-docs.python.org.example/",
        "https://docspython.org/",
        "https://notgov/",
        "https://gov.evil.com/",
        "https://nasagov.com/",
        "https://evil.com/pricing",  # path rules are tied to their host
        "https://evilgithub.com/pricing",
        "https://github.com.evil.com/pricing",
        "https://docs.pyth\u03bfn.org/",  # Greek omicron (IDNA xn--...), not docs.python.org
        "https://user@docs.python.org.evil.com/",
        "not a url",
        "https://[::1]/",
    ],
)
def test_look_alikes_get_t4(url: str) -> None:  # AC-P4.3
    tier, _ = parse_tiers(SMALL).classify(url)
    assert tier == "T4"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("version: 1\nexact: [oops", "not valid YAML"),
        ("- just a list", "expected a mapping"),
        ("version: 2", "version"),
        ("version: 1\nexact:\n  T5: [a.com]", "exact"),
        ("version: 1\nexact:\n  T1: [https://a.com/x]", "not a host name"),
        ("version: 1\nexact:\n  T1: [a.com]\n  T2: [a.com]", "listed twice"),
        ("version: 1\nsuffix:\n  T1: [gov]", "not a suffix"),
        ("version: 1\npaths:\n  - {host: a.com, path: pricing, tier: T1}", "path prefix"),
        ("version: 1\npaths:\n  - {host: a.com, path: /p, tier: T1, x: 1}", "paths"),
        ("version: 1\nsurprise: true", "surprise"),
    ],
)
def test_invalid_file_gives_a_clear_error(text: str, message: str) -> None:  # AC-P4.2
    with pytest.raises(TierConfigError, match=message):
        parse_tiers(text)


def test_invalid_file_stops_app_and_worker_start_up(
    tmp_path: Path, make_settings: Callable[..., Settings]
) -> None:
    from forge.main import create_app
    from forge.worker.loop import Worker

    bad = tmp_path / "tiers.yaml"
    bad.write_text("version: 1\nexact:\n  T1: [not a host]\n")
    settings = make_settings(source_tiers_file=bad)
    with pytest.raises(TierConfigError, match=r"tiers\.yaml: exact: .*not a host name"):
        create_app(settings)
    with pytest.raises(TierConfigError):
        Worker(None, settings)  # type: ignore[arg-type]
    missing = make_settings(source_tiers_file=tmp_path / "nope.yaml")
    with pytest.raises(TierConfigError, match="Cannot read"):
        create_app(missing)


def test_shipped_file_is_valid_and_sized() -> None:
    tiers = load_tiers(DEFAULT_TIERS_FILE)
    assert len(tiers.exact) >= 150  # starter list (~150 domains)
    assert tiers.classify("https://developer.mozilla.org/en-US/docs/Web")[0] == "T1"
    assert tiers.classify("https://news.ycombinator.com/item?id=1")[0] == "T3"
    assert tiers.classify("https://www.reddit.com/r/selfhosted/")[0] == "T3"
    assert tiers.classify("https://pypi.org/project/x/")[0] == "T2"
    assert tiers.classify("https://stripe.com/pricing")[0] == "T1"


def test_tiers_are_not_editable_through_the_api(
    make_settings: Callable[..., Settings],
) -> None:  # AC-P4.3
    from fastapi.routing import APIRoute

    from forge.main import create_app

    app = create_app(make_settings())
    for route in app.routes:
        if isinstance(route, APIRoute) and "tier" in route.path.lower():
            assert route.methods <= {"GET", "HEAD"}, route.path
    write_bodies = [
        r.body_field.type_
        for r in app.routes  # type: ignore[union-attr]
        if isinstance(r, APIRoute) and r.body_field is not None
    ]
    for model in write_bodies:
        fields = getattr(model, "model_fields", {})
        assert "tier" not in fields and "tier_rule" not in fields, model


def test_t4_is_not_evidence_by_default() -> None:
    assert is_evidence("T1", "ok") and is_evidence("T3", "ok")
    assert not is_evidence("T4", "ok")
    assert is_evidence("T4", "ok", include_t4=True)
    assert not is_evidence("T1", "unavailable")

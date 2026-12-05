"""Snapshot store, per-run reuse, fetch budget and replay (M3 P3, ADR-014 D7-D12).

A run asks for pages through one :class:`RunRetriever`. For each URL:

1. normalise it (lower-case host, no default port, no fragment, no tracking parameters, sorted
   query), so ``…?utm_source=x#top`` and the plain URL are the same page;
2. already used in this run → the same source, no request (D9);
3. fetched by anyone in the last 7 days → reuse that public fetch, no request, no budget (D10);
4. otherwise take one unit of the run's fetch budget (atomic ``UPDATE … WHERE fetches_used <
   fetch_budget``). None left → a typed ``refused: budget`` outcome, one ``budget_exhausted``
   event per run, and the caller carries on with what it has (D12);
5. fetch (robots, SSRF checks, per-domain limit: :mod:`forge.retrieval.pages`). A refusal
   gives the unit back and writes a ``fetch_refused`` event; nothing is stored;
6. store: the snapshot under ``sha256(text)`` (same text, same row), its numbered paragraphs,
   the source row (metadata, tier) and the run link; event ``source_added``.

Only public, unauthenticated fetches go through here. A user's uploads and M2 inputs never do,
so cross-run reuse can never hand one user's private text to another (AC-P3.6).

Replay (AC-P3.5): a :class:`Recording` captures searches and page outcomes; in replay the
retriever reads only the recording and never opens a socket.
"""

from __future__ import annotations

import asyncio
import itertools
import json
import re
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal, Protocol
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import delete, exists, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from forge.core.logging import get_logger
from forge.models import Run
from forge.models.evidence import (
    ClaimSource,
    RunSource,
    Snapshot,
    SnapshotParagraph,
    Source,
)
from forge.pipeline.events import emit
from forge.retrieval.extract import PageText
from forge.retrieval.pages import PageOutcome
from forge.retrieval.text import normalise, sha256_text, word_count
from forge.retrieval.tiers import load_tiers

log = get_logger("forge.retrieval.store")

REUSE_WINDOW = timedelta(days=7)
MAX_URL = 2048
_DEFAULT_PORTS = {"http": 80, "https": 443}
_TRACKING_PREFIXES = ("utm_",)
_TRACKING_NAMES = frozenset(
    {"gclid", "fbclid", "dclid", "msclkid", "mc_cid", "mc_eid", "igshid", "yclid", "_ga", "ref_src"}
)


class BadURLError(ValueError):
    pass


def normalise_url(url: str) -> str:
    """Canonical form used for in-run and cross-run reuse. Raises :class:`BadURLError`."""
    raw = url.strip()
    if len(raw) > MAX_URL:
        raise BadURLError("URL too long")
    try:
        parts = urlsplit(raw)
        port = parts.port
    except ValueError as exc:
        raise BadURLError("not a valid URL") from exc
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").rstrip(".")
    if scheme not in _DEFAULT_PORTS or not host:
        raise BadURLError("only http(s) URLs are allowed")
    if parts.username or parts.password:
        raise BadURLError("URLs with credentials are not allowed")
    netloc = host if port in (None, _DEFAULT_PORTS[scheme]) else f"{host}:{port}"
    if ":" in host and not host.startswith("["):  # IPv6 literal
        netloc = f"[{host}]" if port in (None, _DEFAULT_PORTS[scheme]) else f"[{host}]:{port}"
    query = sorted(
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith(_TRACKING_PREFIXES) and k.lower() not in _TRACKING_NAMES
    )
    path = parts.path or "/"
    return urlunsplit((scheme, netloc, path, urlencode(query), ""))


# ---- paragraphs (AC-P3.4) -------------------------------------------------------------------
@dataclass(frozen=True)
class Para:
    n: int
    text: str
    char_start: int
    char_end: int


MAX_PARAGRAPH = 1200
_MIN_SPLIT = 400
_SENTENCE_END = re.compile(r"[.!?][)\"'\u201d\u2019]*\s+")


def _blocks(text: str) -> list[tuple[int, int]]:
    """Spans at blank lines; each separator belongs to the block before it."""
    spans: list[tuple[int, int]] = []
    start = 0
    while start < len(text):
        sep = text.find("\n\n", start)
        end = len(text) if sep == -1 else sep + 2
        while end < len(text) and text[end] == "\n":
            end += 1
        spans.append((start, end))
        start = end
    return spans


def _heading_cuts(text: str, start: int, end: int) -> list[int]:
    """Cut points so that every Markdown heading line is its own paragraph."""
    cuts: list[int] = []
    pos = start
    while pos < end:
        nl = text.find("\n", pos, end)
        line_end = end if nl == -1 else nl + 1
        if text.startswith("#", pos):
            cuts.extend(c for c in (pos, line_end) if start < c < end)
        pos = line_end
    return sorted(set(cuts))


def _length_cuts(text: str, start: int, end: int) -> list[int]:
    """Cut points so no piece is longer than MAX_PARAGRAPH: after a sentence end between
    _MIN_SPLIT and MAX_PARAGRAPH, else after the last space, else hard at MAX_PARAGRAPH."""
    cuts: list[int] = []
    pos = start
    while end - pos > MAX_PARAGRAPH:
        window = text[pos + _MIN_SPLIT : pos + MAX_PARAGRAPH]
        ends = [m.end() for m in _SENTENCE_END.finditer(window)]
        if ends:
            cut = pos + _MIN_SPLIT + ends[-1]
        else:
            space = window.rfind(" ")
            cut = pos + _MIN_SPLIT + space + 1 if space != -1 else pos + MAX_PARAGRAPH
        cuts.append(cut)
        pos = cut
    return cuts


def split_paragraphs(text: str) -> list[Para]:
    """Paragraphs p1, p2 … (ADR-014 D11): at blank lines; every heading is its own paragraph;
    a block longer than ~1,200 characters is split at a sentence end. The ``[char_start,
    char_end)`` spans cover ``text`` with no gaps or overlaps (separators belong to the piece
    before them); a paragraph's ``text`` is its span without trailing whitespace."""
    out: list[Para] = []
    pending: int | None = None  # start of leading whitespace not yet given to a paragraph
    for b_start, b_end in _blocks(text):
        points = [b_start, *_heading_cuts(text, b_start, b_end), b_end]
        for a, b in itertools.pairwise(points):
            inner = [a, *_length_cuts(text, a, b), b]
            for c, d in itertools.pairwise(inner):
                body = text[c:d].rstrip()
                if body.strip():
                    out.append(Para(len(out) + 1, body, c if pending is None else pending, d))
                    pending = None
                elif out:  # whitespace only: extend the previous span, keep coverage exact
                    last = out[-1]
                    out[-1] = Para(last.n, last.text, last.char_start, d)
                elif pending is None:
                    pending = c
    return out


# ---- page sources: live, recording, replay --------------------------------------------------
class PageSource(Protocol):
    async def fetch(self, url: str) -> PageOutcome: ...


@dataclass
class Recording:
    """Searches and page outcomes of one retrieval session, as JSON (fixtures/retrieval)."""

    searches: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    pages: dict[str, dict[str, Any]] = field(default_factory=dict)

    def add_page(self, normalised: str, outcome: PageOutcome) -> None:
        data = asdict(outcome)
        if outcome.page is not None and outcome.page.published_at is not None:
            data["page"]["published_at"] = outcome.page.published_at.isoformat()
        self.pages[normalised] = data

    def page(self, normalised: str) -> PageOutcome | None:
        data = self.pages.get(normalised)
        if data is None:
            return None
        page = data.get("page")
        text = None
        if page is not None:
            published = page.get("published_at")
            text = PageText(**(page | {"published_at": date.fromisoformat(published)
                                       if published else None}))  # fmt: skip
        return PageOutcome(**(data | {"page": text}))

    def add_search(self, query_sha256: str, results: list[dict[str, Any]]) -> None:
        self.searches[query_sha256] = results

    def search(self, query_sha256: str) -> list[dict[str, Any]] | None:
        return self.searches.get(query_sha256)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        body = {"searches": self.searches, "pages": self.pages}
        path.write_text(json.dumps(body, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> Recording:
        body = json.loads(path.read_text(encoding="utf-8"))
        return cls(searches=body.get("searches", {}), pages=body.get("pages", {}))


class RecordingPages:
    """Live fetches, each outcome also written to the recording."""

    def __init__(self, live: PageSource, recording: Recording) -> None:
        self._live = live
        self.recording = recording

    async def fetch(self, url: str) -> PageOutcome:
        outcome = await self._live.fetch(url)
        self.recording.add_page(normalise_url(url), outcome)
        return outcome


class ReplayPages:
    """Serves only what was recorded; anything else is ``unavailable: not_recorded``."""

    def __init__(self, recording: Recording) -> None:
        self.recording = recording

    async def fetch(self, url: str) -> PageOutcome:
        outcome = self.recording.page(normalise_url(url))
        if outcome is None:
            return PageOutcome(url, "unavailable", "not_recorded", "Not in the recording.")
        return outcome


# ---- the per-run retriever ------------------------------------------------------------------
@dataclass(frozen=True)
class SourceOutcome:
    """What a caller gets back for one URL."""

    url: str
    status: Literal["ok", "unavailable", "refused"]
    reason: str | None = None
    message: str = ""
    source_id: uuid.UUID | None = None
    snapshot_id: str | None = None
    cached: bool = False


TierFn = Callable[[str], tuple[str, str]]


def _default_tiers(url: str) -> tuple[str, str]:
    return load_tiers().classify(url)


class RunRetriever:
    """Fetch pages for one run. Network fetches run in parallel; database work is serialised
    on the run's session (one ``AsyncSession`` cannot run two statements at once)."""

    def __init__(
        self,
        db: AsyncSession,
        run_id: uuid.UUID,
        pages: PageSource,
        *,
        tier_for: TierFn = _default_tiers,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        commit_each: bool = False,
    ) -> None:
        self.db = db
        #: Commit after every database step (M4): the run row's lock from the budget update is
        #: then held for one statement, not for the whole page fetch, so parallel scouts and
        #: the gateway's cost updates never wait on it.
        self.commit_each = commit_each
        self.run_id = run_id
        self.pages = pages
        self.tier_for = tier_for
        self.now = now
        self.http_fetches = 0
        self._db_lock = asyncio.Lock()
        self._url_locks: dict[str, asyncio.Lock] = {}

    async def get(self, url: str) -> SourceOutcome:
        try:
            key = normalise_url(url)
        except BadURLError as exc:
            async with self._db_lock:
                await self._refused_event(url, "bad_url")
                await self._step_done()
            return SourceOutcome(url, "refused", "bad_url", str(exc))
        lock = self._url_locks.setdefault(key, asyncio.Lock())
        async with lock:  # the same page asked for twice at once → fetched once
            return await self._get(url, key)

    async def get_many(self, urls: list[str]) -> list[SourceOutcome]:
        return list(await asyncio.gather(*(self.get(u) for u in urls)))

    async def _get(self, url: str, key: str) -> SourceOutcome:
        async with self._db_lock:
            linked = await self._linked(url, key)
            if linked is not None:
                return linked
            cached = await self._recent(key)
            if cached is not None:
                reused = await self._link(url, key, cached, cached=True)
                await self._step_done()
                return reused
            if not await self._take_budget():
                refusal = await self._budget_refusal(url)
                await self._step_done()
                return refusal
            await self._step_done()
        outcome = await self.pages.fetch(url)
        async with self._db_lock:
            if outcome.status == "refused":
                await self._give_back_budget()
                await self._refused_event(url, outcome.reason or "refused")
                await self._step_done()
                return SourceOutcome(url, "refused", outcome.reason, outcome.message)
            self.http_fetches += 1
            source = await self._store(url, key, outcome)
            linked_new = await self._link(url, key, source, cached=False)
            await self._step_done()
            return linked_new

    async def _step_done(self) -> None:
        if self.commit_each:
            await self.db.commit()

    # -- database steps (called with _db_lock held) --
    async def _linked(self, url: str, key: str) -> SourceOutcome | None:
        row = (
            await self.db.execute(
                select(RunSource, Source)
                .join(Source, Source.id == RunSource.source_id)
                .where(RunSource.run_id == self.run_id, RunSource.normalised_url == key)
            )
        ).first()
        if row is None:
            return None
        _link, source = row
        return self._outcome(url, source, cached=True)

    async def _recent(self, key: str) -> Source | None:
        since = self.now() - REUSE_WINDOW
        return await self.db.scalar(
            select(Source)
            .where(
                Source.normalised_url == key,
                Source.fetched_at >= since,
                Source.status == "ok",
            )
            .order_by(Source.fetched_at.desc())
            .limit(1)
        )

    async def _take_budget(self) -> bool:
        taken = await self.db.scalar(
            update(Run)
            .where(Run.id == self.run_id, Run.fetches_used < Run.fetch_budget)
            .values(fetches_used=Run.fetches_used + 1)
            .returning(Run.fetches_used)
        )
        return taken is not None

    async def _give_back_budget(self) -> None:
        await self.db.execute(
            update(Run)
            .where(Run.id == self.run_id, Run.fetches_used > 0)
            .values(fetches_used=Run.fetches_used - 1)
        )

    async def _budget_refusal(self, url: str) -> SourceOutcome:
        from forge.models import RunEvent  # local: avoid a cycle at import time

        already = await self.db.scalar(
            select(
                exists().where(RunEvent.run_id == self.run_id, RunEvent.type == "budget_exhausted")
            )
        )
        if not already:
            budget = await self.db.scalar(select(Run.fetch_budget).where(Run.id == self.run_id))
            await emit(
                self.db,
                self.run_id,
                "budget_exhausted",
                message=f"Fetch budget of {budget} pages used up; continuing with what we have.",
                data={"fetch_budget": budget},
            )
        log.info("fetch_refused", reason="budget")
        return SourceOutcome(
            url, "refused", "budget", "The run's fetch budget is used up; page not fetched."
        )

    async def _refused_event(self, url: str, reason: str) -> None:
        await emit(
            self.db,
            self.run_id,
            "fetch_refused",
            message=f"Not fetched ({reason}).",
            data={"url": url[:MAX_URL], "reason": reason},
        )

    async def _store(self, url: str, key: str, outcome: PageOutcome) -> Source:
        page = outcome.page
        snapshot_id: str | None = None
        if outcome.status == "ok" and page is not None and page.text:
            text = normalise(page.text)
            snapshot_id = sha256_text(text)
            await self._save_snapshot(snapshot_id, text)
        tier, rule = self.tier_for(outcome.final_url or url)
        source = Source(
            url=url[:MAX_URL],
            normalised_url=key,
            final_url=outcome.final_url[:MAX_URL] if outcome.final_url else None,
            fetched_at=self.now(),
            http_status=outcome.http_status,
            title=(page.title[:500] if page and page.title else None),
            author=(page.author[:300] if page and page.author else None),
            published_at=page.published_at if page else None,
            date_source=page.date_source if page else "unknown",
            extractor=page.extractor if page else None,
            tier=tier,
            tier_rule=rule[:200],
            status="ok" if snapshot_id else "unavailable",
            reason=None if snapshot_id else (outcome.reason or "no_text")[:40],
            snapshot_id=snapshot_id,
        )
        self.db.add(source)
        await self.db.flush()
        return source

    async def _save_snapshot(self, snapshot_id: str, text: str) -> None:
        inserted = await self.db.scalar(
            insert(Snapshot)
            .values(id=snapshot_id, text=text, word_count=word_count(text))
            .on_conflict_do_nothing(index_elements=["id"])
            .returning(Snapshot.id)
        )
        if inserted is None:  # same text already stored, with its paragraphs
            return
        paras = split_paragraphs(text)
        if paras:
            rows = [
                {"snapshot_id": snapshot_id, "n": p.n, "text": p.text,
                 "char_start": p.char_start, "char_end": p.char_end}
                for p in paras
            ]  # fmt: skip
            await self.db.execute(insert(SnapshotParagraph), rows)

    async def _link(self, url: str, key: str, source: Source, *, cached: bool) -> SourceOutcome:
        self.db.add(
            RunSource(run_id=self.run_id, source_id=source.id, normalised_url=key, cached=cached)
        )
        await self.db.flush()
        await emit(
            self.db,
            self.run_id,
            "source_added",
            message=(source.title or source.normalised_url)[:200],
            data={
                "source_id": str(source.id),
                "url": source.url,
                "status": source.status,
                "reason": source.reason,
                "tier": source.tier,
                "cached": cached,
                "snapshot_id": source.snapshot_id,
            },
        )
        return self._outcome(url, source, cached=cached)

    @staticmethod
    def _outcome(url: str, source: Source, *, cached: bool) -> SourceOutcome:
        status: Literal["ok", "unavailable"] = "ok" if source.status == "ok" else "unavailable"
        return SourceOutcome(
            url,
            status,
            source.reason,
            "" if status == "ok" else f"Page unavailable ({source.reason}).",
            source_id=source.id,
            snapshot_id=source.snapshot_id,
            cached=cached,
        )


# ---- retention (ADR-014 D10) ----------------------------------------------------------------
async def purge_unlinked(db: AsyncSession, now: datetime | None = None) -> tuple[int, int]:
    """Delete sources older than 7 days that no run uses, then snapshots nothing points to.
    Returns (sources, snapshots) deleted."""
    cutoff = (now or datetime.now(UTC)) - REUSE_WINDOW
    linked = select(RunSource.id).where(RunSource.source_id == Source.id)
    sources = await db.execute(
        delete(Source).where(Source.fetched_at < cutoff, ~exists(linked)).returning(Source.id)
    )
    n_sources = len(sources.all())
    used_by_source = select(Source.id).where(Source.snapshot_id == Snapshot.id)
    used_by_claim = select(ClaimSource.id).where(ClaimSource.snapshot_id == Snapshot.id)
    snaps = await db.execute(
        delete(Snapshot)
        .where(Snapshot.created_at < cutoff, ~exists(used_by_source), ~exists(used_by_claim))
        .returning(Snapshot.id)
    )
    n_snaps = len(snaps.all())
    if n_sources or n_snaps:
        log.info("sources_purged", sources=n_sources, snapshots=n_snaps)
    return n_sources, n_snaps

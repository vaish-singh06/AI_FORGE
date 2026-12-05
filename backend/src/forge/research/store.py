"""Claim store reads and writes for the research stage (D8, D16).

Every write is its own short transaction. A scout's round is written in **one** transaction
together with its checkpoint (``research_missions.round``), and every claim carries an
idempotency key, so a restarted job never writes a claim twice (AC-P5.3).
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from forge.models import Claim, ClaimSource, Contradiction, ResearchMission, Snapshot, Source
from forge.models.evidence import RunSource, SnapshotParagraph
from forge.research.checker import CheckResult, ParaSpan
from forge.research.freshness import SourceFacts, best_tier, freshness, shown_status

SF = async_sessionmaker[AsyncSession]


@dataclass(frozen=True)
class PageDoc:
    """A fetched page as a scout sees it."""

    snapshot_id: str
    source_id: uuid.UUID
    url: str
    title: str
    tier: str
    published_at: date | None
    text: str
    paragraphs: tuple[tuple[int, str], ...]
    spans: tuple[ParaSpan, ...]


@dataclass(frozen=True)
class CheckedClaim:
    mission: str
    statement: str
    kind: str
    page: PageDoc
    paragraphs: tuple[int, ...]
    quote: str
    check: CheckResult


async def load_pages(sf: SF, run_id: uuid.UUID, source_ids: Sequence[uuid.UUID]) -> list[PageDoc]:
    """Pages for sources this run linked, in the order asked. Only snapshots reachable through
    the run's own ``run_sources`` are returned (AC-P3.7)."""
    if not source_ids:
        return []
    async with sf() as db:
        rows = (
            await db.execute(
                select(Source, Snapshot.text)
                .join(RunSource, RunSource.source_id == Source.id)
                .join(Snapshot, Snapshot.id == Source.snapshot_id)
                .where(RunSource.run_id == run_id, Source.id.in_(list(source_ids)))
            )
        ).all()
        snap_ids = [s.snapshot_id for s, _ in rows if s.snapshot_id]
        paras = (
            await db.execute(
                select(SnapshotParagraph)
                .where(SnapshotParagraph.snapshot_id.in_(snap_ids))
                .order_by(SnapshotParagraph.snapshot_id, SnapshotParagraph.n)
            )
        ).scalars()
        by_snap: dict[str, list[SnapshotParagraph]] = {}
        for p in paras:
            by_snap.setdefault(p.snapshot_id, []).append(p)
    found: dict[uuid.UUID, PageDoc] = {}
    for src, text in rows:
        ps = by_snap.get(src.snapshot_id or "", [])
        found[src.id] = PageDoc(
            snapshot_id=src.snapshot_id or "",
            source_id=src.id,
            url=src.final_url or src.url,
            title=src.title or "",
            tier=src.tier,
            published_at=src.published_at,
            text=text,
            paragraphs=tuple((p.n, p.text) for p in ps),
            spans=tuple(ParaSpan(p.n, p.char_start, p.char_end) for p in ps),
        )
    return [found[i] for i in source_ids if i in found]


def _claim_row(
    run_id: uuid.UUID, scout: str, key: str, c: CheckedClaim, today: date
) -> dict[str, Any]:
    facts = [SourceFacts(c.page.url, c.page.tier, c.page.published_at, c.check.verified)]
    stale, undated = freshness(c.kind, c.page.published_at, today)
    return {
        "run_id": run_id,
        "mission": c.mission,
        "scout": scout,
        "statement": c.statement[:600],
        "kind": c.kind,
        "status": shown_status(verified=c.check.verified, contradicted=False, stale=stale),
        "confidence": "low",
        "best_tier": best_tier(facts),
        "published_at": c.page.published_at,
        "stale": stale,
        "undated": undated,
        "unverified_reason": c.check.reason,
        "idem_key": key,
    }


async def write_round(
    sf: SF,
    *,
    run_id: uuid.UUID,
    mission_id: uuid.UUID,
    scout: str,
    round_: int,
    claims: Sequence[CheckedClaim],
    today: date,
    checkpoint: dict[str, Any],
) -> int:
    """Claims of one extraction call plus the scout's checkpoint, in one transaction.
    Returns how many claims were new (0 when the round was already written)."""
    new = 0
    async with sf() as db, db.begin():
        for i, c in enumerate(claims, start=1):
            key = f"{scout}:{round_}:1:{i}"
            claim_id = await db.scalar(
                insert(Claim)
                .values(**_claim_row(run_id, scout, key, c, today))
                .on_conflict_do_nothing(constraint="uq_claims_run_idem_key")
                .returning(Claim.id)
            )
            if claim_id is None:
                continue
            new += 1
            await db.execute(
                insert(ClaimSource).values(
                    claim_id=claim_id,
                    snapshot_id=c.page.snapshot_id,
                    source_id=c.page.source_id,
                    paragraphs=list(c.paragraphs),
                    cited_text=c.quote[:400],
                    start_char=c.check.start_char,
                    end_char=c.check.end_char,
                    match_score=c.check.score,
                    verified=c.check.verified,
                )
            )
        await db.execute(
            update(ResearchMission)
            .where(ResearchMission.id == mission_id)
            .values(round=round_, **checkpoint)
        )
    return new


async def set_mission(sf: SF, mission_id: uuid.UUID, **values: Any) -> None:
    async with sf() as db, db.begin():
        await db.execute(
            update(ResearchMission).where(ResearchMission.id == mission_id).values(**values)
        )


async def add_spend(
    sf: SF,
    mission_id: uuid.UUID,
    *,
    usd: Decimal,
    tokens_in: int,
    tokens_out: int,
    cache_read: int,
    pages: int,
    sources: int,
    dropped: int,
) -> None:
    async with sf() as db, db.begin():
        await db.execute(
            update(ResearchMission)
            .where(ResearchMission.id == mission_id)
            .values(
                spent_usd=ResearchMission.spent_usd + usd,
                tokens_in=ResearchMission.tokens_in + tokens_in,
                tokens_out=ResearchMission.tokens_out + tokens_out,
                cache_read_tokens=ResearchMission.cache_read_tokens + cache_read,
                pages_used=ResearchMission.pages_used + pages,
                sources_read=ResearchMission.sources_read + sources,
                dropped_claims=ResearchMission.dropped_claims + dropped,
            )
        )


# ---- post-processing reads -------------------------------------------------------------------
@dataclass
class ClaimView:
    id: uuid.UUID
    mission: str
    kind: str
    statement: str
    created_order: tuple[Any, ...]
    sources: list[tuple[ClaimSource, Source | None]]


async def live_claims(db: AsyncSession, run_id: uuid.UUID) -> list[ClaimView]:
    """Claims not merged into another, with their sources, oldest first."""
    claims = list(
        await db.scalars(
            select(Claim)
            .where(Claim.run_id == run_id, Claim.merged_into.is_(None))
            .order_by(Claim.created_at, Claim.idem_key)
        )
    )
    ids = [c.id for c in claims]
    rows = (
        await db.execute(
            select(ClaimSource, Source)
            .outerjoin(Source, Source.id == ClaimSource.source_id)
            .where(ClaimSource.claim_id.in_(ids))
        )
    ).all()
    by_claim: dict[uuid.UUID, list[tuple[ClaimSource, Source | None]]] = {}
    for cs, src in rows:
        by_claim.setdefault(cs.claim_id, []).append((cs, src))
    return [
        ClaimView(
            c.id, c.mission, c.kind, c.statement, (c.created_at, c.idem_key), by_claim.get(c.id, [])
        )
        for c in claims
    ]


async def add_contradiction(
    db: AsyncSession,
    run_id: uuid.UUID,
    a: uuid.UUID,
    b: uuid.UUID,
    *,
    mission: str | None,
    reason: str,
    detected_by: str,
) -> bool:
    lo, hi = sorted((a, b), key=str)
    if str(lo) == str(hi):
        return False
    # Postgres compares UUIDs bytewise, which matches their hex string order.
    added = await db.scalar(
        insert(Contradiction)
        .values(
            run_id=run_id,
            claim_a_id=lo,
            claim_b_id=hi,
            mission=mission,
            reason=reason[:300],
            detected_by=detected_by,
        )
        .on_conflict_do_nothing(constraint="uq_contradictions_run_pair")
        .returning(Contradiction.id)
    )
    return added is not None

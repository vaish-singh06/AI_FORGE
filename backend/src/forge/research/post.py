"""After the scouts: deduplicate, find contradictions, set confidence and status (D9-D12).

Every step is idempotent, so a resumed job can run it again: merged claims are skipped,
contradiction pairs are unique, statuses are recomputed from the sources.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import select, update

from forge.contracts.research import ConflictList, DedupVerdicts
from forge.gateway.providers.base import Document
from forge.models import Claim, ClaimSource, Contradiction
from forge.research.freshness import (
    SourceFacts,
    best_tier,
    confidence,
    freshness,
    newest_date,
    shown_status,
)
from forge.research.llm import CallStats, ResearchLLM
from forge.research.similarity import Item, duplicate_pairs, rule_conflicts
from forge.research.store import SF, ClaimView, add_contradiction, live_claims

MAX_JUDGE_PAIRS = 40
MAX_CONFLICT_CLAIMS = 60


@dataclass
class PostReport:
    merged: int = 0
    contradictions: int = 0
    stats: CallStats | None = None


def _verified(v: ClaimView) -> bool:
    return any(cs.verified for cs, _ in v.sources)


def _items(views: Sequence[ClaimView]) -> list[Item]:
    return [Item(str(v.id), v.kind, v.mission, v.statement) for v in views]


class _Groups:
    """Union-find over claim IDs; the representative is the oldest claim."""

    def __init__(self, order: dict[str, tuple[Any, ...]]) -> None:
        self.parent = {k: k for k in order}
        self.order = order

    def find(self, k: str) -> str:
        while self.parent[k] != k:
            self.parent[k] = self.parent[self.parent[k]]
            k = self.parent[k]
        return k

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return
        keep, drop = sorted((ra, rb), key=lambda k: self.order[k])
        self.parent[drop] = keep


async def _judge(
    llm: ResearchLLM, views: dict[str, ClaimView], pairs: list[tuple[str, str]]
) -> list[tuple[str, str]]:
    """One batched cheap call per 40 borderline pairs: "same claim?" (D11)."""
    same: list[tuple[str, str]] = []
    for start in range(0, len(pairs), MAX_JUDGE_PAIRS):
        batch = pairs[start : start + MAX_JUDGE_PAIRS]
        listing = "\n".join(
            f"Pair {i}:\n  A: {views[a].statement}\n  B: {views[b].statement}"
            for i, (a, b) in enumerate(batch, start=1)
        )
        verdicts, _ = await llm.call(
            "dedup_judge",
            DedupVerdicts,
            f"Decide for each of the {len(batch)} pairs whether A and B state the same claim.",
            [Document(title="Claim pairs", text=listing)],
        )
        for v in verdicts.verdicts:
            if v.same and 1 <= v.pair <= len(batch):
                same.append(batch[v.pair - 1])
    return same


async def deduplicate(sf: SF, run_id: uuid.UUID, llm: ResearchLLM | None) -> int:
    """Merge near-duplicates: sources move to the oldest claim, the others get ``merged_into``.
    Only verified claims are merged (an unverified claim must not lend its words to a real one)."""
    async with sf() as db:
        views = [v for v in await live_claims(db, run_id) if _verified(v)]
    by_id = {str(v.id): v for v in views}
    merge, borderline = duplicate_pairs(_items(views))
    if borderline and llm is not None:
        merge += await _judge(llm, by_id, borderline)
    groups = _Groups({k: v.created_order for k, v in by_id.items()})
    for a, b in merge:
        groups.union(a, b)
    moved = 0
    async with sf() as db, db.begin():
        for key, view in by_id.items():
            keep = groups.find(key)
            if keep == key:
                continue
            keeper_snaps = {cs.snapshot_id for cs, _ in by_id[keep].sources}
            for cs, _ in view.sources:
                if cs.snapshot_id in keeper_snaps:
                    continue  # the kept claim already cites this page
                await db.execute(
                    update(ClaimSource)
                    .where(ClaimSource.id == cs.id)
                    .values(claim_id=uuid.UUID(keep))
                )
                keeper_snaps.add(cs.snapshot_id)
                by_id[keep].sources.append((cs, _))
            await db.execute(
                update(Claim).where(Claim.id == view.id).values(merged_into=uuid.UUID(keep))
            )
            moved += 1
    return moved


async def find_contradictions(sf: SF, run_id: uuid.UUID, llm: ResearchLLM | None) -> int:
    """Rule pass over pricing/statistics, then one model pass per mission (D12). Both claims of
    a pair stay in the store and are flagged."""
    async with sf() as db:
        views = [v for v in await live_claims(db, run_id) if _verified(v)]
    found = 0
    async with sf() as db, db.begin():
        for a, b, reason in rule_conflicts(_items(views)):
            mission = next(v.mission for v in views if str(v.id) == a)
            found += await add_contradiction(
                db,
                run_id,
                uuid.UUID(a),
                uuid.UUID(b),
                mission=mission,
                reason=reason,
                detected_by="rule",
            )
    if llm is None:
        return found
    by_mission: dict[str, list[ClaimView]] = {}
    for v in views:
        by_mission.setdefault(v.mission, []).append(v)
    for mission, group in sorted(by_mission.items()):
        group = group[:MAX_CONFLICT_CLAIMS]
        if len(group) < 2:
            continue
        listing = "\n".join(f"{i}. [{v.kind}] {v.statement}" for i, v in enumerate(group, 1))
        result, _ = await llm.call(
            "contradictions",
            ConflictList,
            f"Find pairs among these {len(group)} claims of mission {mission} that disagree.",
            [Document(title=f"Mission {mission} claims", text=listing)],
        )
        async with sf() as db, db.begin():
            for c in result.conflicts:
                if c.a == c.b or not (1 <= c.a <= len(group) and 1 <= c.b <= len(group)):
                    continue
                found += await add_contradiction(
                    db,
                    run_id,
                    group[c.a - 1].id,
                    group[c.b - 1].id,
                    mission=mission,
                    reason=c.reason,
                    detected_by="model",
                )
    return found


async def finalise(sf: SF, run_id: uuid.UUID, today: date) -> None:
    """Recompute date, freshness, tier, confidence and the shown status of every live claim."""
    async with sf() as db, db.begin():
        views = await live_claims(db, run_id)
        rows = (
            await db.execute(
                select(Contradiction.claim_a_id, Contradiction.claim_b_id).where(
                    Contradiction.run_id == run_id
                )
            )
        ).all()
        contradicted = {x for pair in rows for x in pair}
        for v in views:
            facts = [
                SourceFacts(
                    src.final_url or src.url if src else "",
                    src.tier if src else "T4",
                    src.published_at if src else None,
                    cs.verified,
                )
                for cs, src in v.sources
            ]
            verified = any(f.verified for f in facts)
            published = newest_date(facts)
            stale, undated = freshness(v.kind, published, today)
            is_contra = v.id in contradicted
            reason = None
            if not verified:
                current = await db.scalar(select(Claim.unverified_reason).where(Claim.id == v.id))
                reason = current or "quote_not_found"
            await db.execute(
                update(Claim)
                .where(Claim.id == v.id)
                .values(
                    published_at=published,
                    stale=stale,
                    undated=undated,
                    contradicted=is_contra,
                    best_tier=best_tier(facts),
                    confidence=confidence(facts) if verified else "low",
                    status=shown_status(verified=verified, contradicted=is_contra, stale=stale),
                    unverified_reason=reason,
                )
            )

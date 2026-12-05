"""Evidence viewer API (M4 P6, D20): a run's claims, contradictions and scouts.

Owner-only like every run route: another user's run, claim or contradiction is the same 404 as
a missing one. Filters are allow-listed (an unknown value is a 422). Claim text, quotes and page
titles are returned as plain strings; the browser renders them as text (AC-P6.4).
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import Field
from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from forge.api.deps import DB
from forge.api.schemas import RequestModel, ResponseModel
from forge.auth.deps import NOT_FOUND, CSRFProtected, CurrentUser, owned_run
from forge.contracts.research import (
    MISSIONS,
    ClaimKind,
    ClaimOut,
    ClaimSourceOut,
    ClaimStatus,
    Mission,
    Tier,
)
from forge.models import Claim, ClaimSource, Contradiction, ResearchMission, Source

router = APIRouter(prefix="/runs", tags=["evidence"])
PAGE_SIZE = 100


class ClaimPage(ResponseModel):
    items: list[ClaimOut]
    total: int
    offset: int
    limit: int


class ContradictionOut(ResponseModel):
    id: uuid.UUID
    mission: str | None
    reason: str
    detected_by: str
    status: str
    a: ClaimOut
    b: ClaimOut


class MissionOut(ResponseModel):
    scout: str
    missions: list[str]
    status: str
    rounds: int
    budget_usd: str
    spent_usd: str
    budget_pages: int
    pages_used: int
    sources_read: int
    claims: int
    dropped_claims: int
    questions: list[str]
    unanswered: list[str]


class ResearchSettingsIn(RequestModel):
    #: Share of the run's remaining cap per mission (0-1). Only before research starts (D15).
    budget_shares: Annotated[
        dict[Mission, Annotated[float, Field(ge=0, le=1)]], Field(max_length=6)
    ]


class ResearchSettingsOut(ResponseModel):
    budget_shares: dict[str, float]
    locked: bool


async def _claims_out(db: AsyncSession, claims: Sequence[Claim]) -> list[ClaimOut]:
    ids = [c.id for c in claims]
    rows = (
        await db.execute(
            select(ClaimSource, Source)
            .outerjoin(Source, Source.id == ClaimSource.source_id)
            .where(ClaimSource.claim_id.in_(ids))
            .order_by(ClaimSource.verified.desc(), ClaimSource.id)
        )
    ).all()
    merged = dict(
        (
            await db.execute(
                select(Claim.merged_into, func.count())
                .where(Claim.merged_into.in_(ids))
                .group_by(Claim.merged_into)
            )
        ).all()
    )
    by_claim: dict[uuid.UUID, list[ClaimSourceOut]] = {}
    for cs, src in rows:
        by_claim.setdefault(cs.claim_id, []).append(
            ClaimSourceOut(
                snapshot_id=cs.snapshot_id,
                paragraphs=list(cs.paragraphs),
                cited_text=cs.cited_text,
                start_char=cs.start_char,
                end_char=cs.end_char,
                match_score=cs.match_score,
                verified=cs.verified,
                url=(src.final_url or src.url) if src else "",
                title=(src.title or "") if src else "",
                tier=src.tier if src else "T4",
                published_at=src.published_at if src else None,
            )
        )
    return [
        ClaimOut(
            id=str(c.id),
            mission=c.mission,
            statement=c.statement,
            kind=c.kind,
            status=c.status,
            confidence=c.confidence,
            best_tier=c.best_tier,
            published_at=c.published_at,
            stale=c.stale,
            undated=c.undated,
            contradicted=c.contradicted,
            unverified_reason=c.unverified_reason,
            merged_count=merged.get(c.id, 0),
            sources=by_claim.get(c.id, [])[:20],
        )
        for c in claims
        if by_claim.get(c.id)
    ]


def _filtered(
    run_id: uuid.UUID,
    mission: Mission | None,
    status_: ClaimStatus | None,
    tier: Tier | None,
    kind: ClaimKind | None,
) -> Select[Claim]:
    q = select(Claim).where(Claim.run_id == run_id, Claim.merged_into.is_(None))
    if mission:
        q = q.where(Claim.mission == mission)
    if status_:
        q = q.where(Claim.status == status_)
    if tier:
        q = q.where(Claim.best_tier == tier)
    if kind:
        q = q.where(Claim.kind == kind)
    return q


@router.get(
    "/{run_id}/claims",
    response_model=ClaimPage,
    responses={404: {}, 422: {}},
    operation_id="listClaims",
)
async def list_claims(
    run_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
    mission: Mission | None = None,
    claim_status: Annotated[ClaimStatus | None, Query(alias="status")] = None,
    tier: Tier | None = None,
    kind: ClaimKind | None = None,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
    limit: Annotated[int, Query(ge=1, le=PAGE_SIZE)] = PAGE_SIZE,
) -> ClaimPage:
    """Claims grouped by mission (A-F), then oldest first. Merged duplicates are not listed:
    their sources are on the claim they were merged into."""
    await owned_run(db, run_id, user)
    q = _filtered(run_id, mission, claim_status, tier, kind)
    total = await db.scalar(select(func.count()).select_from(q.subquery())) or 0
    claims = list(
        await db.scalars(
            q.order_by(Claim.mission, Claim.created_at, Claim.idem_key).offset(offset).limit(limit)
        )
    )
    return ClaimPage(items=await _claims_out(db, claims), total=total, offset=offset, limit=limit)


@router.get(
    "/{run_id}/claims/{claim_id}",
    response_model=ClaimOut,
    responses={404: {}},
    operation_id="getClaim",
)
async def get_claim(run_id: uuid.UUID, claim_id: uuid.UUID, db: DB, user: CurrentUser) -> ClaimOut:
    await owned_run(db, run_id, user)
    claim = await db.scalar(select(Claim).where(Claim.id == claim_id, Claim.run_id == run_id))
    out = await _claims_out(db, [claim]) if claim else []
    if not out:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    return out[0]


@router.get(
    "/{run_id}/contradictions",
    response_model=list[ContradictionOut],
    responses={404: {}},
    operation_id="listContradictions",
)
async def list_contradictions(
    run_id: uuid.UUID, db: DB, user: CurrentUser
) -> list[ContradictionOut]:
    """Both claims of every contradiction, with their sources (TC-M4.4)."""
    await owned_run(db, run_id, user)
    rows = list(
        await db.scalars(
            select(Contradiction)
            .where(Contradiction.run_id == run_id)
            .order_by(Contradiction.mission, Contradiction.created_at)
        )
    )
    ids = {x for r in rows for x in (r.claim_a_id, r.claim_b_id)}
    claims = list(await db.scalars(select(Claim).where(Claim.id.in_(ids))))
    by_id = {uuid.UUID(c.id): c for c in await _claims_out(db, claims)}
    return [
        ContradictionOut(
            id=r.id,
            mission=r.mission,
            reason=r.reason,
            detected_by=r.detected_by,
            status=r.status,
            a=by_id[r.claim_a_id],
            b=by_id[r.claim_b_id],
        )
        for r in rows
        if r.claim_a_id in by_id and r.claim_b_id in by_id
    ]


@router.get(
    "/{run_id}/missions",
    response_model=list[MissionOut],
    responses={404: {}},
    operation_id="listResearchMissions",
)
async def list_missions(run_id: uuid.UUID, db: DB, user: CurrentUser) -> list[MissionOut]:
    await owned_run(db, run_id, user)
    rows = list(
        await db.scalars(
            select(ResearchMission)
            .where(ResearchMission.run_id == run_id)
            .order_by(ResearchMission.position)
        )
    )
    counts = dict(
        (
            await db.execute(
                select(Claim.scout, func.count())
                .where(Claim.run_id == run_id, Claim.merged_into.is_(None))
                .group_by(Claim.scout)
            )
        ).all()
    )
    return [
        MissionOut(
            scout=r.scout,
            missions=list(r.missions),
            status=r.status,
            rounds=r.round,
            budget_usd=f"{r.budget_usd:f}",
            spent_usd=f"{r.spent_usd:f}",
            budget_pages=r.budget_pages,
            pages_used=r.pages_used,
            sources_read=r.sources_read,
            claims=counts.get(r.scout, 0),
            dropped_claims=r.dropped_claims,
            questions=list(r.questions),
            unanswered=list(r.unanswered),
        )
        for r in rows
    ]


async def _research_settings(db: AsyncSession, run_id: uuid.UUID) -> ResearchSettingsOut:
    from forge.models import Run
    from forge.research.budget import DEFAULT_SHARES

    run = await db.get(Run, run_id, populate_existing=True)
    started = await db.scalar(
        select(func.count()).select_from(ResearchMission).where(ResearchMission.run_id == run_id)
    )
    shares = {**DEFAULT_SHARES, **((run.research_budget_shares if run else None) or {})}
    return ResearchSettingsOut(
        budget_shares={m: float(shares[m]) for m in MISSIONS}, locked=bool(started)
    )


@router.get(
    "/{run_id}/research",
    response_model=ResearchSettingsOut,
    responses={404: {}},
    operation_id="getResearchSettings",
)
async def get_research_settings(
    run_id: uuid.UUID, db: DB, user: CurrentUser
) -> ResearchSettingsOut:
    await owned_run(db, run_id, user)
    return await _research_settings(db, run_id)


@router.patch(
    "/{run_id}/research",
    response_model=ResearchSettingsOut,
    responses={404: {}, 409: {}, 422: {}},
    dependencies=[CSRFProtected],
    operation_id="updateResearchSettings",
)
async def update_research_settings(
    run_id: uuid.UUID, body: ResearchSettingsIn, db: DB, user: CurrentUser
) -> ResearchSettingsOut:
    """Owner-only: each mission's share of the research budget (D15, TC-M4.6). Locked once
    research has started, so budgets never change under running scouts."""
    run = await owned_run(db, run_id, user, for_update=True)
    current = await _research_settings(db, run_id)
    if current.locked:
        raise HTTPException(status.HTTP_409_CONFLICT, "Research has already started.")
    run.research_budget_shares = {
        **(run.research_budget_shares or {}),
        **{str(k): v for k, v in body.budget_shares.items()},
    }
    await db.flush()
    return await _research_settings(db, run_id)

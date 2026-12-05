"""A run's sources, snapshots and paragraphs (M3 P3; P5 adds fetching and settings).

Every route starts from a run the caller owns. A snapshot or paragraph is served only if the
run links to it through ``run_sources``: knowing a snapshot hash is not enough, and anything
else is the same 404 as a missing run (AC-P3.6).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, status
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from forge.api.deps import DB
from forge.api.schemas import ResponseModel
from forge.auth.deps import NOT_FOUND, CurrentUser, owned_run
from forge.models.evidence import RunSource, Snapshot, SnapshotParagraph, Source
from forge.retrieval.tiers import is_evidence

router = APIRouter(prefix="/runs", tags=["sources"])
SnapshotId = Annotated[str, Path(pattern=r"^[0-9a-f]{64}$")]


class SourceOut(ResponseModel):
    id: uuid.UUID
    url: str
    final_url: str | None
    title: str | None
    author: str | None
    published_at: date | None
    date_source: str
    fetched_at: datetime
    tier: str
    tier_rule: str
    status: str
    reason: str | None
    snapshot_id: str | None
    word_count: int | None
    cached: bool
    #: Counts as evidence for M4: usable text and not T4 (ADR-014 D14).
    evidence: bool


class ParagraphOut(ResponseModel):
    snapshot_id: str
    n: int
    text: str
    char_start: int
    char_end: int


class SnapshotOut(ResponseModel):
    id: str
    text: str
    word_count: int
    sources: list[SourceOut]


async def _sources(
    db: AsyncSession, run_id: uuid.UUID, snapshot_id: str | None = None
) -> list[SourceOut]:
    query = (
        select(Source, RunSource.cached, Snapshot.word_count)
        .join(RunSource, RunSource.source_id == Source.id)
        .outerjoin(Snapshot, Snapshot.id == Source.snapshot_id)
        .where(RunSource.run_id == run_id)
        .order_by(RunSource.created_at, RunSource.id)
    )
    if snapshot_id is not None:
        query = query.where(Source.snapshot_id == snapshot_id)
    rows = (await db.execute(query)).all()
    return [
        SourceOut(
            id=source.id,
            url=source.url,
            final_url=source.final_url,
            title=source.title,
            author=source.author,
            published_at=source.published_at,
            date_source=source.date_source,
            fetched_at=source.fetched_at,
            tier=source.tier,
            tier_rule=source.tier_rule,
            status=source.status,
            reason=source.reason,
            snapshot_id=source.snapshot_id,
            word_count=words,
            cached=cached,
            evidence=is_evidence(source.tier, source.status),
        )
        for source, cached, words in rows
    ]


async def _linked_snapshot(db: AsyncSession, run_id: uuid.UUID, snapshot_id: str) -> None:
    linked = await db.scalar(
        select(
            exists().where(
                RunSource.run_id == run_id,
                RunSource.source_id == Source.id,
                Source.snapshot_id == snapshot_id,
            )
        )
    )
    if not linked:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)


@router.get(
    "/{run_id}/sources",
    response_model=list[SourceOut],
    responses={404: {}},
    operation_id="listRunSources",
)
async def list_sources(run_id: uuid.UUID, db: DB, user: CurrentUser) -> list[SourceOut]:
    await owned_run(db, run_id, user)
    return await _sources(db, run_id)


@router.get(
    "/{run_id}/snapshots/{snapshot_id}",
    response_model=SnapshotOut,
    responses={404: {}},
    operation_id="getSnapshot",
)
async def get_snapshot(
    run_id: uuid.UUID, snapshot_id: SnapshotId, db: DB, user: CurrentUser
) -> SnapshotOut:
    await owned_run(db, run_id, user)
    await _linked_snapshot(db, run_id, snapshot_id)
    snap = await db.get(Snapshot, snapshot_id)
    if snap is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    return SnapshotOut(
        id=snap.id,
        text=snap.text,
        word_count=snap.word_count,
        sources=await _sources(db, run_id, snapshot_id),
    )


@router.get(
    "/{run_id}/snapshots/{snapshot_id}/paragraphs",
    response_model=list[ParagraphOut],
    responses={404: {}},
    operation_id="listParagraphs",
)
async def list_paragraphs(
    run_id: uuid.UUID, snapshot_id: SnapshotId, db: DB, user: CurrentUser
) -> list[ParagraphOut]:
    await owned_run(db, run_id, user)
    await _linked_snapshot(db, run_id, snapshot_id)
    rows = await db.scalars(
        select(SnapshotParagraph)
        .where(SnapshotParagraph.snapshot_id == snapshot_id)
        .order_by(SnapshotParagraph.n)
    )
    return [ParagraphOut.model_validate(p) for p in rows]


@router.get(
    "/{run_id}/snapshots/{snapshot_id}/paragraphs/{n}",
    response_model=ParagraphOut,
    responses={404: {}},
    operation_id="getParagraph",
)
async def get_paragraph(
    run_id: uuid.UUID,
    snapshot_id: SnapshotId,
    n: Annotated[int, Path(ge=1, le=100_000)],
    db: DB,
    user: CurrentUser,
) -> ParagraphOut:
    await owned_run(db, run_id, user)
    await _linked_snapshot(db, run_id, snapshot_id)
    para = await db.get(SnapshotParagraph, (snapshot_id, n))
    if para is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    return ParagraphOut.model_validate(para)

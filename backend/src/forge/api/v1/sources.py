"""A run's sources, snapshots and paragraphs (M3 P3; P5 adds fetching and settings).

Every route starts from a run the caller owns. A snapshot or paragraph is served only if the
run links to it through ``run_sources``: knowing a snapshot hash is not enough, and anything
else is the same 404 as a missing run (AC-P3.6).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Request, status
from pydantic import Field
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from forge.api.deps import DB, AppSettings
from forge.api.schemas import RequestModel, ResponseModel
from forge.auth.deps import NOT_FOUND, CSRFProtected, CurrentUser, owned_run
from forge.models import ProviderCredential
from forge.models.evidence import RunSource, Snapshot, SnapshotParagraph, Source
from forge.retrieval import service as retrieval
from forge.retrieval.fetch import system_resolver
from forge.retrieval.store import RunRetriever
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
    extractor: str | None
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
            extractor=source.extractor,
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


# ---- P5: fetch pages into a run, retrieval settings ----------------------------------------
MAX_URLS_PER_REQUEST = 5


class FetchIn(RequestModel):
    urls: Annotated[
        list[Annotated[str, Field(min_length=8, max_length=2048)]],
        Field(min_length=1, max_length=MAX_URLS_PER_REQUEST),
    ]


class FetchResultOut(ResponseModel):
    url: str
    status: str  # ok | unavailable | refused
    reason: str | None
    message: str
    source_id: uuid.UUID | None
    snapshot_id: str | None
    cached: bool


class RetrievalSettingsOut(ResponseModel):
    fetch_budget: int
    fetches_used: int
    js_renderer_opt_in: bool
    #: Whether the owner has saved a renderer key (the opt-in does nothing without one).
    renderer_key_saved: bool


class RetrievalSettingsIn(RequestModel):
    fetch_budget: Annotated[int, Field(ge=0, le=1000)] | None = None
    js_renderer_opt_in: bool | None = None


async def _settings_out(
    db: AsyncSession, run_id: uuid.UUID, user_id: uuid.UUID
) -> RetrievalSettingsOut:
    from forge.models import Run

    run = await db.get(Run, run_id, populate_existing=True)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    key = await db.scalar(
        select(
            exists().where(
                ProviderCredential.user_id == user_id,
                ProviderCredential.kind == "extract",
                ProviderCredential.status == "valid",
            )
        )
    )
    return RetrievalSettingsOut(
        fetch_budget=run.fetch_budget,
        fetches_used=run.fetches_used,
        js_renderer_opt_in=run.js_renderer_opt_in,
        renderer_key_saved=bool(key),
    )


@router.post(
    "/{run_id}/sources",
    response_model=list[FetchResultOut],
    responses={404: {}, 422: {}},
    dependencies=[CSRFProtected],
    operation_id="fetchRunSources",
)
async def fetch_sources(
    run_id: uuid.UUID,
    body: FetchIn,
    request: Request,
    db: DB,
    user: CurrentUser,
    settings: AppSettings,
) -> list[FetchResultOut]:
    """Fetch up to five public pages into the run (debug screen; M4 agents use the same
    retriever). Each new fetch uses one unit of the run's budget; pages already in the run or
    fetched in the last 7 days do not."""
    run = await owned_run(db, run_id, user)
    state = request.app.state
    fetcher = await retrieval.page_fetcher_for_run(
        db,
        settings,
        run,
        user.id,
        transport=getattr(state, "page_transport", None),
        resolver=getattr(state, "page_resolver", system_resolver),
    )
    tiers = getattr(state, "tiers", None)
    retriever = (
        RunRetriever(db, run.id, fetcher, tier_for=tiers.classify)
        if tiers is not None
        else RunRetriever(db, run.id, fetcher)
    )
    outcomes = await retriever.get_many(list(dict.fromkeys(u.strip() for u in body.urls)))
    return [
        FetchResultOut(
            url=o.url,
            status=o.status,
            reason=o.reason,
            message=o.message,
            source_id=o.source_id,
            snapshot_id=o.snapshot_id,
            cached=o.cached,
        )
        for o in outcomes
    ]


@router.get(
    "/{run_id}/retrieval",
    response_model=RetrievalSettingsOut,
    responses={404: {}},
    operation_id="getRetrievalSettings",
)
async def get_retrieval_settings(
    run_id: uuid.UUID, db: DB, user: CurrentUser
) -> RetrievalSettingsOut:
    await owned_run(db, run_id, user)
    return await _settings_out(db, run_id, user.id)


@router.patch(
    "/{run_id}/retrieval",
    response_model=RetrievalSettingsOut,
    responses={404: {}, 422: {}},
    dependencies=[CSRFProtected],
    operation_id="updateRetrievalSettings",
)
async def update_retrieval_settings(
    run_id: uuid.UUID, body: RetrievalSettingsIn, db: DB, user: CurrentUser
) -> RetrievalSettingsOut:
    """Owner-only: the run's fetch budget (0-1000 pages) and the JavaScript renderer opt-in.
    Turning the renderer on sends JavaScript-only pages to the third-party renderer with the
    owner's own key (ADR-014 D13)."""
    run = await owned_run(db, run_id, user, for_update=True)
    if body.fetch_budget is not None:
        run.fetch_budget = body.fetch_budget
    if body.js_renderer_opt_in is not None:
        run.js_renderer_opt_in = body.js_renderer_opt_in
    await db.flush()
    return await _settings_out(db, run_id, user.id)

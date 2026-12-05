"""Runs: status, events (JSON and SSE), artifacts, gate decisions, cancel/resume/retry."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Header, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from forge.api.deps import DB
from forge.api.schemas import RequestModel, ResponseModel
from forge.auth.deps import CSRFProtected, CurrentUser, owned_run
from forge.auth.sessions import SESSION_COOKIE, resolve_session
from forge.contracts.registry import CONTRACTS_BY_KIND
from forge.models import Artifact, ArtifactVersion, Run, RunEvent
from forge.pipeline import service
from forge.pipeline.states import TERMINAL_STATES, Gate, IllegalTransitionError, RunState

router = APIRouter(prefix="/runs", tags=["runs"])


# ---- schemas ---------------------------------------------------------------------------
class ArtifactRef(ResponseModel):
    kind: str
    version: int


class RunOut(ResponseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    state: str
    resume_state: str | None
    paused_reason: str | None
    failed_reason: str | None
    cost_usd: Decimal
    cost_cap_usd: Decimal
    provider: str | None
    model: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    artifacts: list[ArtifactRef]


class EventOut(ResponseModel):
    id: int
    type: str
    stage: str | None
    message: str
    data: dict[str, Any]
    created_at: datetime


class ArtifactOut(ResponseModel):
    kind: str
    version: int
    schema_version: str
    content: dict[str, Any]
    content_sha256: str
    created_at: datetime


class GateDecisionIn(RequestModel):
    decision: Literal["approve", "reject"]
    comment: Annotated[str, Field(max_length=2000)] = ""


class ResumeIn(RequestModel):
    cost_cap_usd: (
        Annotated[Decimal, Field(gt=0, le=1000, max_digits=12, decimal_places=6)] | None
    ) = None


async def run_out(db: AsyncSession, run: Run) -> RunOut:
    refs = (
        await db.execute(
            select(Artifact.kind, Artifact.latest_version)
            .where(Artifact.run_id == run.id)
            .order_by(Artifact.created_at)
        )
    ).all()
    return RunOut(
        id=run.id,
        project_id=run.project_id,
        state=run.state,
        resume_state=run.resume_state,
        paused_reason=run.paused_reason,
        failed_reason=run.failed_reason,
        cost_usd=run.cost_usd,
        cost_cap_usd=run.cost_cap_usd,
        provider=run.provider,
        model=run.model,
        created_at=run.created_at,
        started_at=run.started_at,
        finished_at=run.finished_at,
        artifacts=[ArtifactRef(kind=k, version=v) for k, v in refs],
    )


def _conflict(exc: Exception) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, str(exc))


# ---- read ------------------------------------------------------------------------------
@router.get("/{run_id}", response_model=RunOut, responses={404: {}}, operation_id="getRun")
async def get_run(run_id: uuid.UUID, db: DB, user: CurrentUser) -> RunOut:
    return await run_out(db, await owned_run(db, run_id, user))


async def _events_after(
    db: AsyncSession, run_id: uuid.UUID, after: int, limit: int
) -> list[RunEvent]:
    return list(
        (
            await db.scalars(
                select(RunEvent)
                .where(RunEvent.run_id == run_id, RunEvent.id > after)
                .order_by(RunEvent.id)
                .limit(limit)
            )
        ).all()
    )


@router.get(
    "/{run_id}/events",
    response_model=list[EventOut],
    responses={404: {}},
    operation_id="listRunEvents",
)
async def list_events(
    run_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
    after: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> list[EventOut]:
    """Polling fallback for clients that cannot use the SSE stream."""
    run = await owned_run(db, run_id, user)
    return [EventOut.model_validate(e) for e in await _events_after(db, run.id, after, limit)]


@router.get(
    "/{run_id}/events/stream",
    responses={200: {"content": {"text/event-stream": {}}}, 401: {}, 404: {}},
    operation_id="streamRunEvents",
)
async def stream_events(
    run_id: uuid.UUID,
    request: Request,
    after: Annotated[int, Query(ge=0)] = 0,
    last_event_id: Annotated[str | None, Header()] = None,
) -> StreamingResponse:
    """Server-Sent Events. Reconnect with ``Last-Event-ID`` to continue without duplicates.

    Uses its own short database sessions so a long-lived stream does not hold a connection.
    """
    settings = request.app.state.settings
    factory = request.app.state.session_factory
    async with factory() as db:
        resolved = await resolve_session(db, request.cookies.get(SESSION_COOKIE), settings)
        if resolved is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in required.")
        await owned_run(db, run_id, resolved[1])
        await db.commit()
    cursor = int(last_event_id) if last_event_id and last_event_id.isdigit() else after

    async def generate() -> AsyncIterator[str]:
        nonlocal cursor
        loop = asyncio.get_running_loop()
        deadline = loop.time() + settings.sse_max_duration_s
        last_ping = loop.time()
        yield "retry: 3000\n\n"
        while loop.time() < deadline and not await request.is_disconnected():
            async with factory() as db:
                events = await _events_after(db, run_id, cursor, 100)
                run = await db.get(Run, run_id)
            for event in events:
                cursor = event.id
                payload = EventOut.model_validate(event).model_dump_json()
                yield f"id: {event.id}\nevent: run_event\ndata: {payload}\n\n"
            if run is None or (RunState(run.state) in TERMINAL_STATES and not events):
                yield "event: end\ndata: {}\n\n"
                return
            if loop.time() - last_ping >= 15:
                yield ": ping\n\n"
                last_ping = loop.time()
            if not events:
                await asyncio.sleep(settings.sse_poll_interval_s)

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


@router.get(
    "/{run_id}/artifacts",
    response_model=list[ArtifactRef],
    responses={404: {}},
    operation_id="listArtifacts",
)
async def list_artifacts(run_id: uuid.UUID, db: DB, user: CurrentUser) -> list[ArtifactRef]:
    return (await run_out(db, await owned_run(db, run_id, user))).artifacts


@router.get(
    "/{run_id}/artifacts/{kind}",
    response_model=ArtifactOut,
    responses={404: {}},
    operation_id="getArtifact",
)
async def get_artifact(
    run_id: uuid.UUID,
    kind: str,
    db: DB,
    user: CurrentUser,
    version: Annotated[int | None, Query(ge=1)] = None,
) -> ArtifactOut:
    run = await owned_run(db, run_id, user)
    if kind not in CONTRACTS_BY_KIND:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
    artifact = await db.scalar(
        select(Artifact).where(Artifact.run_id == run.id, Artifact.kind == kind)
    )
    if artifact is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
    row = await db.scalar(
        select(ArtifactVersion).where(
            ArtifactVersion.artifact_id == artifact.id,
            ArtifactVersion.version == (version or artifact.latest_version),
        )
    )
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
    return ArtifactOut(
        kind=kind,
        version=row.version,
        schema_version=row.schema_version,
        content=row.content,
        content_sha256=row.content_sha256,
        created_at=row.created_at,
    )


# ---- actions ---------------------------------------------------------------------------
_CONFLICT: dict[int | str, dict[str, Any]] = {404: {}, 409: {}}


@router.post(
    "/{run_id}/gates/{gate}",
    response_model=RunOut,
    dependencies=[CSRFProtected],
    responses=_CONFLICT,
    operation_id="decideGate",
)
async def decide_gate(
    run_id: uuid.UUID, gate: Gate, body: GateDecisionIn, db: DB, user: CurrentUser
) -> RunOut:
    await owned_run(db, run_id, user)
    try:
        run = await service.decide_gate(db, run_id, gate, body.decision, body.comment, user)
    except (service.RunOperationError, IllegalTransitionError) as exc:
        raise _conflict(exc) from exc
    return await run_out(db, run)


@router.post(
    "/{run_id}/cancel",
    response_model=RunOut,
    dependencies=[CSRFProtected],
    responses=_CONFLICT,
    operation_id="cancelRun",
)
async def cancel_run(run_id: uuid.UUID, db: DB, user: CurrentUser) -> RunOut:
    await owned_run(db, run_id, user)
    try:
        run = await service.cancel(db, run_id)
    except (service.RunOperationError, IllegalTransitionError) as exc:
        raise _conflict(exc) from exc
    return await run_out(db, run)


@router.post(
    "/{run_id}/pause",
    response_model=RunOut,
    dependencies=[CSRFProtected],
    responses=_CONFLICT,
    operation_id="pauseRun",
)
async def pause_run(run_id: uuid.UUID, db: DB, user: CurrentUser) -> RunOut:
    await owned_run(db, run_id, user)
    try:
        run = await service.pause(db, run_id, "user")
    except (service.RunOperationError, IllegalTransitionError) as exc:
        raise _conflict(exc) from exc
    return await run_out(db, run)


@router.post(
    "/{run_id}/resume",
    response_model=RunOut,
    dependencies=[CSRFProtected],
    responses=_CONFLICT,
    operation_id="resumeRun",
)
async def resume_run(
    run_id: uuid.UUID, db: DB, user: CurrentUser, body: ResumeIn | None = None
) -> RunOut:
    await owned_run(db, run_id, user)
    try:
        run = await service.resume(db, run_id, body.cost_cap_usd if body else None)
    except (service.RunOperationError, IllegalTransitionError) as exc:
        raise _conflict(exc) from exc
    return await run_out(db, run)


@router.post(
    "/{run_id}/retry",
    response_model=RunOut,
    dependencies=[CSRFProtected],
    responses=_CONFLICT,
    operation_id="retryRun",
)
async def retry_run(run_id: uuid.UUID, db: DB, user: CurrentUser) -> RunOut:
    await owned_run(db, run_id, user)
    try:
        run = await service.retry(db, run_id)
    except (service.RunOperationError, IllegalTransitionError) as exc:
        raise _conflict(exc) from exc
    return await run_out(db, run)

"""The worker loop: claim a job, run its stage agent, checkpoint or retry."""

from __future__ import annotations

import asyncio
import contextlib
import os
import random
import socket
from datetime import timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from forge.agents.base import AgentContext, InputDoc
from forge.agents.registry import get_agent
from forge.contracts.registry import STAGE_CONTRACTS
from forge.core.config import Settings
from forge.core.logging import get_logger
from forge.gateway.errors import BudgetExceededError, ReplayMissingError
from forge.intake.inputs import apportion
from forge.models import Artifact, ArtifactVersion, Job, Project, Run, RunInput
from forge.pipeline import clarify, service
from forge.pipeline.events import emit
from forge.pipeline.states import RunState
from forge.research.stage import ResearchSetupError
from forge.retrieval.store import purge_unlinked
from forge.retrieval.tiers import load_tiers
from forge.worker import jobs
from forge.worker.jobs import ClaimedJob

HEARTBEAT_EVERY_S = 10.0
PURGE_EVERY_S = 3600.0
log = get_logger("forge.worker")

NOT_RETRYABLE = (BudgetExceededError, ReplayMissingError, ResearchSetupError)


class StageAbandonedError(Exception):
    """The run left the stage while the agent was working (cancel/pause)."""


def default_worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"


class Worker:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        settings: Settings,
        *,
        worker_id: str | None = None,
        gateway: Any = None,
    ) -> None:
        self.sf = session_factory
        self.settings = settings
        self.worker_id = worker_id or default_worker_id()
        self.gateway = gateway
        self.tiers = load_tiers(settings.source_tiers_file)  # fail fast, like the API
        self._stop = asyncio.Event()

    def stop(self) -> None:
        """Ask the loop to finish the current job and exit."""
        self._stop.set()

    # ---- main loop -------------------------------------------------------------------------
    async def run_forever(self) -> None:
        log.info("worker_started", worker_id=self.worker_id)
        alive = asyncio.create_task(self._liveness())
        last_sweep = 0.0
        last_purge = -PURGE_EVERY_S
        loop = asyncio.get_running_loop()
        try:
            while not self._stop.is_set():
                if loop.time() - last_sweep > 30:
                    await self.release_stale()
                    await self.pause_idle()
                    last_sweep = loop.time()
                if loop.time() - last_purge > PURGE_EVERY_S:
                    await self.purge_sources()
                    last_purge = loop.time()
                worked = await self.run_once()
                if not worked:
                    with contextlib.suppress(TimeoutError):
                        await asyncio.wait_for(
                            self._stop.wait(), self.settings.worker_poll_interval_s
                        )
        finally:
            alive.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await alive
        log.info("worker_stopped", worker_id=self.worker_id)

    async def _liveness(self) -> None:
        """Touch the heartbeat file while the event loop is responsive (container healthcheck:
        ``python -m forge.worker.health``). A stuck loop stops touching it and turns unhealthy."""
        path = Path(self.settings.worker_heartbeat_file)
        while True:
            with contextlib.suppress(OSError):
                await asyncio.to_thread(path.touch)
            await asyncio.sleep(HEARTBEAT_EVERY_S)

    async def release_stale(self) -> list[Any]:
        async with self.sf() as db, db.begin():
            runs = await jobs.release_stale(
                db, timedelta(seconds=self.settings.worker_stale_after_s)
            )
        if runs:
            log.warning("stale_jobs_released", count=len(runs))
        return runs

    async def pause_idle(self, now: Any = None) -> list[Any]:
        """D11: runs waiting for the user for 30 minutes are paused (reason ``idle``)."""
        async with self.sf() as db, db.begin():
            runs = await clarify.sweep_idle(db, now=now)
        if runs:
            log.info("idle_runs_paused", count=len(runs))
        return runs

    async def purge_sources(self, now: Any = None) -> tuple[int, int]:
        """ADR-014 D10: public fetches no run uses are kept 7 days, then deleted."""
        async with self.sf() as db, db.begin():
            return await purge_unlinked(db, now)

    async def run_once(self) -> bool:
        """Process at most one job. Returns False when the queue was empty."""
        async with self.sf() as db, db.begin():
            claimed = await jobs.claim_next(db, self.worker_id)
            if claimed is None:
                return False
            run = await db.get(Run, claimed.run_id)
            if run is None or run.state != claimed.stage:
                await self._set_job(db, claimed, "cancelled")
                return True
            await emit(
                db,
                run.id,
                "stage_started",
                stage=claimed.stage,
                message=f"{claimed.stage} started (attempt {claimed.attempts})",
                data={"attempt": claimed.attempts},
            )
        await self._execute(claimed)
        return True

    # ---- one job ---------------------------------------------------------------------------
    async def _execute(self, claimed: ClaimedJob) -> None:
        stage = RunState(claimed.stage)
        log_ctx = {"run_id": str(claimed.run_id), "stage": stage.value, "attempt": claimed.attempts}
        try:
            ctx = await self._context(claimed.run_id, stage)
            content = await self._run_with_watch(claimed, ctx)
            async with self.sf() as db, db.begin():
                await service.complete_stage(db, claimed.run_id, stage, claimed.id, content)
            log.info("stage_completed", **log_ctx)
        except (StageAbandonedError, service.StaleStageError):
            async with self.sf() as db, db.begin():
                await self._set_job(db, claimed, "cancelled", only_if_running=True)
            log.info("stage_abandoned", **log_ctx)
        except BudgetExceededError as exc:
            async with self.sf() as db, db.begin():
                await self._set_job(db, claimed, "cancelled", only_if_running=True)
                with contextlib.suppress(service.RunOperationError):
                    await service.pause(db, claimed.run_id, "budget", str(exc))
            log.warning("run_paused_budget", **log_ctx)
        except Exception as exc:  # any agent failure is retried or fails the run
            await self._handle_failure(claimed, stage, exc)
            log.warning("stage_error", error_type=type(exc).__name__, **log_ctx)

    async def _run_with_watch(self, claimed: ClaimedJob, ctx: AgentContext) -> dict[str, Any]:
        """Run the agent while heartbeating and watching for cancel/pause."""
        agent = get_agent(ctx.stage, self.settings)
        task = asyncio.create_task(agent.run(ctx))
        last_beat = asyncio.get_running_loop().time()
        try:
            while True:
                done, _ = await asyncio.wait({task}, timeout=self.settings.worker_cancel_check_s)
                if done:
                    return task.result()
                async with self.sf() as db, db.begin():
                    job = await db.get(Job, claimed.id)
                    if job is None or job.status != "running":
                        raise StageAbandonedError
                    now = asyncio.get_running_loop().time()
                    if now - last_beat >= self.settings.worker_heartbeat_s:
                        await jobs.heartbeat(db, claimed.id, self.worker_id)
                        last_beat = now
        finally:
            if not task.done():
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task

    async def _context(self, run_id: Any, stage: RunState) -> AgentContext:
        async with self.sf() as db:
            run = await db.get(Run, run_id)
            if run is None:
                raise service.StaleStageError("run disappeared")
            project = await db.get(Project, run.project_id)
            rows = await db.execute(
                select(Artifact.kind, ArtifactVersion.content)
                .join(ArtifactVersion, ArtifactVersion.artifact_id == Artifact.id)
                .where(
                    Artifact.run_id == run_id, ArtifactVersion.version == Artifact.latest_version
                )
            )
            previous = {kind: content for kind, content in rows.all()}
            inputs = await _input_docs(db, run_id, project.idea_text if project else "")
        if project is None:
            raise service.StaleStageError("project disappeared")
        if not (stage is RunState.CLARIFYING and run.size_override):
            # An agent never sees its own earlier output, except Clarifying after a size
            # override, which keeps the draft and only re-asks (D10).
            previous.pop(STAGE_CONTRACTS[stage].KIND, None)
        return AgentContext(
            run_id=run_id,
            stage=stage,
            project_title=project.title,
            idea_text=project.idea_text,
            settings=self.settings,
            previous=previous,
            gateway=self.gateway,
            inputs=inputs,
            size_override=run.size_override,
            db=self.sf,
        )

    def _backoff(self, attempt: int) -> float:
        steps = self.settings.retry_backoff_s or [0.0]
        base = steps[min(attempt - 1, len(steps) - 1)]
        return base * random.uniform(0.8, 1.2)  # noqa: S311 - jitter, not security

    async def _handle_failure(self, claimed: ClaimedJob, stage: RunState, exc: Exception) -> None:
        error = f"{type(exc).__name__}: {exc}"[:2000]
        retryable = not isinstance(exc, NOT_RETRYABLE)
        async with self.sf() as db, db.begin():
            job = await db.get(Job, claimed.id, with_for_update=True)
            if job is None or job.status != "running":
                return  # cancelled meanwhile
            job.error = error
            job.locked_at = None
            job.locked_by = None
            if retryable and claimed.attempts < claimed.max_attempts:
                delay = self._backoff(claimed.attempts)
                job.status = "queued"
                job.run_after = service.utcnow() + timedelta(seconds=delay)
                await emit(
                    db,
                    claimed.run_id,
                    "retrying",
                    stage=stage.value,
                    message=(
                        f"Attempt {claimed.attempts} failed ({type(exc).__name__}); "
                        f"retrying in {delay:.0f}s"
                    ),
                    data={"attempt": claimed.attempts, "error": error[:300]},
                )
                return
            job.status = "failed"
            await db.flush()
            with contextlib.suppress(service.RunOperationError):
                await service.fail(db, claimed.run_id, stage, error)

    @staticmethod
    async def _set_job(
        db: AsyncSession, claimed: ClaimedJob, status: str, *, only_if_running: bool = False
    ) -> None:
        stmt = update(Job).where(Job.id == claimed.id)
        if only_if_running:
            stmt = stmt.where(Job.status == "running")
        await db.execute(stmt.values(status=status, locked_at=None, locked_by=None))


async def _input_docs(db: AsyncSession, run_id: Any, idea_text: str) -> tuple[InputDoc, ...]:
    """The run's ready inputs, each cut to its share of the token cap (same rule as the API)."""
    rows = list(
        await db.scalars(
            select(RunInput)
            .where(RunInput.run_id == run_id, RunInput.status == "ready")
            .order_by(RunInput.created_at, RunInput.id)
        )
    )
    if not rows:  # runs created before M2 inputs existed
        return (InputDoc(id="idea", kind="text", name="Idea description", text=idea_text),)
    shares = apportion(rows)
    docs = [
        InputDoc(id=str(r.id), kind=r.kind, name=r.name, text=r.text[: share.included_chars])
        for r, share in zip(rows, shares, strict=True)
        if share.included_chars > 0
    ]
    order = {"text": 0, "file": 1, "link": 2}
    return tuple(sorted(docs, key=lambda d: order[d.kind]))

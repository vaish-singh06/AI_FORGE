"""M1 P4: the worker against the real database."""

import asyncio
import time
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from forge.core.config import Settings
from forge.models import Artifact, ArtifactVersion, Job, Run, RunEvent
from forge.pipeline import service
from forge.pipeline.states import Gate
from forge.worker import jobs
from forge.worker.loop import Worker
from tests.integration.pipeline_helpers import new_run, state_of, through_intake

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]
F = async_sessionmaker[AsyncSession]


@pytest.fixture
def fast(make_settings: Callable[..., Settings], app_db_url: str) -> Callable[..., Settings]:
    def _make(**kw: Any) -> Settings:
        base: dict[str, Any] = {
            "database_url": app_db_url,
            "retry_backoff_s": [0.0],
            "worker_cancel_check_s": 0.05,
            "worker_poll_interval_s": 0.05,
        }
        return make_settings(**{**base, **kw})

    return _make


async def _drain(worker: Worker) -> None:
    while await worker.run_once():
        pass


async def _started(f: F, **kw: Any) -> Run:
    run = await new_run(f, **kw)
    async with f() as s, s.begin():
        await service.start_run(s, run.id)
    return run


async def test_worker_runs_stub_pipeline_to_delivered(session_factory: F, fast: Any) -> None:
    run = await _started(session_factory)
    worker = Worker(session_factory, fast())
    await through_intake(session_factory, run, worker.run_once)
    for gate in (Gate.A, Gate.B, Gate.C):
        await _drain(worker)
        async with session_factory() as s, s.begin():
            await service.decide_gate(s, run.id, gate, "approve", "", None)
    await _drain(worker)
    assert await state_of(session_factory, run) == "Delivered"
    async with session_factory() as s:
        assert await s.scalar(select(func.count()).select_from(Artifact)) == 9
        started = await s.scalar(
            select(func.count()).select_from(RunEvent).where(RunEvent.type == "stage_started")
        )
    assert started == 9


async def test_two_workers_never_claim_the_same_job(session_factory: F) -> None:  # AC-P4.1
    for i in range(3):
        await _started(session_factory, email=f"u{i}@example.com")

    async def claim(n: int) -> Any:
        async with session_factory() as s, s.begin():
            job = await jobs.claim_next(s, f"w{n}")
            await asyncio.sleep(0.05)  # hold the row lock while others try
            return job.id if job else None

    claimed = await asyncio.gather(*(claim(n) for n in range(6)))
    ids = [c for c in claimed if c is not None]
    assert len(ids) == 3
    assert len(set(ids)) == 3


async def test_crash_mid_stage_resumes_without_duplicates(session_factory: F, fast: Any) -> None:
    # AC-P4.2 / AC-M1.2
    run = await _started(session_factory)
    worker = Worker(session_factory, fast(), worker_id="A")
    await through_intake(session_factory, run, worker.run_once)
    # Worker A claims Researching and "dies" (no completion, no heartbeat).
    async with session_factory() as s, s.begin():
        dead = await jobs.claim_next(s, "A")
        assert dead is not None
        await s.execute(
            text("UPDATE jobs SET locked_at = now() - interval '11 minutes' WHERE id = :id"),
            {"id": dead.id},
        )
    survivor = Worker(session_factory, fast(), worker_id="B")
    assert await survivor.release_stale() == [run.id]
    await _drain(survivor)
    assert await state_of(session_factory, run) == "AwaitingGateA"
    async with session_factory() as s:
        per_kind = (
            await s.execute(
                select(Artifact.kind, func.count(ArtifactVersion.id))
                .join(ArtifactVersion, ArtifactVersion.artifact_id == Artifact.id)
                .group_by(Artifact.kind)
            )
        ).all()
        resumed = await s.scalar(
            select(func.count()).select_from(RunEvent).where(RunEvent.type == "resumed")
        )
        attempts = await s.scalar(select(Job.attempts).where(Job.id == dead.id))
    assert dict(per_kind) == {
        "clarification_set": 2,  # questions, then the same set with the answers
        "idea_brief": 1,
        "research_findings": 1,
        "research_dossier": 1,
    }
    assert resumed == 1
    assert attempts == 2


async def test_failing_stage_retried_then_failed_then_retry(session_factory: F, fast: Any) -> None:
    # AC-P4.3 / TC-M1.8
    run = await _started(session_factory)
    broken = Worker(session_factory, fast(stub_fail_stages=["Clarifying"]))
    await _drain(broken)
    assert await state_of(session_factory, run) == "Failed"
    async with session_factory() as s:
        events = (await s.scalars(select(RunEvent.type).order_by(RunEvent.id))).all()
        fresh = await s.get(Run, run.id)
        assert fresh is not None
    assert events.count("stage_started") == 3
    assert events.count("retrying") == 2
    assert events[-1] == "failed"
    assert "forced failure" in (fresh.failed_reason or "")
    async with session_factory() as s, s.begin():
        await service.retry(s, run.id)
    fixed = Worker(session_factory, fast())
    await through_intake(session_factory, run, fixed.run_once)
    await _drain(fixed)
    assert await state_of(session_factory, run) == "AwaitingGateA"


async def test_cancel_stops_worker_and_writes_nothing(session_factory: F, fast: Any) -> None:
    # AC-P4.4 / TC-M1.7
    run = await _started(session_factory)
    worker = Worker(session_factory, fast(stub_stage_delay_s=5))
    started = time.monotonic()
    task = asyncio.create_task(worker.run_once())
    await asyncio.sleep(0.3)
    async with session_factory() as s, s.begin():
        await service.cancel(s, run.id)
    await asyncio.wait_for(task, timeout=5)
    assert time.monotonic() - started < 5
    assert await state_of(session_factory, run) == "Cancelled"
    async with session_factory() as s:
        assert await s.scalar(select(func.count()).select_from(ArtifactVersion)) == 0
        assert await s.scalar(select(Job.status)) == "cancelled"


async def test_paused_run_job_is_not_executed(session_factory: F, fast: Any) -> None:
    run = await _started(session_factory)
    async with session_factory() as s, s.begin():
        await service.pause(s, run.id, "user")
    assert not await Worker(session_factory, fast()).run_once()  # queued job was cancelled
    async with session_factory() as s, s.begin():
        await service.resume(s, run.id)
    assert await Worker(session_factory, fast()).run_once()
    assert await state_of(session_factory, run) == "AwaitingAnswers"


async def test_run_forever_stops_on_signal(session_factory: F, fast: Any, tmp_path: Any) -> None:
    from forge.worker.health import is_healthy

    beat = tmp_path / "alive"
    worker = Worker(session_factory, fast(worker_heartbeat_file=str(beat)))
    assert not is_healthy(beat)
    task = asyncio.create_task(worker.run_forever())
    for _ in range(40):  # the first touch runs in a thread; allow for a loaded machine
        if is_healthy(beat):
            break
        await asyncio.sleep(0.05)
    assert is_healthy(beat)  # the liveness task touched the file
    assert not is_healthy(beat, now=beat.stat().st_mtime + 61)  # stale after 60 s
    worker.stop()
    await asyncio.wait_for(task, timeout=2)


async def test_heartbeat_updates_lock(session_factory: F) -> None:
    await _started(session_factory)
    async with session_factory() as s, s.begin():
        claimed = await jobs.claim_next(s, "w")
        assert claimed is not None
        await s.execute(text("UPDATE jobs SET locked_at = now() - interval '1 hour'"))
    async with session_factory() as s, s.begin():
        await jobs.heartbeat(s, claimed.id, "w")
    async with session_factory() as s, s.begin():
        assert await jobs.release_stale(s, timedelta(minutes=10)) == []

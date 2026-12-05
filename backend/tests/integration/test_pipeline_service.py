"""M1 P3: run service against the real database."""

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from forge.models import ArtifactVersion, GateDecision, Job, RunEvent
from forge.pipeline import service
from forge.pipeline.states import Gate, IllegalTransitionError, RunState
from tests.integration.pipeline_helpers import (
    content_for,
    new_run,
    run_current_stage,
    state_of,
    through_intake,
)

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]
F = async_sessionmaker[AsyncSession]


async def _approve(f: F, run_id, gate: Gate) -> None:  # type: ignore[no-untyped-def]
    async with f() as s, s.begin():
        await service.decide_gate(s, run_id, gate, "approve", "ok", None)


async def test_full_stub_path_to_delivered(session_factory: F) -> None:
    run = await new_run(session_factory)
    async with session_factory() as s, s.begin():
        await service.start_run(s, run.id)
    await through_intake(session_factory, run, lambda: run_current_stage(session_factory, run))
    for _ in range(2):
        await run_current_stage(session_factory, run)
    assert await state_of(session_factory, run) == "AwaitingGateA"
    await _approve(session_factory, run.id, Gate.A)
    await run_current_stage(session_factory, run)
    await _approve(session_factory, run.id, Gate.B)
    for _ in range(3):
        await run_current_stage(session_factory, run)
    await _approve(session_factory, run.id, Gate.C)
    await run_current_stage(session_factory, run)
    assert await state_of(session_factory, run) == "Delivered"
    async with session_factory() as s:
        # 9 stages + the ClarificationSet version that holds the answers.
        assert await s.scalar(select(func.count()).select_from(ArtifactVersion)) == 10
        assert await s.scalar(select(func.count()).select_from(GateDecision)) == 3
        types = (await s.scalars(select(RunEvent.type).order_by(RunEvent.id))).all()
    assert types[0] == "run_created"
    assert types[-1] == "delivered"
    assert types.count("stage_completed") == 9
    for event in ("questions_ready", "answers_saved", "brief_ready", "brief_confirmed"):
        assert types.count(event) == 1


async def test_gate_blocks_without_decision(session_factory: F) -> None:  # AC-P3.2
    run = await new_run(session_factory)
    async with session_factory() as s, s.begin():
        await service.start_run(s, run.id)
    await through_intake(session_factory, run, lambda: run_current_stage(session_factory, run))
    for _ in range(2):
        await run_current_stage(session_factory, run)
    async with session_factory() as s, s.begin():
        locked = await service.lock_run(s, run.id)
        with pytest.raises(service.GateDecisionRequiredError):
            await service._transition(s, locked, RunState.DESIGNING)
    async with session_factory() as s:
        assert (
            await s.scalar(select(func.count()).select_from(Job).where(Job.status == "queued")) == 0
        )
    # Wrong gate is refused too.
    async with session_factory() as s, s.begin():
        with pytest.raises(service.RunOperationError, match="not waiting for Gate B"):
            await service.decide_gate(s, run.id, Gate.B, "approve", "", None)


async def test_planning_before_gate_b_is_illegal(session_factory: F) -> None:  # AC-M1.3
    run = await new_run(session_factory)
    async with session_factory() as s, s.begin():
        await service.start_run(s, run.id)
        locked = await service.lock_run(s, run.id)
        with pytest.raises(IllegalTransitionError):
            await service._transition(s, locked, RunState.PLANNING)


async def test_gate_reject_reruns_previous_stage(session_factory: F) -> None:
    run = await new_run(session_factory)
    async with session_factory() as s, s.begin():
        await service.start_run(s, run.id)
    await through_intake(session_factory, run, lambda: run_current_stage(session_factory, run))
    for _ in range(2):
        await run_current_stage(session_factory, run)
    async with session_factory() as s, s.begin():
        await service.decide_gate(s, run.id, Gate.A, "reject", "needs more competitors", None)
    assert await state_of(session_factory, run) == "Synthesising"
    assert await run_current_stage(session_factory, run) == RunState.SYNTHESISING
    async with session_factory() as s:
        versions = await s.scalar(
            text(
                "SELECT max(v.version) FROM artifact_versions v JOIN artifacts a"
                " ON a.id = v.artifact_id WHERE a.kind = 'research_dossier'"
            )
        )
    assert versions == 2  # dossier v1 and v2, both kept


async def test_checkpoint_is_atomic(session_factory: F) -> None:  # AC-P3.3
    run = await new_run(session_factory)
    async with session_factory() as s, s.begin():
        await service.start_run(s, run.id)
        job = await s.scalar(select(Job).where(Job.run_id == run.id))
        assert job is not None
        job.status = "running"
        job_id = job.id
    # Invalid content: rejected before anything is written.
    with pytest.raises(ValueError, match="validation"):
        async with session_factory() as s, s.begin():
            await service.complete_stage(s, run.id, RunState.CLARIFYING, job_id, {"bad": 1})
    # Failure after the artifact row is written: the whole checkpoint rolls back.
    with pytest.raises(RuntimeError, match="crash"):
        async with session_factory() as s, s.begin():
            await service.complete_stage(
                s, run.id, RunState.CLARIFYING, job_id, content_for(RunState.CLARIFYING)
            )
            raise RuntimeError("simulated crash before commit")
    async with session_factory() as s:
        assert await s.scalar(select(func.count()).select_from(ArtifactVersion)) == 0
        job_row = await s.get(Job, job_id)
        assert job_row is not None
        assert job_row.status == "running"
    assert await state_of(session_factory, run) == "Clarifying"


async def test_stale_worker_output_is_discarded(session_factory: F) -> None:
    run = await new_run(session_factory)
    async with session_factory() as s, s.begin():
        await service.start_run(s, run.id)
        job = await s.scalar(select(Job).where(Job.run_id == run.id))
        assert job is not None
        job.status = "running"
        job_id = job.id
    async with session_factory() as s, s.begin():
        await service.cancel(s, run.id)
    with pytest.raises(service.StaleStageError):
        async with session_factory() as s, s.begin():
            await service.complete_stage(
                s, run.id, RunState.CLARIFYING, job_id, content_for(RunState.CLARIFYING)
            )
    async with session_factory() as s:
        assert await s.scalar(select(func.count()).select_from(ArtifactVersion)) == 0


async def test_pause_resume_and_budget_rule(session_factory: F) -> None:
    run = await new_run(session_factory, cap="1")
    async with session_factory() as s, s.begin():
        await service.start_run(s, run.id)
    async with session_factory() as s, s.begin():
        await service.pause(s, run.id, "budget")
        locked = await service.lock_run(s, run.id)
        locked.cost_usd = locked.cost_cap_usd
    async with session_factory() as s:
        assert await s.scalar(select(Job.status).where(Job.run_id == run.id)) == "cancelled"
    with pytest.raises(service.RunOperationError, match="raise the cost cap"):
        async with session_factory() as s, s.begin():
            await service.resume(s, run.id)
    from decimal import Decimal

    async with session_factory() as s, s.begin():
        await service.resume(s, run.id, new_cap_usd=Decimal("5"))
    assert await state_of(session_factory, run) == "Clarifying"
    assert await run_current_stage(session_factory, run) == RunState.CLARIFYING


async def test_fail_and_retry(session_factory: F) -> None:
    run = await new_run(session_factory)
    async with session_factory() as s, s.begin():
        await service.start_run(s, run.id)
    async with session_factory() as s, s.begin():
        await s.execute(text("UPDATE jobs SET status = 'failed'"))
        await service.fail(s, run.id, RunState.CLARIFYING, "stub exploded")
    async with session_factory() as s, s.begin():
        with pytest.raises(service.RunOperationError):
            await service.resume(s, run.id)
    async with session_factory() as s, s.begin():
        await service.retry(s, run.id)
    assert await state_of(session_factory, run) == "Clarifying"
    assert await run_current_stage(session_factory, run) == RunState.CLARIFYING

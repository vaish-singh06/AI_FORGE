"""M2 P0: user-input states in the run service (AC-P0.2, AC-P0.4)."""

from datetime import timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from forge.models import Artifact, ArtifactVersion, Job, RunEvent, RunInput
from forge.pipeline import service
from forge.pipeline.states import RunState
from tests.integration.pipeline_helpers import (
    confirm,
    default_answers,
    new_run,
    run_current_stage,
    state_of,
)

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]
F = async_sessionmaker[AsyncSession]


async def _at_answers(f: F):  # type: ignore[no-untyped-def]
    run = await new_run(f)
    async with f() as s, s.begin():
        await service.start_run(s, run.id)
    await run_current_stage(f, run)
    return run


async def test_waiting_for_answers_emits_and_starts_idle_clock(session_factory: F) -> None:
    run = await _at_answers(session_factory)
    assert await state_of(session_factory, run) == "AwaitingAnswers"
    async with session_factory() as s:
        fresh = await service.lock_run(s, run.id)
        assert fresh.last_user_activity_at is not None
        types = (await s.scalars(select(RunEvent.type).order_by(RunEvent.id))).all()
        queued = await s.scalar(select(func.count()).select_from(Job).where(Job.status == "queued"))
    assert types[-1] == "questions_ready"
    assert queued == 0  # nothing runs while the user is deciding


@pytest.mark.parametrize("target", [RunState.BRIEFING, RunState.CLARIFYING])
async def test_leaving_awaiting_answers_needs_the_user(
    session_factory: F, target: RunState
) -> None:
    run = await _at_answers(session_factory)
    async with session_factory() as s, s.begin():
        locked = await service.lock_run(s, run.id)
        with pytest.raises(service.UserActionRequiredError):
            await service._transition(s, locked, target)


async def test_answers_must_cover_every_question(session_factory: F) -> None:
    run = await _at_answers(session_factory)
    one = {"question_id": "Q-1", "source": "text", "value": "x"}  # the set has one question
    for answers in ([], [one, one], [one, {**one, "question_id": "Q-2"}]):
        async with session_factory() as s, s.begin():
            with pytest.raises(service.RunOperationError, match="every question"):
                await service.submit_answers(s, run.id, answers)
    assert await state_of(session_factory, run) == "AwaitingAnswers"


async def test_invalid_answer_is_rejected_and_writes_nothing(session_factory: F) -> None:
    run = await _at_answers(session_factory)
    bad = [{"question_id": "Q-1", "source": "text", "value": "x" * 2001}]
    async with session_factory() as s, s.begin():
        with pytest.raises(ValueError, match="2000"):
            await service.submit_answers(s, run.id, bad)
    async with session_factory() as s:
        assert await s.scalar(select(func.count()).select_from(ArtifactVersion)) == 1


async def test_answers_create_a_new_version_and_keep_the_old(session_factory: F) -> None:
    run = await _at_answers(session_factory)
    await default_answers(session_factory, run)
    assert await state_of(session_factory, run) == "Briefing"
    async with session_factory() as s:
        rows = (
            await s.execute(
                select(ArtifactVersion.version, ArtifactVersion.content)
                .join(Artifact)
                .where(Artifact.kind == "clarification_set")
                .order_by(ArtifactVersion.version)
            )
        ).all()
    assert [r.version for r in rows] == [1, 2]
    assert rows[0].content["answers"] == []
    assert {a["source"] for a in rows[1].content["answers"]} == {"default"}


async def test_answers_refused_in_other_states(session_factory: F) -> None:
    run = await new_run(session_factory)
    async with session_factory() as s, s.begin():
        with pytest.raises(service.RunOperationError, match="not waiting for answers"):
            await service.submit_answers(s, run.id, [])
        with pytest.raises(service.RunOperationError, match="not waiting for the brief"):
            await service.confirm_brief(s, run.id)


async def test_confirm_brief_starts_research(session_factory: F) -> None:
    run = await _at_answers(session_factory)
    await default_answers(session_factory, run)
    await run_current_stage(session_factory, run)  # Briefing
    assert await state_of(session_factory, run) == "AwaitingBrief"
    async with session_factory() as s, s.begin():
        locked = await service.lock_run(s, run.id)
        with pytest.raises(service.UserActionRequiredError):
            await service._transition(s, locked, RunState.RESEARCHING)
    await confirm(session_factory, run)
    assert await state_of(session_factory, run) == "Researching"
    async with session_factory() as s:
        event = await s.scalar(select(RunEvent).where(RunEvent.type == "brief_confirmed"))
        assert event is not None and event.data == {"version": 1, "auto": False}
        assert await s.scalar(select(Job.stage).where(Job.status == "queued")) == "Researching"


async def test_waiting_states_pause_resume_and_cancel(session_factory: F) -> None:
    run = await _at_answers(session_factory)
    async with session_factory() as s, s.begin():
        await service.pause(s, run.id, "idle", "No activity for 30 minutes")
    async with session_factory() as s, s.begin():
        await service.resume(s, run.id)
    assert await state_of(session_factory, run) == "AwaitingAnswers"
    async with session_factory() as s:
        ready = await s.scalar(
            select(func.count()).select_from(RunEvent).where(RunEvent.type == "questions_ready")
        )
    assert ready == 2  # re-announced on resume; the idle clock restarts
    async with session_factory() as s, s.begin():
        await service.cancel(s, run.id)
    assert await state_of(session_factory, run) == "Cancelled"


async def test_run_inputs_cascade_with_run(session_factory: F) -> None:  # AC-P0.4
    run = await new_run(session_factory)
    async with session_factory() as s, s.begin():
        s.add(RunInput(run_id=run.id, kind="text", text="idea", size_bytes=4))
    async with session_factory() as s, s.begin():
        fresh = await service.lock_run(s, run.id)
        await s.delete(fresh)
    async with session_factory() as s:
        assert await s.scalar(select(func.count()).select_from(RunInput)) == 0


async def test_run_inputs_check_constraints(session_factory: F) -> None:
    from sqlalchemy.exc import IntegrityError

    run = await new_run(session_factory)
    for bad in ({"kind": "exe"}, {"kind": "file", "status": "maybe"}):
        with pytest.raises(IntegrityError):
            async with session_factory() as s, s.begin():
                s.add(RunInput(run_id=run.id, **bad))


async def test_activity_clock_moves_on_user_actions(session_factory: F) -> None:
    run = await _at_answers(session_factory)
    async with session_factory() as s, s.begin():
        locked = await service.lock_run(s, run.id)
        locked.last_user_activity_at = service.utcnow() - timedelta(hours=1)
    await default_answers(session_factory, run)
    async with session_factory() as s:
        fresh = await service.lock_run(s, run.id)
        assert fresh.last_user_activity_at is not None
        assert service.utcnow() - fresh.last_user_activity_at < timedelta(minutes=1)

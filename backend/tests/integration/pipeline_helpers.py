"""Helpers for pipeline integration tests: build a user/project/run and fake a worker."""

from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from forge.contracts.registry import STAGE_CONTRACTS
from forge.models import Job, Project, Run, User
from forge.pipeline import service
from forge.pipeline.states import RunState
from tests.unit.test_contracts import MINIMAL


def content_for(stage: RunState) -> dict[str, Any]:
    return MINIMAL[STAGE_CONTRACTS[stage].KIND]


async def new_run(
    factory: async_sessionmaker[AsyncSession], *, cap: str = "15", email: str = "p@example.com"
) -> Run:
    async with factory() as s, s.begin():
        user = User(email=email, display_name="P", password_hash="x")
        s.add(user)
        await s.flush()
        project = Project(owner_id=user.id, title="T", idea_text="An idea for testing.")
        s.add(project)
        await s.flush()
        return await service.create_run(s, project, Decimal(cap))


async def run_current_stage(factory: async_sessionmaker[AsyncSession], run: Run) -> RunState:
    """Pretend to be a worker: claim the queued job and complete it with valid content."""
    async with factory() as s, s.begin():
        job = await s.scalar(select(Job).where(Job.run_id == run.id, Job.status == "queued"))
        assert job is not None, "no queued job"
        job.status = "running"
        stage = RunState(job.stage)
        job_id = job.id
    async with factory() as s, s.begin():
        await service.complete_stage(s, run.id, stage, job_id, content_for(stage))
    return stage


async def state_of(factory: async_sessionmaker[AsyncSession], run: Run) -> str:
    async with factory() as s:
        fresh = await s.get(Run, run.id)
        assert fresh is not None
        return fresh.state

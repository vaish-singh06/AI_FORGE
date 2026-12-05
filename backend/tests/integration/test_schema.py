"""M1 P0: core schema constraints and privileges."""

from decimal import Decimal

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

import forge.models  # noqa: F401
from forge.db.base import Base
from forge.models import Project, Run, RunEvent, User

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

EXPECTED_TABLES = {
    "users", "sessions", "login_attempts", "projects", "runs", "run_events", "jobs",
    "artifacts", "artifact_versions", "sources", "snapshots", "claims", "claim_sources",
    "contradictions", "gate_decisions", "plans", "phases", "acceptance_criteria",
    "service_requirements", "exports", "llm_calls", "provider_credentials", "run_inputs",
    "research_missions",
    "snapshot_paragraphs", "run_sources", "search_calls",
}  # fmt: skip


async def _user_project_run(s: AsyncSession) -> tuple[User, Project, Run]:
    user = User(email="a@example.com", display_name="A", password_hash="x")
    s.add(user)
    await s.flush()
    project = Project(owner_id=user.id, title="T", idea_text="idea")
    s.add(project)
    await s.flush()
    run = Run(project_id=project.id, cost_cap_usd=Decimal("15"))
    s.add(run)
    await s.flush()
    return user, project, run


async def test_all_tables_exist(app_engine: AsyncEngine) -> None:
    async with app_engine.connect() as conn:
        names = set(await conn.run_sync(lambda c: inspect(c).get_table_names()))
    assert names >= EXPECTED_TABLES
    assert {t.name for t in Base.metadata.sorted_tables} == EXPECTED_TABLES


async def test_app_role_can_write_rows(session_factory: async_sessionmaker[AsyncSession]) -> None:
    async with session_factory() as s, s.begin():
        _, _, run = await _user_project_run(s)
        s.add(RunEvent(run_id=run.id, type="run_created"))
    async with session_factory() as s:
        count = await s.scalar(text("SELECT count(*) FROM run_events"))
    assert count == 1


async def test_invalid_state_rejected(session_factory: async_sessionmaker[AsyncSession]) -> None:
    async with session_factory() as s:
        _, _, run = await _user_project_run(s)
        run.state = "Teleporting"
        with pytest.raises(IntegrityError, match="ck_runs_state_valid"):
            await s.flush()


async def test_orphan_fk_rejected(session_factory: async_sessionmaker[AsyncSession]) -> None:
    import uuid

    async with session_factory() as s:
        s.add(Run(project_id=uuid.uuid4(), cost_cap_usd=Decimal("1")))
        with pytest.raises(IntegrityError, match="fk_runs_project_id_projects"):
            await s.flush()


async def test_email_unique_case_insensitive(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as s:
        s.add(User(email="Same@Example.com", display_name="1", password_hash="x"))
        await s.flush()
        s.add(User(email="same@example.com", display_name="2", password_hash="x"))
        with pytest.raises(IntegrityError, match="uq_users_email_lower"):
            await s.flush()


async def test_deleting_project_cascades(session_factory: async_sessionmaker[AsyncSession]) -> None:
    async with session_factory() as s, s.begin():
        _, project, run = await _user_project_run(s)
        s.add(RunEvent(run_id=run.id, type="run_created"))
    async with session_factory() as s, s.begin():
        await s.execute(text("DELETE FROM projects WHERE id = :id"), {"id": project.id})
    async with session_factory() as s:
        assert await s.scalar(text("SELECT count(*) FROM runs")) == 0
        assert await s.scalar(text("SELECT count(*) FROM run_events")) == 0


async def test_one_active_job_per_stage(session_factory: async_sessionmaker[AsyncSession]) -> None:
    async with session_factory() as s:
        _, _, run = await _user_project_run(s)
        insert = text("INSERT INTO jobs (run_id, stage) VALUES (:r, 'Clarifying')")
        await s.execute(insert, {"r": run.id})
        with pytest.raises(IntegrityError, match="uq_jobs_active_run_stage"):
            await s.execute(insert, {"r": run.id})


async def test_app_role_cannot_change_schema(app_engine: AsyncEngine) -> None:
    async with app_engine.connect() as conn:
        with pytest.raises(DBAPIError, match="must be owner"):
            await conn.execute(text("ALTER TABLE runs ADD COLUMN hacked int"))

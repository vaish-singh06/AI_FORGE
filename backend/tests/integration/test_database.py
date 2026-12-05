"""Database behaviour against a real Postgres: migrations, roles, readiness."""

import asyncio
from collections.abc import Callable
from typing import Any

import asyncpg
import pytest
from alembic import command
from fastapi import FastAPI

from forge.core.config import Settings
from forge.main import create_app
from tests.integration.conftest import (
    UnsafeTestDatabaseError,
    alembic_config,
    ensure_test_database,
)

pytestmark = pytest.mark.integration


def _plain(url: str) -> str:
    return url.replace("postgresql+asyncpg://", "postgresql://")


async def _current_revision(url: str) -> str | None:
    conn = await asyncpg.connect(_plain(url))
    try:
        row = await conn.fetchrow("SELECT version_num FROM alembic_version")
        return None if row is None else str(row["version_num"])
    finally:
        await conn.close()


def test_guard_refuses_non_test_database() -> None:  # AC-P4.5
    with pytest.raises(UnsafeTestDatabaseError):
        ensure_test_database("postgresql://u:p@localhost/forge")
    assert ensure_test_database("postgresql://u:p@localhost/forge_test").endswith("_test")


@pytest.mark.asyncio
async def test_migrated_to_baseline(migrated: str) -> None:  # AC-P4.1
    assert await _current_revision(migrated) == _head()


def _head() -> str:
    from alembic.script import ScriptDirectory

    head = ScriptDirectory.from_config(alembic_config("unused")).get_current_head()
    assert head is not None
    return head


def test_upgrade_downgrade_upgrade_cycle(migrated: str) -> None:  # AC-P4.2
    # Sync test: Alembic's async env.py starts its own event loop.
    cfg = alembic_config(migrated)
    command.downgrade(cfg, "base")
    assert asyncio.run(_current_revision(migrated)) is None
    command.upgrade(cfg, "head")
    assert asyncio.run(_current_revision(migrated)) == _head()


@pytest.mark.asyncio
async def test_app_role_cannot_change_schema(migrated: str, app_db_url: str) -> None:  # AC-P4.3
    conn = await asyncpg.connect(_plain(app_db_url))
    try:
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await conn.execute("CREATE TABLE should_fail (id int)")
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await conn.execute("DROP EXTENSION pgcrypto")
        assert await conn.fetchval("SELECT current_user") == "forge_app"
        assert (
            await conn.fetchval("SELECT rolsuper FROM pg_roles WHERE rolname = 'forge_app'")
            is False
        )
    finally:
        await conn.close()


@pytest.mark.asyncio
async def test_app_role_gets_rights_on_new_tables(migrated: str, app_db_url: str) -> None:
    owner = await asyncpg.connect(_plain(migrated))
    app = await asyncpg.connect(_plain(app_db_url))
    try:
        await owner.execute(
            "CREATE TABLE privs_probe (id uuid PRIMARY KEY DEFAULT gen_random_uuid())"
        )
        await app.execute("INSERT INTO privs_probe DEFAULT VALUES")
        assert await app.fetchval("SELECT count(*) FROM privs_probe") == 1
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await app.execute("DROP TABLE privs_probe")
    finally:
        await owner.execute("DROP TABLE IF EXISTS privs_probe")
        await owner.close()
        await app.close()


@pytest.mark.asyncio
async def test_statement_timeout_applied(migrated: str, app_db_url: str) -> None:
    settings = Settings(_env_file=None, database_url=app_db_url, app_env="test")  # type: ignore[call-arg]
    from forge.db.session import create_engine

    engine = create_engine(settings)
    try:
        async with engine.connect() as conn:
            from sqlalchemy import text

            assert (await conn.execute(text("SHOW statement_timeout"))).scalar() == "15s"
            assert (await conn.execute(text("SHOW lock_timeout"))).scalar() == "5s"
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_ready_ok_with_real_database(
    migrated: str,
    app_db_url: str,
    make_client: Callable[[FastAPI], Any],
) -> None:  # AC-P4.4 (healthy half)
    settings = Settings(  # type: ignore[call-arg]
        _env_file=None, database_url=app_db_url, app_env="test", trusted_hosts=["testserver"]
    )
    async for client in make_client(create_app(settings)):
        resp = await client.get("/api/v1/health/ready")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "database": "ok"}


async def _exec(url: str, *sql: str) -> list[Any]:
    conn = await asyncpg.connect(_plain(url))
    try:
        out = []
        for statement in sql:
            out.append(await conn.fetch(statement))
        return out
    finally:
        await conn.close()


def test_0004_downgrade_with_m2_rows(migrated: str) -> None:  # AC-P0.3 (M2)
    """Downgrading past 0004 removes M2-only rows instead of failing on the old CHECKs."""
    cfg = alembic_config(migrated)
    asyncio.run(
        _exec(
            migrated,
            "INSERT INTO users (email, display_name, password_hash)"
            " VALUES ('mig@example.com', 'M', 'x')",
            "INSERT INTO projects (owner_id, title, idea_text)"
            " SELECT id, 'T', 'idea' FROM users WHERE email = 'mig@example.com'",
            "INSERT INTO runs (project_id, state, cost_cap_usd)"
            " SELECT id, 'AwaitingAnswers', 1 FROM projects WHERE title = 'T'",
            "INSERT INTO run_inputs (run_id, kind, text) SELECT id, 'text', 'idea' FROM runs"
            " WHERE state = 'AwaitingAnswers'",
        )
    )
    try:
        command.downgrade(cfg, "0003_provider_credentials")
        (runs,) = asyncio.run(_exec(migrated, "SELECT count(*) AS n FROM runs"))
        assert runs[0]["n"] == 0
        command.upgrade(cfg, "head")
        assert asyncio.run(_current_revision(migrated)) == _head()
    finally:
        command.upgrade(cfg, "head")
        asyncio.run(_exec(migrated, "DELETE FROM users WHERE email = 'mig@example.com'"))


def test_0005_downgrade_with_size_override(migrated: str) -> None:  # M2 P3
    """0005 down: the size_changed events go, the column goes, and upgrading again works."""
    cfg = alembic_config(migrated)
    asyncio.run(
        _exec(
            migrated,
            "INSERT INTO users (email, display_name, password_hash)"
            " VALUES ('size@example.com', 'S', 'x')",
            "INSERT INTO projects (owner_id, title, idea_text)"
            " SELECT id, 'SZ', 'idea' FROM users WHERE email = 'size@example.com'",
            "INSERT INTO runs (project_id, state, cost_cap_usd, size_override)"
            " SELECT id, 'Clarifying', 1, 'M' FROM projects WHERE title = 'SZ'",
            "INSERT INTO run_events (run_id, type, message) SELECT r.id, 'size_changed', 'x'"
            " FROM runs r JOIN projects p ON p.id = r.project_id WHERE p.title = 'SZ'",
        )
    )
    try:
        command.downgrade(cfg, "0004_intake")
        (events,) = asyncio.run(
            _exec(migrated, "SELECT count(*) AS n FROM run_events WHERE type = 'size_changed'")
        )
        assert events[0]["n"] == 0
        command.upgrade(cfg, "head")
        assert asyncio.run(_current_revision(migrated)) == _head()
    finally:
        command.upgrade(cfg, "head")
        asyncio.run(_exec(migrated, "DELETE FROM users WHERE email = 'size@example.com'"))


def test_0007_downgrade_with_m3_rows(migrated: str) -> None:  # AC-P0.2 (M3)
    """0007 down with snapshots, sources, links, search calls and M3 events, then up again."""
    cfg = alembic_config(migrated)
    asyncio.run(
        _exec(
            migrated,
            "INSERT INTO users (email, display_name, password_hash)"
            " VALUES ('ret@example.com', 'R', 'x')",
            "INSERT INTO projects (owner_id, title, idea_text)"
            " SELECT id, 'RT', 'idea' FROM users WHERE email = 'ret@example.com'",
            "INSERT INTO runs (project_id, state, cost_cap_usd, fetch_budget, fetches_used)"
            " SELECT id, 'Researching', 1, 3, 1 FROM projects WHERE title = 'RT'",
            "INSERT INTO snapshots (id, text, word_count)"
            " VALUES (repeat('a', 64), 'hello world', 2)",
            "INSERT INTO snapshot_paragraphs (snapshot_id, n, text, char_start, char_end)"
            " VALUES (repeat('a', 64), 1, 'hello world', 0, 11)",
            "INSERT INTO sources (url, normalised_url, fetched_at, status, tier, snapshot_id)"
            " VALUES ('https://a.example/', 'https://a.example/', now(), 'ok', 'T2',"
            " repeat('a', 64))",
            "INSERT INTO run_sources (run_id, source_id, normalised_url)"
            " SELECT r.id, s.id, s.normalised_url FROM runs r, sources s"
            " WHERE r.fetch_budget = 3",
            "INSERT INTO search_calls (user_id, provider, query_sha256, ok)"
            " SELECT id, 'mock', repeat('a', 64), true FROM users WHERE email = 'ret@example.com'",
            "INSERT INTO provider_credentials (user_id, provider, kind, label)"
            " SELECT id, 'tavily', 'search', 'S' FROM users WHERE email = 'ret@example.com'",
            "INSERT INTO run_events (run_id, type, message)"
            " SELECT id, 'budget_exhausted', 'x' FROM runs WHERE fetch_budget = 3",
        )
    )
    try:
        command.downgrade(cfg, "0006_auto_confirm_brief")
        (events, creds) = asyncio.run(
            _exec(
                migrated,
                "SELECT count(*) AS n FROM run_events WHERE type = 'budget_exhausted'",
                "SELECT count(*) AS n FROM provider_credentials WHERE provider = 'tavily'",
            )
        )
        assert events[0]["n"] == 0 and creds[0]["n"] == 0
        command.upgrade(cfg, "head")
        assert asyncio.run(_current_revision(migrated)) == _head()
    finally:
        command.upgrade(cfg, "head")
        asyncio.run(
            _exec(
                migrated,
                "DELETE FROM users WHERE email = 'ret@example.com'",
                "DELETE FROM sources",
                "DELETE FROM snapshots",
            )
        )


def test_models_match_migrations(migrated: str) -> None:  # M3 P0: no drift between ORM and DB
    """Alembic's autogenerate finds nothing to change: the models and migrations agree."""
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from sqlalchemy.ext.asyncio import create_async_engine

    import forge.models  # noqa: F401  registers every table
    from forge.db.base import Base

    def _diff(conn: Any) -> list[Any]:
        ctx = MigrationContext.configure(conn, opts={"compare_type": True})
        return list(compare_metadata(ctx, Base.metadata))

    async def _run() -> list[Any]:
        url = migrated.split("://", 1)[1]
        engine = create_async_engine(f"postgresql+asyncpg://{url}")
        try:
            async with engine.connect() as conn:
                return await conn.run_sync(_diff)
        finally:
            await engine.dispose()

    diff = asyncio.run(_run())
    assert diff == [], diff


@pytest.mark.asyncio
async def test_app_role_rights_on_m3_tables(migrated: str, app_db_url: str) -> None:  # AC-P0.3
    """The app role can read and write the retrieval tables but not change or drop them."""
    app = await asyncpg.connect(_plain(app_db_url))
    try:
        for table in ("snapshots", "snapshot_paragraphs", "sources", "run_sources", "search_calls"):
            await app.fetchval(f"SELECT count(*) FROM {table}")  # noqa: S608 - fixed names
            privs = await app.fetchval(
                "SELECT has_table_privilege(current_user, $1, 'INSERT, UPDATE, DELETE')", table
            )
            assert privs is True, table
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await app.execute("ALTER TABLE snapshots ADD COLUMN x int")
        with pytest.raises(asyncpg.CheckViolationError):
            await app.execute(
                "INSERT INTO snapshots (id, text, word_count) VALUES ('nothex', 'x', 1)"
            )
    finally:
        await app.close()


def test_0008_downgrade_with_m4_rows(migrated: str) -> None:  # AC-P0.2 (M4)
    """0008 down with missions, claims, sources, contradictions and M4 events, then up again.
    M2 and M3 rows (run, snapshot, source) survive both directions."""
    cfg = alembic_config(migrated)
    asyncio.run(
        _exec(
            migrated,
            "INSERT INTO users (email, display_name, password_hash)"
            " VALUES ('m4@example.com', 'R', 'x')",
            "INSERT INTO projects (owner_id, title, idea_text)"
            " SELECT id, 'M4T', 'idea' FROM users WHERE email = 'm4@example.com'",
            "INSERT INTO runs (project_id, state, cost_cap_usd, fetch_budget)"
            " SELECT id, 'Researching', 1, 7 FROM projects WHERE title = 'M4T'",
            "INSERT INTO snapshots (id, text, word_count)"
            " VALUES (repeat('b', 64), 'hello world', 2)",
            "INSERT INTO research_missions (run_id, scout, missions)"
            " SELECT id, 'EF', ARRAY['E','F'] FROM runs WHERE fetch_budget = 7",
            "INSERT INTO claims (run_id, mission, scout, statement, kind, idem_key)"
            " SELECT id, 'A', 'A', 'one', 'fact', 'A:1:1:1' FROM runs WHERE fetch_budget = 7",
            "INSERT INTO claims (run_id, mission, scout, statement, kind, idem_key)"
            " SELECT id, 'A', 'A', 'two', 'fact', 'A:1:1:2' FROM runs WHERE fetch_budget = 7",
            "INSERT INTO claim_sources (claim_id, snapshot_id, paragraphs, cited_text)"
            " SELECT id, repeat('b', 64), ARRAY[1], 'hello world'"
            " FROM claims WHERE statement = 'one'",
            "INSERT INTO contradictions (run_id, claim_a_id, claim_b_id, reason, detected_by)"
            " SELECT a.run_id, LEAST(a.id, b.id), GREATEST(a.id, b.id), 'x', 'rule'"
            " FROM claims a, claims b WHERE a.statement = 'one' AND b.statement = 'two'",
            "INSERT INTO run_events (run_id, type, message)"
            " SELECT id, 'scout_progress', 'x' FROM runs WHERE fetch_budget = 7",
        )
    )
    try:
        command.downgrade(cfg, "0007_retrieval")
        (events, snaps, runs) = asyncio.run(
            _exec(
                migrated,
                "SELECT count(*) AS n FROM run_events WHERE type = 'scout_progress'",
                "SELECT count(*) AS n FROM snapshots WHERE id = repeat('b', 64)",
                "SELECT count(*) AS n FROM runs WHERE fetch_budget = 7",
            )
        )
        assert events[0]["n"] == 0 and snaps[0]["n"] == 1 and runs[0]["n"] == 1
        command.upgrade(cfg, "head")
        assert asyncio.run(_current_revision(migrated)) == _head()
    finally:
        command.upgrade(cfg, "head")
        asyncio.run(
            _exec(
                migrated,
                "DELETE FROM users WHERE email = 'm4@example.com'",
                "DELETE FROM snapshots WHERE id = repeat('b', 64)",
            )
        )


@pytest.mark.asyncio
async def test_app_role_rights_on_m4_tables(migrated: str, app_db_url: str) -> None:  # AC-P0.3
    """The app role can use the claim store but not change it; rows obey the M4 checks."""
    app = await asyncpg.connect(_plain(app_db_url))
    try:
        for table in ("research_missions", "claims", "claim_sources", "contradictions"):
            privs = await app.fetchval(
                "SELECT has_table_privilege(current_user, $1, 'SELECT, INSERT, UPDATE, DELETE')",
                table,
            )
            assert privs is True, table
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await app.execute("ALTER TABLE claims ADD COLUMN x int")
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await app.execute("DROP TABLE contradictions")
    finally:
        await app.close()

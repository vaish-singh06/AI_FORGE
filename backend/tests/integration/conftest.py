"""Fixtures for tests that need a real Postgres test database.

Needs two env vars (set in .env by `make setup`, and in CI):
  TEST_DATABASE_URL             forge_app role  -> what the app uses
  TEST_MIGRATIONS_DATABASE_URL  owner role      -> runs migrations
Both must point at a database whose name ends in `_test`; anything else aborts,
so tests can never touch development or production data.
"""

import os
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlparse

import pytest
from alembic import command
from alembic.config import Config

BACKEND_DIR = Path(__file__).resolve().parents[2]


class UnsafeTestDatabaseError(RuntimeError):
    pass


def ensure_test_database(url: str) -> str:
    """Return the URL unchanged if it names a *_test database, else refuse."""
    name = urlparse(url).path.lstrip("/")
    if not name.endswith("_test"):
        raise UnsafeTestDatabaseError(
            f"Refusing to run tests against database {name!r}: its name must end in '_test'."
        )
    return url


def _env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        if os.environ.get("REQUIRE_INTEGRATION") == "1":
            pytest.fail(f"{name} is not set but REQUIRE_INTEGRATION=1")
        pytest.skip(f"{name} not set; integration tests skipped")
    return ensure_test_database(value)


def alembic_config(url: str) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.attributes["database_url"] = url
    return cfg


@pytest.fixture(scope="session")
def app_db_url() -> str:
    return _env("TEST_DATABASE_URL")


@pytest.fixture(scope="session")
def owner_db_url() -> str:
    return _env("TEST_MIGRATIONS_DATABASE_URL")


@pytest.fixture(scope="session")
def migrated(owner_db_url: str) -> Iterator[str]:
    """Bring the test database to the latest migration once per test session."""
    command.upgrade(alembic_config(owner_db_url), "head")
    yield owner_db_url


# ---- async engines and per-test cleanup (M1) ----------------------------------------
from collections.abc import AsyncIterator  # noqa: E402

import pytest_asyncio  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import (  # noqa: E402
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from forge.db.base import Base  # noqa: E402
from forge.db.session import to_async_url  # noqa: E402


@pytest_asyncio.fixture(scope="session")
async def app_engine(migrated: str, app_db_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(to_async_url(app_db_url))
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture(scope="session")
async def owner_engine(migrated: str) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(to_async_url(migrated))
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def clean_db(owner_engine: AsyncEngine) -> AsyncIterator[None]:
    """Empty every application table after the test (runs as owner: TRUNCATE needs it)."""
    yield
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    async with owner_engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@pytest_asyncio.fixture
async def session_factory(
    app_engine: AsyncEngine, clean_db: None
) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(app_engine, expire_on_commit=False)


# ---- API client against the real test database (M1) -------------------------------
from collections.abc import Callable  # noqa: E402
from typing import Any  # noqa: E402

import httpx  # noqa: E402

from forge.auth.passwords import hash_password  # noqa: E402
from forge.core.config import Settings  # noqa: E402
from forge.main import create_app  # noqa: E402
from forge.models import User  # noqa: E402

TEST_PASSWORD = "correct horse battery staple"


@pytest.fixture
def db_settings(make_settings: Callable[..., Settings], app_db_url: str) -> Settings:
    return make_settings(database_url=app_db_url)


@pytest_asyncio.fixture
async def api(
    db_settings: Settings, make_client: Callable[..., Any], clean_db: None
) -> AsyncIterator[httpx.AsyncClient]:
    async for c in make_client(create_app(db_settings)):
        yield c


@pytest_asyncio.fixture
async def make_user(
    session_factory: async_sessionmaker[AsyncSession],
) -> Callable[..., Any]:
    async def _make(email: str = "alice@example.com", *, active: bool = True) -> User:
        async with session_factory() as s, s.begin():
            user = User(
                email=email,
                display_name=email.split("@")[0],
                password_hash=hash_password(TEST_PASSWORD),
                is_active=active,
            )
            s.add(user)
        return user

    return _make


async def login(
    client: httpx.AsyncClient, email: str, password: str = TEST_PASSWORD
) -> httpx.Response:
    token = (await client.get("/api/v1/auth/csrf")).json()["csrf_token"]
    return await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
        headers={"X-CSRF-Token": token},
    )


def csrf_headers(client: httpx.AsyncClient) -> dict[str, str]:
    return {"X-CSRF-Token": client.cookies.get("forge_csrf") or ""}


@pytest.fixture
def info_logs(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> Iterator[pytest.CaptureFixture[str]]:
    """INFO logs written to pytest's captured stdout (tests otherwise log at WARNING), so a
    "nothing sensitive in the logs" check really sees the request and audit lines."""
    from forge.core.logging import configure_logging

    configure_logging("INFO")
    # create_app reconfigures logging from its settings (WARNING in tests); whichever fixture
    # runs first, keep INFO for this test.
    monkeypatch.setattr(
        "forge.main.configure_logging", lambda _level, **kw: configure_logging("INFO", **kw)
    )
    try:
        yield capsys
    finally:
        configure_logging("WARNING")

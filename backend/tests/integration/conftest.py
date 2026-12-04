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

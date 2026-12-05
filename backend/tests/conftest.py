"""Shared test fixtures."""

import base64
import os
from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI

from forge.core.config import Settings
from forge.main import create_app

# Unit tests point at a port where nothing listens, so no test can touch a real database.
UNREACHABLE_DB = "postgresql://forge_app:test@127.0.0.1:1/forge_test"


# Test-only provider-key encryption key: 32 known bytes, built at runtime (not a real secret).
TEST_ENCRYPTION_KEY = base64.b64encode(b"forge-test-only!" * 2).decode()


@pytest.fixture
def make_settings() -> Callable[..., Settings]:
    def _make(**overrides: Any) -> Settings:
        values: dict[str, Any] = {
            "app_env": "test",
            "database_url": UNREACHABLE_DB,
            "trusted_hosts": ["testserver", "localhost"],
            "cors_allowed_origins": ["http://localhost:5173"],
            "log_level": "WARNING",
            # 32 fixed bytes, base64: test-only key for provider-credential encryption.
            "credential_encryption_key": TEST_ENCRYPTION_KEY,
        }
        values.update(overrides)
        return Settings(_env_file=None, **values)  # type: ignore[call-arg]

    return _make


@pytest.fixture
def make_client() -> Callable[[FastAPI], Any]:
    async def _client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
                yield c

    return _client


@pytest_asyncio.fixture
async def client(
    make_settings: Callable[..., Settings], make_client: Callable[[FastAPI], Any]
) -> AsyncIterator[httpx.AsyncClient]:
    async for c in make_client(create_app(make_settings())):
        yield c


def test_database_url() -> str | None:
    """URL of the real test database for integration tests, if one is configured."""
    return os.environ.get("TEST_DATABASE_URL")

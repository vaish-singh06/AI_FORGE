"""HTTP behaviour of the app shell: health, headers, CORS, errors, limits, docs."""

import uuid
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from forge.core.config import Settings
from forge.main import create_app

SECURITY_HEADERS = {
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "no-referrer",
    "cross-origin-opener-policy": "same-origin",
    "content-security-policy": "default-src 'none'; frame-ancestors 'none'",
}

pytestmark = pytest.mark.asyncio


async def test_live_returns_ok_with_security_headers(client: httpx.AsyncClient) -> None:  # AC-P2.1
    resp = await client.get("/api/v1/health/live")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
    for header, value in SECURITY_HEADERS.items():
        assert resp.headers[header] == value
    assert "permissions-policy" in resp.headers
    assert "strict-transport-security" not in resp.headers  # only staging/production


async def test_request_id_generated_and_echoed(client: httpx.AsyncClient) -> None:
    resp = await client.get("/api/v1/health/live")
    uuid.UUID(resp.headers["x-request-id"])
    rid = str(uuid.uuid4())
    resp = await client.get("/api/v1/health/live", headers={"X-Request-ID": rid})
    assert resp.headers["x-request-id"] == rid


async def test_invalid_request_id_is_replaced(client: httpx.AsyncClient) -> None:
    resp = await client.get("/api/v1/health/live", headers={"X-Request-ID": "<script>"})
    assert resp.headers["x-request-id"] != "<script>"
    uuid.UUID(resp.headers["x-request-id"])


async def test_version(client: httpx.AsyncClient) -> None:
    resp = await client.get("/api/v1/version")
    assert resp.status_code == 200
    assert set(resp.json()) == {"version", "git_sha"}


async def test_ready_returns_503_when_database_down(client: httpx.AsyncClient) -> None:  # AC-P4.4
    resp = await client.get("/api/v1/health/ready")
    assert resp.status_code == 503
    assert resp.json() == {"status": "unavailable", "database": "unavailable"}
    assert "127.0.0.1" not in resp.text  # no connection details leak


async def test_unhandled_error_is_generic_problem(
    make_settings: Callable[..., Settings], make_client: Callable[[FastAPI], Any]
) -> None:  # AC-P2.3
    app = create_app(make_settings())

    @app.get("/api/v1/boom")
    async def boom() -> None:
        raise RuntimeError("secret internal detail")

    async for c in make_client(app):
        resp = await c.get("/api/v1/boom")
    assert resp.status_code == 500
    assert resp.headers["content-type"] == "application/problem+json"
    body = resp.json()
    assert body["title"] == "Internal server error"
    assert body["request_id"] == resp.headers["x-request-id"]
    assert "secret internal detail" not in resp.text
    assert "Traceback" not in resp.text
    assert resp.headers["x-content-type-options"] == "nosniff"  # headers apply to errors too


async def test_not_found_is_problem_json(client: httpx.AsyncClient) -> None:
    resp = await client.get("/api/v1/does-not-exist")
    assert resp.status_code == 404
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json()["status"] == 404


async def test_disallowed_origin_gets_no_cors_headers(client: httpx.AsyncClient) -> None:  # AC-P2.4
    resp = await client.get("/api/v1/health/live", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in resp.headers
    resp = await client.get("/api/v1/health/live", headers={"Origin": "http://localhost:5173"})
    assert resp.headers["access-control-allow-origin"] == "http://localhost:5173"


async def test_untrusted_host_rejected(client: httpx.AsyncClient) -> None:
    resp = await client.get("/api/v1/health/live", headers={"Host": "evil.example"})
    assert resp.status_code == 400


async def test_body_over_limit_returns_413(client: httpx.AsyncClient) -> None:  # AC-P2.8
    resp = await client.post("/api/v1/health/live", content=b"x" * (1_048_576 + 1))
    assert resp.status_code == 413
    assert resp.json()["title"] == "Payload too large"


async def test_streamed_body_over_limit_returns_413(
    make_settings: Callable[..., Settings], make_client: Callable[[FastAPI], Any]
) -> None:
    app = create_app(make_settings(max_request_body_bytes=2048))

    @app.post("/api/v1/echo")
    async def echo(payload: dict[str, str]) -> dict[str, str]:
        return payload

    async def chunks() -> Any:
        for _ in range(10):
            yield b"x" * 1024

    async for c in make_client(app):
        resp = await c.post("/api/v1/echo", content=chunks())
    assert resp.status_code == 413


async def test_validation_error_hides_submitted_values(
    make_settings: Callable[..., Settings], make_client: Callable[[FastAPI], Any]
) -> None:
    app = create_app(make_settings())

    @app.post("/api/v1/echo")
    async def echo(payload: dict[str, int]) -> dict[str, int]:
        return payload

    async for c in make_client(app):
        resp = await c.post("/api/v1/echo", json={"n": "my-secret-value"})
    assert resp.status_code == 422
    assert resp.json()["title"] == "Validation error"
    assert "my-secret-value" not in resp.text


@pytest.mark.parametrize(("env", "expected"), [("local", 200), ("production", 404)])
async def test_docs_only_outside_production(
    env: str,
    expected: int,
    make_settings: Callable[..., Settings],
    make_client: Callable[[FastAPI], Any],
) -> None:  # AC-P2.6
    async for c in make_client(create_app(make_settings(app_env=env))):
        assert (await c.get("/docs")).status_code == expected
        assert (await c.get("/openapi.json")).status_code == expected


async def test_hsts_in_production(
    make_settings: Callable[..., Settings], make_client: Callable[[FastAPI], Any]
) -> None:
    async for c in make_client(create_app(make_settings(app_env="production"))):
        resp = await c.get("/api/v1/health/live")
    assert resp.headers["strict-transport-security"].startswith("max-age=")

"""M1 P1: authentication, sessions, CSRF and throttling against the real database."""

from collections.abc import Callable
from typing import Any

import httpx
import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from forge.models import Session
from tests.integration.conftest import TEST_PASSWORD, csrf_headers, login

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


async def test_login_sets_secure_cookies_and_stores_only_hash(
    api: httpx.AsyncClient,
    make_user: Callable[..., Any],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:  # AC-P1.1
    await make_user()
    r = await login(api, "ALICE@example.com")
    assert r.status_code == 200, r.text
    assert r.json()["email"] == "alice@example.com"
    cookies = [v for k, v in r.headers.multi_items() if k == "set-cookie"]
    session_cookie = next(c for c in cookies if c.startswith("forge_session="))
    assert "HttpOnly" in session_cookie
    assert "samesite=lax" in session_cookie.lower()
    token = api.cookies.get("forge_session")
    assert token
    async with session_factory() as s:
        stored = (await s.scalars(select(Session.token_hash))).all()
    assert len(stored) == 1
    assert stored[0] != token
    assert len(stored[0]) == 64


async def test_me_requires_session(api: httpx.AsyncClient, make_user: Callable[..., Any]) -> None:
    assert (await api.get("/api/v1/auth/me")).status_code == 401
    await make_user()
    await login(api, "alice@example.com")
    assert (await api.get("/api/v1/auth/me")).json()["display_name"] == "alice"


async def test_wrong_password_and_unknown_user_look_the_same(
    api: httpx.AsyncClient, make_user: Callable[..., Any]
) -> None:
    await make_user()
    a = await login(api, "alice@example.com", "wrong password here")
    b = await login(api, "nobody@example.com", "wrong password here")
    assert a.status_code == b.status_code == 401
    assert a.json()["detail"] == b.json()["detail"] == "Invalid email or password."


async def test_inactive_user_cannot_login(
    api: httpx.AsyncClient, make_user: Callable[..., Any]
) -> None:
    await make_user("off@example.com", active=False)
    assert (await login(api, "off@example.com")).status_code == 401


async def test_throttle_after_five_failures(
    api: httpx.AsyncClient, make_user: Callable[..., Any]
) -> None:  # AC-P1.2
    await make_user()
    for _ in range(5):
        assert (await login(api, "alice@example.com", "wrong password here")).status_code == 401
    sixth = await login(api, "alice@example.com", "wrong password here")
    assert sixth.status_code == 429
    assert int(sixth.headers["Retry-After"]) > 0
    # Even the right password is refused while locked out.
    assert (await login(api, "alice@example.com", TEST_PASSWORD)).status_code == 429


async def test_csrf_required_on_unsafe_requests(
    api: httpx.AsyncClient, make_user: Callable[..., Any]
) -> None:  # AC-P1.3
    await make_user()
    body = {"email": "alice@example.com", "password": TEST_PASSWORD}
    assert (await api.post("/api/v1/auth/login", json=body)).status_code == 403
    await api.get("/api/v1/auth/csrf")
    wrong = await api.post("/api/v1/auth/login", json=body, headers={"X-CSRF-Token": "nope"})
    assert wrong.status_code == 403
    evil = await api.post(
        "/api/v1/auth/login",
        json=body,
        headers={**csrf_headers(api), "Origin": "https://evil.example"},
    )
    assert evil.status_code == 403


async def test_logout_revokes_server_side(
    api: httpx.AsyncClient, make_user: Callable[..., Any]
) -> None:  # AC-P1.4
    await make_user()
    await login(api, "alice@example.com")
    old_token = api.cookies.get("forge_session")
    assert (await api.post("/api/v1/auth/logout", headers=csrf_headers(api))).status_code == 204
    api.cookies.set("forge_session", old_token or "")
    assert (await api.get("/api/v1/auth/me")).status_code == 401


async def test_login_rotates_session(
    api: httpx.AsyncClient,
    make_user: Callable[..., Any],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await make_user()
    await login(api, "alice@example.com")
    first = api.cookies.get("forge_session")
    await login(api, "alice@example.com")
    assert api.cookies.get("forge_session") != first
    async with session_factory() as s:
        live = await s.scalar(text("SELECT count(*) FROM sessions WHERE revoked_at IS NULL"))
    assert live == 1


async def test_expired_session_rejected(
    api: httpx.AsyncClient,
    make_user: Callable[..., Any],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await make_user()
    await login(api, "alice@example.com")
    async with session_factory() as s, s.begin():
        await s.execute(text("UPDATE sessions SET last_seen_at = now() - interval '13 hours'"))
    assert (await api.get("/api/v1/auth/me")).status_code == 401


async def test_no_secrets_in_logs(
    api: httpx.AsyncClient, make_user: Callable[..., Any], info_logs: pytest.CaptureFixture[str]
) -> None:  # AC-P1.5
    await make_user()
    await login(api, "alice@example.com")
    await login(api, "alice@example.com", "wrong password here")
    out = info_logs.readouterr()
    logs = out.out + out.err
    assert "login_failed" in logs  # the capture worked, so the checks below mean something
    assert TEST_PASSWORD not in logs
    assert "wrong password here" not in logs
    assert (api.cookies.get("forge_session") or "@@") not in logs

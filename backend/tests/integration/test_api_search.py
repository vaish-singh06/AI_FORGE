"""M3 P1: search keys, the search console, the ledger and the cost cap (AC-P1.1 to AC-P1.4)."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Callable
from decimal import Decimal
from typing import Any

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from forge.core.config import Settings
from forge.main import create_app
from forge.models import ProviderCredential, Run, RunEvent, SearchCall
from forge.retrieval.service import query_hash
from tests.integration.conftest import csrf_headers, login

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]
F = async_sessionmaker[AsyncSession]
# Fake test-only keys, built at runtime so secret scanners do not mistake them for real ones.
TAVILY_KEY = "-".join(("tvly", "dev", "0" * 12 + "cdef"))
BRAVE_KEY = "-".join(("BSA", "1" * 12 + "cdef"))
JINA_KEY = "_".join(("jina", "2" * 12 + "cdef"))


class FakeProviders(httpx.AsyncBaseTransport):
    """Tavily and Brave as the tests want them to behave; records every request."""

    def __init__(self) -> None:
        self.tavily = "ok"  # ok | down | empty | revoked
        self.seen: list[httpx.Request] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        if request.url.host == "api.tavily.com":
            revoked = self.tavily == "revoked"
            if revoked or request.headers.get("Authorization") != f"Bearer {TAVILY_KEY}":
                return httpx.Response(401, json={"detail": "invalid key"})
            if self.tavily == "down":
                return httpx.Response(503)
            items = [] if self.tavily == "empty" else [
                {"url": f"https://inv{i}.example/", "title": f"Invoice {i}", "content": "free"}
                for i in range(7)
            ]  # fmt: skip
            return httpx.Response(200, json={"results": items})
        if request.url.host == "api.search.brave.com":
            if request.headers.get("X-Subscription-Token") != BRAVE_KEY:
                return httpx.Response(401)
            items = [{"url": f"https://b{i}.example/", "title": f"B {i}", "description": "d"}
                     for i in range(5)]  # fmt: skip
            return httpx.Response(200, json={"web": {"results": items}})
        if request.url.host == "r.jina.ai":
            if request.headers.get("Authorization") != f"Bearer {JINA_KEY}":
                return httpx.Response(401)
            return httpx.Response(200, text="# Example Domain\n\nThis domain is for examples.")
        return httpx.Response(404)


@pytest_asyncio.fixture
async def fake() -> FakeProviders:
    return FakeProviders()


@pytest_asyncio.fixture
async def search_api(
    db_settings: Settings, make_client: Callable[..., Any], clean_db: None, fake: FakeProviders
) -> AsyncIterator[httpx.AsyncClient]:
    app: FastAPI = create_app(db_settings)
    app.state.search_transport = fake
    async for c in make_client(app):
        yield c


async def _post(api: httpx.AsyncClient, url: str, body: Any) -> httpx.Response:
    return await api.post(url, json=body, headers=csrf_headers(api))


async def _add(api: httpx.AsyncClient, provider: str, key: str, label: str) -> httpx.Response:
    return await _post(
        api, "/api/v1/search/credentials", {"provider": provider, "label": label, "api_key": key}
    )


async def _signed_in(api: httpx.AsyncClient, make_user: Any, email: str = "a@example.com") -> None:
    await make_user(email)
    assert (await login(api, email)).status_code == 200


async def test_keys_validated_encrypted_and_ordered(
    search_api: httpx.AsyncClient, make_user: Any, session_factory: F, fake: FakeProviders
) -> None:  # AC-P1.4
    api = search_api
    await _signed_in(api, make_user)
    providers = (await api.get("/api/v1/search/providers")).json()
    # mock hidden: no mock URL set; Jina is the optional page renderer (kind extract, M3 P2)
    assert {p["id"]: p["kind"] for p in providers} == {
        "tavily": "search",
        "brave": "search",
        "jina": "extract",
    }
    bad = await _add(api, "tavily", "tvly-wrong", "T")
    assert bad.status_code == 422 and "rejected" in bad.json()["detail"]
    assert (await _add(api, "nope", "x", "N")).status_code == 422
    assert (await _add(api, "jina", "jina_wrong", "J")).status_code == 422  # checked by a render
    assert (await _add(api, "brave", "", "B")).status_code == 422  # key needed
    t = await _add(api, "tavily", TAVILY_KEY, "Tavily")
    b = await _add(api, "brave", BRAVE_KEY, "Brave")
    assert t.status_code == b.status_code == 201
    assert (await _add(api, "brave", BRAVE_KEY, "Brave")).status_code == 409
    j = await _add(api, "jina", JINA_KEY, "Jina")
    assert j.status_code == 201, j.text
    assert j.json()["kind"] == "extract" and j.json()["position"] is None
    assert JINA_KEY not in j.text
    assert (await api.delete(f"/api/v1/search/credentials/{j.json()['id']}",
                             headers=csrf_headers(api))).status_code == 204  # fmt: skip
    listed = (await api.get("/api/v1/search/credentials")).json()
    assert [(c["provider"], c["position"], c["key_hint"]) for c in listed] == [
        ("tavily", 1, "cdef"),
        ("brave", 2, "cdef"),
    ]
    assert TAVILY_KEY not in t.text and BRAVE_KEY not in str(listed)
    # The model-key API never shows or accepts search keys.
    assert (await api.get("/api/v1/credentials")).json() == []
    sid = t.json()["id"]
    assert (
        await api.delete(f"/api/v1/credentials/{sid}", headers=csrf_headers(api))
    ).status_code == 404
    async with session_factory() as s:
        rows = list(await s.scalars(select(ProviderCredential)))
    assert {r.kind for r in rows} == {"search"}
    assert all(r.key_ciphertext and TAVILY_KEY.encode() not in r.key_ciphertext for r in rows)
    validation = [r for r in fake.seen if r.url.host == "api.tavily.com"]
    assert (
        b'"max_results": 1' in validation[-1].content
        or b'"max_results":1' in validation[-1].content
    )


async def test_console_search_primary_then_fallback(
    search_api: httpx.AsyncClient, make_user: Any, session_factory: F, fake: FakeProviders
) -> None:  # AC-P1.1, AC-P1.2, TC-M3.1, TC-M3.2
    api = search_api
    await _signed_in(api, make_user)
    await _add(api, "tavily", TAVILY_KEY, "Tavily")
    await _add(api, "brave", BRAVE_KEY, "Brave")
    query = {"query": "open source invoice software for small businesses"}
    r = await _post(api, "/api/v1/search", query)
    assert r.status_code == 200
    data = r.json()
    assert data["provider"] == "tavily" and len(data["results"]) >= 5
    assert data["results"][0] | {} == data["results"][0]
    assert {k for k in data["results"][0]} >= {"provider", "rank", "snippet", "url", "title"}
    assert data["warnings"] == []

    fake.tavily = "down"
    r = await _post(api, "/api/v1/search", query)
    data = r.json()
    assert data["provider"] == "brave" and len(data["results"]) == 5
    assert data["warnings"] == ["tavily: server_error"]
    assert data["attempts"][0]["fallback_reason"] == "server_error"

    async with session_factory() as s:
        calls = list(await s.scalars(select(SearchCall).order_by(SearchCall.created_at)))
    assert [(c.provider, c.ok, c.fallback_reason) for c in calls] == [
        ("tavily", True, None),
        ("tavily", False, "server_error"),
        ("brave", True, None),
    ]
    assert all(c.query_sha256 == query_hash(query["query"]) for c in calls)
    assert all(c.run_id is None for c in calls)


async def test_invalid_primary_key_falls_back(
    search_api: httpx.AsyncClient, make_user: Any, session_factory: F, fake: FakeProviders
) -> None:  # TC-M3.2: the primary's key stops working after it was saved
    api = search_api
    await _signed_in(api, make_user)
    await _add(api, "tavily", TAVILY_KEY, "Tavily")
    await _add(api, "brave", BRAVE_KEY, "Brave")
    fake.tavily = "revoked"
    r = await _post(api, "/api/v1/search", {"query": "invoices"})
    data = r.json()
    assert data["provider"] == "brave" and data["warnings"] == ["tavily: auth_rejected"]
    async with session_factory() as s:
        reasons = list(await s.scalars(select(SearchCall.fallback_reason)))
    assert "auth_rejected" in reasons


async def test_unreadable_stored_key_is_skipped(
    search_api: httpx.AsyncClient, make_user: Any, session_factory: F
) -> None:
    """A ciphertext copied from another provider's key does not decrypt (bound context)."""
    api = search_api
    await _signed_in(api, make_user)
    await _add(api, "tavily", TAVILY_KEY, "Tavily")
    await _add(api, "brave", BRAVE_KEY, "Brave")
    async with session_factory() as s, s.begin():
        brave_blob = await s.scalar(
            select(ProviderCredential.key_ciphertext).where(ProviderCredential.provider == "brave")
        )
        await s.execute(
            update(ProviderCredential)
            .where(ProviderCredential.provider == "tavily")
            .values(key_ciphertext=brave_blob)
        )
    r = await _post(api, "/api/v1/search", {"query": "invoices"})
    assert r.json()["provider"] == "brave" and r.json()["attempts"][0]["provider"] == "brave"


async def test_no_provider_and_all_down(
    search_api: httpx.AsyncClient, make_user: Any, fake: FakeProviders
) -> None:
    api = search_api
    await _signed_in(api, make_user)
    r = await _post(api, "/api/v1/search", {"query": "x y"})
    assert r.status_code == 409 and "search provider" in r.json()["detail"]
    await _add(api, "tavily", TAVILY_KEY, "Tavily")
    fake.tavily = "down"
    r = await _post(api, "/api/v1/search", {"query": "x y"})
    assert r.status_code == 502 and "tavily: server_error" in r.json()["detail"]


async def test_run_search_counts_against_the_cost_cap(
    search_api: httpx.AsyncClient, make_user: Any, session_factory: F, fake: FakeProviders
) -> None:  # AC-P1.3
    api = search_api
    await _signed_in(api, make_user)
    await _add(api, "tavily", TAVILY_KEY, "Tavily")
    p = await _post(
        api, "/api/v1/projects", {"title": "Inv", "idea_text": "Invoices for small corner shops."}
    )
    run_id = (await _post(api, f"/api/v1/projects/{p.json()['id']}/runs", {"start": False})).json()[
        "id"
    ]
    r = await _post(api, "/api/v1/search", {"query": "invoices", "run_id": run_id})
    assert r.status_code == 200
    async with session_factory() as s:
        run = await s.get(Run, uuid.UUID(run_id))
        assert run is not None and run.cost_usd == Decimal("0.008")
        event = await s.scalar(select(RunEvent).where(RunEvent.type == "cost_update"))
        assert event is not None and event.data["agent"] == "search"
    async with session_factory() as s, s.begin():
        await s.execute(update(Run).values(cost_cap_usd=Decimal("0.010")))
    before = len(fake.seen)
    r = await _post(api, "/api/v1/search", {"query": "invoices", "run_id": run_id})
    assert r.status_code == 402 and "exceed" in r.json()["detail"]
    async with session_factory() as s:
        refused = await s.scalar(select(SearchCall).where(SearchCall.fallback_reason == "budget"))
        run = await s.get(Run, uuid.UUID(run_id))
    assert refused is not None and run is not None and run.cost_usd == Decimal("0.008")
    assert len(fake.seen) == before  # refused before any request was sent


async def test_owner_only_csrf_and_rate_limit(
    search_api: httpx.AsyncClient, make_user: Any, session_factory: F
) -> None:  # AC-P1.4 / AC-P5.3
    api = search_api
    await _signed_in(api, make_user)
    t = await _add(api, "tavily", TAVILY_KEY, "Tavily")
    p = await _post(
        api, "/api/v1/projects", {"title": "Inv", "idea_text": "Invoices for small corner shops."}
    )
    run_id = (await _post(api, f"/api/v1/projects/{p.json()['id']}/runs", {"start": False})).json()[
        "id"
    ]
    assert (await api.post("/api/v1/search", json={"query": "abc"})).status_code == 403  # CSRF
    await api.post("/api/v1/auth/logout", headers=csrf_headers(api))
    await _signed_in(api, make_user, "b@example.com")
    assert (
        await _post(api, "/api/v1/search", {"query": "ab", "run_id": run_id})
    ).status_code == 404
    gone = await api.delete(
        f"/api/v1/search/credentials/{t.json()['id']}", headers=csrf_headers(api)
    )
    assert gone.status_code == 404
    assert (await api.get("/api/v1/search/credentials")).json() == []
    await _add(api, "tavily", TAVILY_KEY, "Mine")
    codes = [
        (await _post(api, "/api/v1/search", {"query": f"q {i}"})).status_code for i in range(11)
    ]
    assert codes[:10] == [200] * 10 and codes[10] == 429
    assert (await _post(api, "/api/v1/search", {"query": "x"})).status_code == 422  # too short

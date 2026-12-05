"""M3 P5 API: fetch pages into a run, retrieval settings, owner-only and CSRF (AC-P5.3)."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Callable
from decimal import Decimal
from typing import Any

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from forge.core.config import Settings
from forge.main import create_app
from forge.models import Project
from forge.pipeline import service as pipeline
from tests.integration.conftest import csrf_headers, login
from tests.integration.test_store import Site
from tests.unit.test_pages import resolve

F = async_sessionmaker[AsyncSession]
pytestmark = pytest.mark.asyncio

XSS_PAGE = (
    "<html><head><title>Tricky &lt;b&gt;title</title></head><body><article>"
    "<h1>Tricky &lt;b&gt;title</h1>"
    + "".join(
        f"<p>Paragraph {i}: plain words about invoices &lt;img src=x onerror=alert(1)&gt; shown "
        f"as text only, and more words number {i} to pass the minimum length of an article.</p>"
        for i in range(4)
    )
    + "<script>alert('x')</script></article></body></html>"
)


class SiteWithXss(Site):
    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/xss":
            return httpx.Response(200, headers={"content-type": "text/html"},
                                  content=XSS_PAGE.encode())  # fmt: skip
        return await super().handle_async_request(request)


@pytest_asyncio.fixture
async def site() -> Site:
    return SiteWithXss()


@pytest_asyncio.fixture
async def sources_api(
    db_settings: Settings, make_client: Callable[..., Any], clean_db: None, site: Site
) -> AsyncIterator[httpx.AsyncClient]:
    app: FastAPI = create_app(db_settings)
    app.state.page_transport = site
    app.state.page_resolver = resolve
    async for c in make_client(app):
        yield c


async def _run_for(factory: F, make_user: Any, email: str) -> uuid.UUID:
    user = await make_user(email)
    async with factory() as s, s.begin():
        project = Project(owner_id=user.id, title="T", idea_text="idea")
        s.add(project)
        await s.flush()
        run = await pipeline.create_run(s, project, Decimal("5"))
        return run.id


async def test_fetch_into_run_then_read_back(
    sources_api: httpx.AsyncClient, session_factory: F, make_user: Any, site: Site
) -> None:
    api = sources_api
    run_id = await _run_for(session_factory, make_user, "own5@example.com")
    assert (await login(api, "own5@example.com")).status_code == 200
    r = await api.post(
        f"/api/v1/runs/{run_id}/sources",
        json={"urls": ["https://docs.python.org/3/", "https://docs.python.org/3/?utm_x=1",
                       "https://ok.example/private/a", "https://app.example/spa"]},
        headers=csrf_headers(api),
    )  # fmt: skip
    assert r.status_code == 200, r.text
    out = {o["url"]: o for o in r.json()}
    assert out["https://docs.python.org/3/"]["status"] == "ok"
    assert out["https://docs.python.org/3/?utm_x=1"]["cached"] is True
    assert out["https://ok.example/private/a"]["reason"] == "robots"
    assert out["https://app.example/spa"]["reason"] == "js_required"
    assert len(site.requests) == 2
    sources = (await api.get(f"/api/v1/runs/{run_id}/sources")).json()
    by_url = {s["url"]: s for s in sources}
    assert by_url["https://docs.python.org/3/"]["tier"] == "T1"
    assert by_url["https://docs.python.org/3/"]["evidence"] is True
    assert by_url["https://app.example/spa"]["evidence"] is False
    settings = (await api.get(f"/api/v1/runs/{run_id}/retrieval")).json()
    assert settings == {"fetch_budget": 150, "fetches_used": 2, "js_renderer_opt_in": False,
                        "renderer_key_saved": False}  # fmt: skip


async def test_budget_setting_limits_fetches(
    sources_api: httpx.AsyncClient, session_factory: F, make_user: Any
) -> None:
    api = sources_api
    run_id = await _run_for(session_factory, make_user, "bud5@example.com")
    await login(api, "bud5@example.com")
    r = await api.patch(f"/api/v1/runs/{run_id}/retrieval", json={"fetch_budget": 2},
                        headers=csrf_headers(api))  # fmt: skip
    assert r.status_code == 200 and r.json()["fetch_budget"] == 2
    urls = [f"https://p{i}.example/x" for i in range(4)]
    res = (await api.post(f"/api/v1/runs/{run_id}/sources", json={"urls": urls},
                          headers=csrf_headers(api))).json()  # fmt: skip
    assert sorted(o["status"] for o in res) == ["ok", "ok", "refused", "refused"]
    assert {o["reason"] for o in res if o["status"] == "refused"} == {"budget"}
    events = (await api.get(f"/api/v1/runs/{run_id}/events")).json()
    assert [e["type"] for e in events].count("budget_exhausted") == 1
    for bad in ({"fetch_budget": -1}, {"fetch_budget": 1001}, {"tier": "T1"},
                {"fetches_used": 0}):  # fmt: skip
        r = await api.patch(f"/api/v1/runs/{run_id}/retrieval", json=bad,
                            headers=csrf_headers(api))  # fmt: skip
        assert r.status_code == 422, bad
    r = await api.patch(f"/api/v1/runs/{run_id}/retrieval", json={"js_renderer_opt_in": True},
                        headers=csrf_headers(api))  # fmt: skip
    assert r.json()["js_renderer_opt_in"] is True and r.json()["renderer_key_saved"] is False


async def test_page_text_is_plain_text(
    sources_api: httpx.AsyncClient, session_factory: F, make_user: Any
) -> None:  # AC-P5.3 (server half: the UI renders it as text)
    api = sources_api
    run_id = await _run_for(session_factory, make_user, "xss5@example.com")
    await login(api, "xss5@example.com")
    res = (await api.post(f"/api/v1/runs/{run_id}/sources",
                          json={"urls": ["https://t.example/xss"]},
                          headers=csrf_headers(api))).json()  # fmt: skip
    sid = res[0]["snapshot_id"]
    assert sid, res
    snap = (await api.get(f"/api/v1/runs/{run_id}/snapshots/{sid}")).json()
    assert "<script" not in snap["text"] and "alert('x')" not in snap["text"]
    assert "<img src=x onerror=alert(1)>" in snap["text"]  # kept as literal text, not markup
    assert snap["sources"][0]["title"] == "Tricky <b>title"


async def test_owner_only_and_csrf(
    sources_api: httpx.AsyncClient, session_factory: F, make_user: Any
) -> None:  # AC-P5.3
    api = sources_api
    run_id = await _run_for(session_factory, make_user, "victim5@example.com")
    await make_user("intruder5@example.com")
    await login(api, "intruder5@example.com")
    base = f"/api/v1/runs/{run_id}"
    assert (await api.get(base + "/sources")).status_code == 404
    assert (await api.get(base + "/retrieval")).status_code == 404
    r = await api.post(base + "/sources", json={"urls": ["https://a.example/"]},
                       headers=csrf_headers(api))  # fmt: skip
    assert r.status_code == 404
    r = await api.patch(base + "/retrieval", json={"fetch_budget": 1000},
                        headers=csrf_headers(api))  # fmt: skip
    assert r.status_code == 404
    # Owner without the CSRF header → 403; too many URLs → 422.
    await login(api, "victim5@example.com")
    assert (
        await api.post(base + "/sources", json={"urls": ["https://a.example/"]})
    ).status_code == 403
    assert (await api.patch(base + "/retrieval", json={"fetch_budget": 3})).status_code == 403
    six = {"urls": [f"https://a{i}.example/" for i in range(6)]}
    assert (
        await api.post(base + "/sources", json=six, headers=csrf_headers(api))
    ).status_code == 422
    assert (await api.post(base + "/sources", json={"urls": []},
                           headers=csrf_headers(api))).status_code == 422  # fmt: skip
    # Signed out → 401.
    await api.post("/api/v1/auth/logout", headers=csrf_headers(api))
    assert (await api.get(base + "/sources")).status_code == 401

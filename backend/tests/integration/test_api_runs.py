"""M1 P6: projects/runs API, ownership, SSE."""

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from forge.core.config import Settings
from forge.worker.loop import Worker
from tests.integration.conftest import csrf_headers, login

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]
F = async_sessionmaker[AsyncSession]
IDEA = {"title": "Hostel bill split", "idea_text": "Split mess bills between hostel roommates."}


async def _signed_in(api: httpx.AsyncClient, make_user: Callable[..., Any], email: str) -> None:
    await make_user(email)
    assert (await login(api, email)).status_code == 200


async def _project_and_run(api: httpx.AsyncClient) -> tuple[str, str]:
    p = await api.post("/api/v1/projects", json=IDEA, headers=csrf_headers(api))
    assert p.status_code == 201, p.text
    r = await api.post(f"/api/v1/projects/{p.json()['id']}/runs", headers=csrf_headers(api))
    assert r.status_code == 201, r.text
    assert r.json()["state"] == "Clarifying"
    return p.json()["id"], r.json()["id"]


async def _drain(f: F, settings: Settings) -> None:
    worker = Worker(f, settings)
    while await worker.run_once():
        pass


async def test_full_run_through_the_api(
    api: httpx.AsyncClient, make_user: Callable[..., Any], session_factory: F, db_settings: Settings
) -> None:
    await _signed_in(api, make_user, "a@example.com")
    project_id, run_id = await _project_and_run(api)
    await _drain(session_factory, db_settings)  # Clarifying → AwaitingAnswers
    r = await api.post(
        f"/api/v1/runs/{run_id}/answers/submit",
        json={"skip_rest": True},
        headers=csrf_headers(api),
    )
    assert r.status_code == 200, r.text
    await _drain(session_factory, db_settings)  # Briefing → AwaitingBrief
    r = await api.post(f"/api/v1/runs/{run_id}/brief/confirm", headers=csrf_headers(api))
    assert r.status_code == 200 and r.json()["state"] == "Researching", r.text
    for gate in ("A", "B", "C"):
        await _drain(session_factory, db_settings)
        state = (await api.get(f"/api/v1/runs/{run_id}")).json()["state"]
        assert state == f"AwaitingGate{gate}"
        r = await api.post(
            f"/api/v1/runs/{run_id}/gates/{gate}",
            json={"decision": "approve", "comment": "looks fine"},
            headers=csrf_headers(api),
        )
        assert r.status_code == 200, r.text
    await _drain(session_factory, db_settings)
    run = (await api.get(f"/api/v1/runs/{run_id}")).json()
    assert run["state"] == "Delivered"
    assert len(run["artifacts"]) == 9
    plan = (await api.get(f"/api/v1/runs/{run_id}/artifacts/implementation_plan")).json()
    assert plan["schema_version"] == "0.1"
    assert plan["content"]["title"] == "Plan for Hostel bill split"
    projects = (await api.get("/api/v1/projects")).json()
    assert projects[0]["latest_run"] == {"id": run_id, "state": "Delivered"}
    assert len((await api.get(f"/api/v1/projects/{project_id}/runs")).json()) == 1


async def test_other_user_gets_404_everywhere(
    api: httpx.AsyncClient, make_user: Callable[..., Any]
) -> None:  # AC-P6.1 / AC-M1.8 / TC-M1.6
    await _signed_in(api, make_user, "a@example.com")
    project_id, run_id = await _project_and_run(api)
    await _signed_in(api, make_user, "b@example.com")
    h = csrf_headers(api)
    attempts = [
        ("GET", f"/api/v1/projects/{project_id}", None),
        ("GET", f"/api/v1/projects/{project_id}/runs", None),
        ("POST", f"/api/v1/projects/{project_id}/runs", None),
        ("GET", f"/api/v1/runs/{run_id}", None),
        ("GET", f"/api/v1/runs/{run_id}/events", None),
        ("GET", f"/api/v1/runs/{run_id}/events/stream", None),
        ("GET", f"/api/v1/runs/{run_id}/artifacts", None),
        ("GET", f"/api/v1/runs/{run_id}/artifacts/intake_brief", None),
        ("POST", f"/api/v1/runs/{run_id}/gates/A", {"decision": "approve"}),
        ("POST", f"/api/v1/runs/{run_id}/cancel", None),
        ("POST", f"/api/v1/runs/{run_id}/pause", None),
        ("POST", f"/api/v1/runs/{run_id}/resume", None),
        ("POST", f"/api/v1/runs/{run_id}/retry", None),
    ]
    for method, url, body in attempts:
        r = await api.request(method, url, json=body, headers=h)
        assert r.status_code == 404, f"{method} {url} -> {r.status_code}"
        assert "a@example.com" not in r.text
    assert (await api.get("/api/v1/projects")).json() == []


async def test_requires_sign_in(api: httpx.AsyncClient) -> None:
    assert (await api.get("/api/v1/projects")).status_code == 401
    assert (await api.get("/api/v1/runs/00000000-0000-0000-0000-000000000000")).status_code == 401


async def test_invalid_actions_conflict_and_validation(
    api: httpx.AsyncClient, make_user: Callable[..., Any]
) -> None:
    await _signed_in(api, make_user, "a@example.com")
    _, run_id = await _project_and_run(api)
    h = csrf_headers(api)
    wrong_gate = await api.post(
        f"/api/v1/runs/{run_id}/gates/B", json={"decision": "approve"}, headers=h
    )
    assert wrong_gate.status_code == 409
    assert (await api.post(f"/api/v1/runs/{run_id}/retry", headers=h)).status_code == 409
    assert (await api.post(f"/api/v1/runs/{run_id}/cancel", headers=h)).status_code == 200
    assert (await api.post(f"/api/v1/runs/{run_id}/cancel", headers=h)).status_code == 409
    short = await api.post(
        "/api/v1/projects", json={"title": "x", "idea_text": "too short"}, headers=h
    )
    assert short.status_code == 422
    extra = await api.post("/api/v1/projects", json={**IDEA, "owner_id": "x"}, headers=h)
    assert extra.status_code == 422
    traversal = await api.get(f"/api/v1/runs/{run_id}/artifacts/..%2F..%2Fetc")
    assert traversal.status_code == 404
    assert (await api.get(f"/api/v1/runs/{run_id}/artifacts/unknown_kind")).status_code == 404


async def test_run_creation_rate_limit(
    api: httpx.AsyncClient, make_user: Callable[..., Any]
) -> None:
    await _signed_in(api, make_user, "a@example.com")
    p = (await api.post("/api/v1/projects", json=IDEA, headers=csrf_headers(api))).json()
    codes = [
        (await api.post(f"/api/v1/projects/{p['id']}/runs", headers=csrf_headers(api))).status_code
        for _ in range(11)
    ]
    assert codes[:10] == [201] * 10
    assert codes[10] == 429


def _parse_sse(text: str) -> list[dict[str, Any]]:
    events = []
    for block in text.split("\n\n"):
        fields = dict(
            line.split(": ", 1)
            for line in block.splitlines()
            if ": " in line and not line.startswith(":")
        )
        if fields.get("event") == "run_event":
            events.append({"id": int(fields["id"]), **json.loads(fields["data"])})
    return events


async def test_sse_stream_and_resume_without_duplicates(
    api: httpx.AsyncClient, make_user: Callable[..., Any]
) -> None:  # AC-P6.2 (ordering / resume)
    await _signed_in(api, make_user, "a@example.com")
    _, run_id = await _project_and_run(api)
    await api.post(
        f"/api/v1/runs/{run_id}/cancel", headers=csrf_headers(api)
    )  # terminal: stream ends
    r = await api.get(f"/api/v1/runs/{run_id}/events/stream")
    assert r.headers["content-type"].startswith("text/event-stream")
    assert r.headers["cache-control"] == "no-cache, no-transform"
    events = _parse_sse(r.text)
    assert [e["type"] for e in events] == ["run_created", "input_added", "cancelled"]
    assert "event: end" in r.text
    resumed = await api.get(
        f"/api/v1/runs/{run_id}/events/stream", headers={"Last-Event-ID": str(events[1]["id"])}
    )
    assert [e["type"] for e in _parse_sse(resumed.text)] == ["cancelled"]
    polled = (
        await api.get(f"/api/v1/runs/{run_id}/events", params={"after": events[1]["id"]})
    ).json()
    assert [e["type"] for e in polled] == ["cancelled"]

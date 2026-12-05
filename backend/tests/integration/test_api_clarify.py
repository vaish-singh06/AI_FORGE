"""M2 P3: questions, answers, size override, brief edits, idle pause (AC-P3.1 to AC-P3.5)."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from forge.core.config import Settings
from forge.models import Run, RunEvent
from forge.pipeline.service import utcnow
from forge.worker.loop import Worker
from tests.integration.conftest import csrf_headers, login

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]
F = async_sessionmaker[AsyncSession]
IDEA = {"title": "Hostel bill split", "idea_text": "Split mess bills between hostel roommates."}


async def _signed_in(api: httpx.AsyncClient, make_user: Callable[..., Any], email: str) -> None:
    await make_user(email)
    assert (await login(api, email)).status_code == 200


async def _drain(f: F, settings: Settings) -> None:
    worker = Worker(f, settings)
    while await worker.run_once():
        pass


async def _run_waiting(api: httpx.AsyncClient, f: F, settings: Settings) -> str:
    p = await api.post("/api/v1/projects", json=IDEA, headers=csrf_headers(api))
    r = await api.post(f"/api/v1/projects/{p.json()['id']}/runs", headers=csrf_headers(api))
    run_id = str(r.json()["id"])
    await _drain(f, settings)
    assert await _state(api, run_id) == "AwaitingAnswers"
    return run_id


async def _state(api: httpx.AsyncClient, run_id: str) -> str:
    return str((await api.get(f"/api/v1/runs/{run_id}")).json()["state"])


def _put(api: httpx.AsyncClient, url: str, body: Any) -> Any:
    return api.put(url, json=body, headers=csrf_headers(api))


def _post(api: httpx.AsyncClient, url: str, body: Any = None) -> Any:
    return api.post(url, json=body, headers=csrf_headers(api))


# ---- AC-M2.8 -------------------------------------------------------------------------------
async def test_skip_all_one_click_gives_a_confirmed_brief(
    api: httpx.AsyncClient, make_user: Any, session_factory: F, db_settings: Settings
) -> None:  # AC-M2.8: "Skip all, use defaults" → confirmed brief in one click
    await _signed_in(api, make_user, "a@example.com")
    run_id = await _run_waiting(api, session_factory, db_settings)
    base = f"/api/v1/runs/{run_id}"
    r = await _post(api, f"{base}/answers/submit", {"skip_rest": True, "confirm": True})
    assert r.status_code == 200 and r.json()["state"] == "Briefing"
    await _drain(session_factory, db_settings)
    # Briefing → AwaitingBrief → Researching happened in the worker; the stub pipeline then
    # carries on to Gate A. No second click was needed.
    assert await _state(api, run_id) not in ("AwaitingAnswers", "Briefing", "AwaitingBrief")
    brief = (await api.get(f"{base}/brief")).json()
    assert brief["version"] == 1
    assert all(p["kind"] != "answered" for p in brief["brief"]["provenance"])
    async with session_factory() as s:
        events = (
            (
                await s.execute(
                    select(RunEvent.data).where(
                        RunEvent.run_id == uuid.UUID(run_id), RunEvent.type == "brief_confirmed"
                    )
                )
            )
            .scalars()
            .all()
        )
        run = await s.get(Run, uuid.UUID(run_id))
    assert events == [{"version": 1, "auto": True}]
    assert run is not None and run.auto_confirm_brief is False  # used once, then cleared


async def test_confirm_flag_needs_every_question_handled(
    api: httpx.AsyncClient, make_user: Any, session_factory: F, db_settings: Settings
) -> None:
    await _signed_in(api, make_user, "a@example.com")
    run_id = await _run_waiting(api, session_factory, db_settings)
    r = await _post(api, f"/api/v1/runs/{run_id}/answers/submit", {"confirm": True})
    assert r.status_code == 409  # without skip_rest the unanswered questions still block
    assert await _state(api, run_id) == "AwaitingAnswers"


# ---- AC-P3.1 + AC-P3.3 --------------------------------------------------------------------
async def test_answer_three_skip_rest_brief_uses_them_then_confirm(
    api: httpx.AsyncClient, make_user: Any, session_factory: F, db_settings: Settings
) -> None:  # TC-M2.4, AC-M2.8
    await _signed_in(api, make_user, "a@example.com")
    run_id = await _run_waiting(api, session_factory, db_settings)
    base = f"/api/v1/runs/{run_id}"
    first = (await api.get(f"{base}/clarification")).json()
    assert (first["size"], first["total"], first["answered"]) == ("S", 3, 0)

    # Size override to M: only the questions are asked again; the draft is kept (TC-M2.6).
    assert (await _post(api, f"{base}/size", {"size": "S"})).status_code == 409  # same size
    r = await _post(api, f"{base}/size", {"size": "M"})
    assert r.status_code == 200 and r.json()["state"] == "Clarifying"
    await _drain(session_factory, db_settings)
    cs = (await api.get(f"{base}/clarification")).json()
    assert (cs["size"], cs["size_reason"], cs["total"], cs["size_overridden"]) == (
        "M", "Set by you", 8, True,
    )  # fmt: skip
    assert cs["draft"]["problem"] == first["draft"]["problem"]

    q = cs["questions"]
    answers = [
        {"question_id": q[0]["id"], "source": "choice", "value": q[0]["suggestions"][1]},
        {"question_id": q[1]["id"], "source": "text", "value": "Only on weekends"},
    ]
    saved = await _put(api, f"{base}/answers", {"answers": answers})
    assert saved.status_code == 200 and saved.json()["answered"] == 2
    again = await _put(api, f"{base}/answers", {"answers": answers})  # autosave, unchanged
    assert again.json()["version"] == saved.json()["version"]
    third = [{"question_id": q[2]["id"], "source": "default"}]
    assert (await _put(api, f"{base}/answers", {"answers": third})).json()["answered"] == 3

    refused = await _post(api, f"{base}/answers/submit", {"skip_rest": False})
    assert refused.status_code == 409 and "Q-4" in refused.json()["detail"]
    done = await _post(api, f"{base}/answers/submit", {"skip_rest": True})
    assert done.status_code == 200 and done.json()["state"] == "Briefing"
    await _drain(session_factory, db_settings)
    assert await _state(api, run_id) == "AwaitingBrief"

    brief = (await api.get(f"{base}/brief")).json()
    kinds = {p["question_id"]: p["kind"] for p in brief["brief"]["provenance"] if p["question_id"]}
    assert kinds == {"Q-1": "answered", "Q-2": "answered", "Q-3": "default"} | {
        f"Q-{i}": "default" for i in range(4, 9)
    }
    other = brief["brief"]["constraints"]["other"]
    assert any(q[0]["suggestions"][1] in o for o in other)
    assert any("Only on weekends" in o for o in other)

    confirmed = await _post(api, f"{base}/brief/confirm")
    assert confirmed.status_code == 200 and confirmed.json()["state"] == "Researching"


# ---- AC-P3.2 ------------------------------------------------------------------------------
async def test_edit_after_confirm_makes_v2_and_invalid_edits_change_nothing(
    api: httpx.AsyncClient, make_user: Any, session_factory: F, db_settings: Settings
) -> None:  # AC-M2.7
    await _signed_in(api, make_user, "a@example.com")
    run_id = await _run_waiting(api, session_factory, db_settings)
    base = f"/api/v1/runs/{run_id}"
    early = await _put(api, f"{base}/brief", {"brief": {}})
    assert early.status_code == 409  # no brief before the answers
    await _post(api, f"{base}/answers/submit", {"skip_rest": True})
    await _drain(session_factory, db_settings)
    await _post(api, f"{base}/brief/confirm")

    v1 = (await api.get(f"{base}/brief")).json()
    edited = {**v1["brief"], "non_goals": ["No payments"], "source_material": ["forged-id"]}
    r = await _put(api, f"{base}/brief", {"brief": edited})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["version"] == 2 and [v["version"] for v in body["versions"]] == [1, 2]
    assert body["brief"]["non_goals"] == ["No payments"]
    assert body["brief"]["source_material"] == v1["brief"]["source_material"]  # FORGE's field

    bad = await _put(api, f"{base}/brief", {"brief": {**v1["brief"], "target_users": []}})
    assert bad.status_code == 422
    assert bad.json()["errors"][0]["loc"] == ["body", "brief", "target_users"]
    assert "input" not in bad.json()["errors"][0]  # never echo submitted values
    bad2 = await _put(api, f"{base}/brief", {"brief": {**v1["brief"], "size": "XL"}})
    assert bad2.status_code == 422
    after = (await api.get(f"{base}/brief")).json()
    assert after["version"] == 2  # invalid edits created nothing
    old = (await api.get(f"{base}/artifacts/idea_brief?version=1")).json()
    assert old["content"]["non_goals"] == v1["brief"]["non_goals"]


# ---- AC-P3.4 ------------------------------------------------------------------------------
async def test_idle_thirty_minutes_pauses_and_resume_keeps_answers(
    api: httpx.AsyncClient, make_user: Any, session_factory: F, db_settings: Settings
) -> None:
    await _signed_in(api, make_user, "a@example.com")
    run_id = await _run_waiting(api, session_factory, db_settings)
    base = f"/api/v1/runs/{run_id}"
    await _put(api, f"{base}/answers", {"answers": [{"question_id": "Q-1", "source": "default"}]})
    worker = Worker(session_factory, db_settings)
    assert await worker.pause_idle(now=utcnow() + timedelta(minutes=29)) == []
    assert await worker.pause_idle(now=utcnow() + timedelta(minutes=31)) == [uuid.UUID(run_id)]
    run = (await api.get(base)).json()
    assert run["state"] == "Paused"
    async with session_factory() as s:
        row = await s.get(Run, uuid.UUID(run_id))
        assert row is not None and row.paused_reason == "idle"
    resumed = await _post(api, f"{base}/resume", {})
    assert resumed.status_code == 200 and resumed.json()["state"] == "AwaitingAnswers"
    assert (await api.get(f"{base}/clarification")).json()["answered"] == 1


# ---- AC-P3.5 (security) -------------------------------------------------------------------
async def test_owner_only_csrf_state_and_caps(
    api: httpx.AsyncClient, make_user: Any, session_factory: F, db_settings: Settings
) -> None:
    await _signed_in(api, make_user, "a@example.com")
    run_id = await _run_waiting(api, session_factory, db_settings)
    base = f"/api/v1/runs/{run_id}"
    routes = [
        ("GET", f"{base}/clarification", None),
        ("PUT", f"{base}/answers", {"answers": []}),
        ("POST", f"{base}/answers/submit", {"skip_rest": True}),
        ("POST", f"{base}/size", {"size": "M"}),
        ("GET", f"{base}/brief", None),
        ("PUT", f"{base}/brief", {"brief": {}}),
        ("POST", f"{base}/brief/confirm", None),
    ]
    # No CSRF token → 403 on every change.
    for method, url, body in routes:
        if method != "GET":
            assert (await api.request(method, url, json=body)).status_code == 403, url
    # Caps and validation.
    long = [{"question_id": "Q-1", "source": "text", "value": "x" * 2001}]
    assert (await _put(api, f"{base}/answers", {"answers": long})).status_code == 422
    empty = [{"question_id": "Q-1", "source": "text", "value": "  "}]
    assert (await _put(api, f"{base}/answers", {"answers": empty})).status_code == 422
    many = [{"question_id": f"Q-{i}", "source": "default"} for i in range(1, 17)]
    assert (await _put(api, f"{base}/answers", {"answers": many})).status_code == 422
    unknown = [{"question_id": "Q-9", "source": "default"}]
    assert (await _put(api, f"{base}/answers", {"answers": unknown})).status_code == 409
    extra = {"answers": [], "admin": True}
    assert (await _put(api, f"{base}/answers", extra)).status_code == 422
    assert (await _post(api, f"{base}/size", {"size": "XL"})).status_code == 422
    # Wrong state → 409.
    assert (await _post(api, f"{base}/brief/confirm")).status_code == 409
    assert (await api.get(f"{base}/brief")).status_code == 409
    # Another user → 404 everywhere, and nothing changed.
    await api.post("/api/v1/auth/logout", headers=csrf_headers(api))
    await _signed_in(api, make_user, "b@example.com")
    for method, url, body in routes:
        r = await api.request(method, url, json=body, headers=csrf_headers(api))
        assert r.status_code == 404, (url, r.status_code)
    await api.post("/api/v1/auth/logout", headers=csrf_headers(api))
    assert (await login(api, "a@example.com")).status_code == 200
    assert (await api.get(f"{base}/clarification")).json()["answered"] == 0


async def test_logs_carry_no_idea_answer_or_brief_text(
    api: httpx.AsyncClient,
    make_user: Any,
    session_factory: F,
    db_settings: Settings,
    info_logs: pytest.CaptureFixture[str],
) -> None:  # data minimisation (M2 security table)
    await _signed_in(api, make_user, "a@example.com")
    secret_idea = "Zorblax notebook for quantum tutors who barter snacks"
    p = await api.post(
        "/api/v1/projects",
        json={"title": "Private idea", "idea_text": secret_idea},
        headers=csrf_headers(api),
    )
    r = await api.post(f"/api/v1/projects/{p.json()['id']}/runs", headers=csrf_headers(api))
    base = f"/api/v1/runs/{r.json()['id']}"
    await _drain(session_factory, db_settings)
    answer = [{"question_id": "Q-1", "source": "text", "value": "Kumquat-flavoured answer"}]
    await _put(api, f"{base}/answers", {"answers": answer})
    await _post(api, f"{base}/answers/submit", {"skip_rest": True})
    await _drain(session_factory, db_settings)
    brief = (await api.get(f"{base}/brief")).json()["brief"]
    await _put(api, f"{base}/brief", {"brief": {**brief, "non_goals": ["Gribbleflux"]}})
    out = info_logs.readouterr()
    logs = out.out + out.err
    assert "request" in logs  # logging was captured
    for text in ("Zorblax", "Kumquat", "Gribbleflux"):
        assert text not in logs

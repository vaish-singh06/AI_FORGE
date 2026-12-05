"""M4 P6 API: claims, contradictions, missions, research settings; owner-only (AC-P6.1-P6.4)."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from forge.core.config import Settings
from forge.models import Project, Run
from forge.research.stage import ResearchAgent
from tests.integration.conftest import csrf_headers, login
from tests.integration.research_helpers import context

F = async_sessionmaker[AsyncSession]
pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


@pytest.fixture
def stub_settings(make_settings: Callable[..., Settings], app_db_url: str) -> Settings:
    return make_settings(database_url=app_db_url, llm_mode="stub")


async def _researched(f: F, make_user: Any, settings: Settings, email: str) -> uuid.UUID:
    user = await make_user(email)
    async with f() as s, s.begin():
        project = Project(owner_id=user.id, title="Hostel bill split", idea_text="idea")
        s.add(project)
        await s.flush()
        run = Run(project_id=project.id, state="Researching", cost_cap_usd=5)
        s.add(run)
    await ResearchAgent().run(context(settings, f, run, "M"))
    return run.id


async def test_claims_filters_detail_contradictions_missions(
    api: httpx.AsyncClient, session_factory: F, make_user: Any, stub_settings: Settings
) -> None:
    """TC-M4.1/2/3/4 on the API: grouped claims, filters, a claim's quote with offsets, the
    unverified reason, both sides of a contradiction, scout rows."""
    rid = await _researched(session_factory, make_user, stub_settings, "ev1@example.com")
    assert (await login(api, "ev1@example.com")).status_code == 200
    page = (await api.get(f"/api/v1/runs/{rid}/claims")).json()
    assert page["total"] >= 40 and len(page["items"]) == min(100, page["total"])
    missions = [c["mission"] for c in page["items"]]
    assert missions == sorted(missions) and set(missions) == set("ABCDEF")
    bad = (await api.get(f"/api/v1/runs/{rid}/claims", params={"status": "unverified"})).json()
    assert bad["total"] >= 1
    assert all(c["status"] == "unverified" and c["unverified_reason"] for c in bad["items"])
    t1 = (await api.get(f"/api/v1/runs/{rid}/claims", params={"tier": "T1", "kind": "pricing",
                                                              "mission": "D"})).json()  # fmt: skip
    assert t1["total"] >= 1 and all(
        c["best_tier"] == "T1" and c["kind"] == "pricing" and c["mission"] == "D"
        for c in t1["items"]
    )
    first = page["items"][0]
    one = (await api.get(f"/api/v1/runs/{rid}/claims/{first['id']}")).json()
    src = one["sources"][0]
    snap = (await api.get(f"/api/v1/runs/{rid}/snapshots/{src['snapshot_id']}")).json()
    assert src["verified"] and snap["text"][src["start_char"] : src["end_char"]]  # highlightable
    contra = (await api.get(f"/api/v1/runs/{rid}/contradictions")).json()
    assert contra and contra[0]["a"]["sources"] and contra[0]["b"]["sources"]
    assert {contra[0]["a"]["contradicted"], contra[0]["b"]["contradicted"]} == {True}
    scouts = (await api.get(f"/api/v1/runs/{rid}/missions")).json()
    assert [m["scout"] for m in scouts] == ["A", "B", "C", "D", "EF"]
    assert sum(m["claims"] for m in scouts) == page["total"]


async def test_filters_are_allow_listed_and_paged(
    api: httpx.AsyncClient, session_factory: F, make_user: Any, stub_settings: Settings
) -> None:
    rid = await _researched(session_factory, make_user, stub_settings, "ev2@example.com")
    await login(api, "ev2@example.com")
    for q in ({"status": "maybe"}, {"tier": "T9"}, {"kind": "x"}, {"mission": "Z"},
              {"limit": 101}, {"offset": -1}):  # fmt: skip
        assert (await api.get(f"/api/v1/runs/{rid}/claims", params=q)).status_code == 422, q
    p2 = (await api.get(f"/api/v1/runs/{rid}/claims", params={"limit": 5, "offset": 5})).json()
    p1 = (await api.get(f"/api/v1/runs/{rid}/claims", params={"limit": 5})).json()
    assert len(p2["items"]) == 5 and not {c["id"] for c in p1["items"]} & {
        c["id"] for c in p2["items"]
    }


async def test_other_user_and_signed_out(
    api: httpx.AsyncClient, session_factory: F, make_user: Any, stub_settings: Settings
) -> None:
    """AC-P6.4: every evidence route is 404 for another user, 401 signed out."""
    rid = await _researched(session_factory, make_user, stub_settings, "owner@example.com")
    await make_user("intruder@example.com")
    async with session_factory() as s:
        from forge.models import Claim

        claim_id = (await s.scalars(select(Claim.id).where(Claim.run_id == rid))).first()
    paths = ["claims", f"claims/{claim_id}", "contradictions", "missions", "research"]
    for p in paths:
        assert (await api.get(f"/api/v1/runs/{rid}/{p}")).status_code == 401, p
    assert (await login(api, "intruder@example.com")).status_code == 200
    for p in paths:
        assert (await api.get(f"/api/v1/runs/{rid}/{p}")).status_code == 404, p
    r = await api.patch(f"/api/v1/runs/{rid}/research", json={"budget_shares": {"D": 0.0}},
                        headers=csrf_headers(api))  # fmt: skip
    assert r.status_code == 404
    # a claim of a run the caller owns is not reachable through another run's URL
    own = await make_user("second@example.com")
    async with session_factory() as s, s.begin():
        project = Project(owner_id=own.id, title="Mine", idea_text="x")
        s.add(project)
        await s.flush()
        mine = Run(project_id=project.id, state="Researching", cost_cap_usd=1)
        s.add(mine)
    await login(api, "second@example.com")
    assert (await api.get(f"/api/v1/runs/{mine.id}/claims/{claim_id}")).status_code == 404


async def test_research_settings_before_and_after_start(
    api: httpx.AsyncClient, session_factory: F, make_user: Any, stub_settings: Settings
) -> None:
    """D15 / TC-M4.6: budget shares are editable until research starts, then locked."""
    user = await make_user("ev3@example.com")
    async with session_factory() as s, s.begin():
        project = Project(owner_id=user.id, title="Hostel bill split", idea_text="idea")
        s.add(project)
        await s.flush()
        run = Run(project_id=project.id, state="Researching", cost_cap_usd=5)
        s.add(run)
    await login(api, "ev3@example.com")
    url = f"/api/v1/runs/{run.id}/research"
    cur = (await api.get(url)).json()
    assert cur["locked"] is False and cur["budget_shares"]["A"] == 0.25
    assert (await api.patch(url, json={"budget_shares": {"D": 0.01}})).status_code in (401, 403)
    ok = await api.patch(url, json={"budget_shares": {"D": 0.01}}, headers=csrf_headers(api))
    assert ok.status_code == 200 and ok.json()["budget_shares"]["D"] == 0.01
    for bad in ({"budget_shares": {"D": 2}}, {"budget_shares": {"Q": 0.1}}, {"x": 1}):
        r = await api.patch(url, json=bad, headers=csrf_headers(api))
        assert r.status_code == 422, bad
    await ResearchAgent().run(context(stub_settings, session_factory, run, "S"))
    locked = await api.patch(url, json={"budget_shares": {"D": 0.5}}, headers=csrf_headers(api))
    assert locked.status_code == 409 and (await api.get(url)).json()["locked"] is True

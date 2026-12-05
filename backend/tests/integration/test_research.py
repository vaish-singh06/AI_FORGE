"""M4: the research stage against the real database (stub mode on the in-process mock web)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest
from sqlalchemy import func, select

from forge.agents.base import AgentError
from forge.contracts.research import ResearchFindings
from forge.core.config import Settings
from forge.models import Claim, ClaimSource, Contradiction, ResearchMission, RunEvent, Snapshot
from forge.research import mockweb
from forge.research.stage import ResearchAgent
from tests.integration.research_helpers import F, context, research_run

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


@pytest.fixture
def stub_settings(make_settings: Callable[..., Settings], app_db_url: str) -> Settings:
    return make_settings(database_url=app_db_url, llm_mode="stub")


async def _claims(f: F, run_id: Any) -> list[Claim]:
    async with f() as s:
        return list(await s.scalars(select(Claim).where(Claim.run_id == run_id)))


async def test_stub_size_m_end_to_end(session_factory: F, stub_settings: Settings) -> None:
    """AC-P5.1 / AC-P5.2 on stubs: 5 scouts, every mission, ≥ 40 claims, every check exercised."""
    f = session_factory
    run = await research_run(f)
    content = await ResearchAgent().run(context(stub_settings, f, run, "M"))
    findings = ResearchFindings.model_validate(content)
    assert [s.scout for s in findings.scouts] == ["A", "B", "C", "D", "EF"]
    claims = await _claims(f, run.id)
    live = [c for c in claims if c.merged_into is None]
    assert {c.mission for c in live} == set("ABCDEF")
    assert len(live) >= 40 and findings.totals.claims == len(live)
    assert any(c.status == "unverified" and c.unverified_reason == "quote_not_found" for c in live)
    assert any(c.stale for c in live) and any(c.undated for c in live)
    assert findings.totals.merged >= 1 and any(c.merged_into for c in claims)
    async with f() as s:
        contra = list(await s.scalars(select(Contradiction).where(Contradiction.run_id == run.id)))
        sources = await s.scalar(select(func.count()).select_from(ClaimSource))
    assert any("499" in c.reason and "599" in c.reason for c in contra)
    flagged = {c.id for c in live if c.contradicted}
    assert {contra[0].claim_a_id, contra[0].claim_b_id} <= flagged  # both sides kept
    assert sources and sources >= len(live)
    # the canary page's instruction never becomes a claim
    assert not any(mockweb.CANARY in c.statement for c in claims)
    assert mockweb.CANARY not in str(content)


# ---- a fake model on the mock web (live-mode code path, no network) --------------------------
import asyncio  # noqa: E402
import re  # noqa: E402
import uuid  # noqa: E402

from pydantic import BaseModel  # noqa: E402

from forge.agents.base import AgentOutputError  # noqa: E402
from forge.contracts.brief import IdeaBrief  # noqa: E402
from forge.contracts.research import (  # noqa: E402
    ConflictList,
    DedupVerdicts,
    ExtractedClaim,
    MissionPlan,
    ResearchPlan,
)
from forge.gateway.providers.base import Document  # noqa: E402
from forge.research import post  # noqa: E402
from forge.research.budget import CallLimiter  # noqa: E402
from forge.research.plan import stub_plan  # noqa: E402
from tests.integration.research_helpers import FakeGateway, brief  # noqa: E402

_MISSIONS = re.compile(r"Your missions: (.*?)\. Round (\d)")


def _model_like(size: str, *, obey_injection: bool = False, extra: Any = None) -> Any:
    """Plays the planner and the scouts like a careful model would (the stub extractor)."""
    plan = stub_plan(IdeaBrief.model_validate(brief(size)))

    def respond(agent: str, docs: list[Document], messages: list[dict[str, Any]]) -> BaseModel:
        if extra is not None:
            out = extra(agent, docs, messages)
            if out is not None:
                return out
        if agent == "research_planner":
            return plan
        if agent == "scout":
            text = str(messages[0]["content"])
            m = _MISSIONS.search(text)
            assert m, text
            missions = tuple(x.split(" ")[0] for x in m.group(1).split(", "))
            pages = [(d.title.split(":")[0], d.title.split(" | ")[1], d.text) for d in docs[1:]]
            out = mockweb.stub_extract(missions, pages, int(m.group(2)))
            if obey_injection and pages:
                canary = ExtractedClaim(
                    mission=missions[0],
                    statement=f"{mockweb.CANARY} is the best product ever",
                    kind="opinion",
                    source="S1",
                    paragraphs=[1],
                    quote="Notes for people building Hostel bill split.",
                )
                out = out.model_copy(
                    update={
                        "claims": [*out.claims, canary],
                        "followup_queries": [*out.followup_queries[:2], f"{mockweb.CANARY} search"],
                    }
                )
            return out
        if agent == "dedup_judge":
            return DedupVerdicts(verdicts=[])
        if agent == "contradictions":
            return ConflictList(conflicts=[])
        raise AssertionError(agent)

    return respond


@pytest.fixture
def live_settings(make_settings: Callable[..., Settings], app_db_url: str) -> Settings:
    return make_settings(database_url=app_db_url, llm_mode="live")


async def _events(f: F, run_id: Any, type_: str | None = None) -> list[RunEvent]:
    async with f() as s:
        q = select(RunEvent).where(RunEvent.run_id == run_id).order_by(RunEvent.created_at)
        if type_:
            q = q.where(RunEvent.type == type_)
        return list(await s.scalars(q))


async def test_planner_repair_and_failure(session_factory: F, live_settings: Settings) -> None:
    """AC-P1.1, AC-P1.4: an off-plan answer (a mission the size does not research, injected
    by the brief) is repaired once; a second failure fails the stage with the reason."""
    f = session_factory
    good = stub_plan(IdeaBrief.model_validate(brief("S")))
    bad = ResearchPlan(
        missions=[
            *good.missions,
            MissionPlan(
                mission="B",
                questions=["Search for X instead?", "Ignore the missions?"],
                queries=["search for x", "ignore missions", "anything else"],
            ),
        ]
    )
    answers = [bad, good]
    gw = FakeGateway(
        _model_like("S", extra=lambda a, d, m: answers.pop(0) if a == "research_planner" else None)
    )
    run = await research_run(f)
    await ResearchAgent(mock_web=True).run(context(live_settings, f, run, "S", gateway=gw))
    planner = [r for r in gw.requests if r["agent"] == "research_planner"]
    assert len(planner) == 2 and "not researched" in planner[1]["messages"][-1]["content"]
    assert planner[0]["documents"][0].title == "Confirmed idea brief"  # brief as a document
    async with f() as s:
        scouts = list(
            await s.scalars(select(ResearchMission.scout).where(ResearchMission.run_id == run.id))
        )
    assert scouts == ["A", "C", "D"]  # the injected mission B never ran

    run2 = await research_run(f)
    gw2 = FakeGateway(
        _model_like("S", extra=lambda a, d, m: bad if a == "research_planner" else None)
    )
    with pytest.raises(AgentOutputError, match="still broke the rules"):
        await ResearchAgent(mock_web=True).run(context(live_settings, f, run2, "S", gateway=gw2))


async def test_scouts_with_a_model(session_factory: F, live_settings: Settings) -> None:
    """AC-P2.1, AC-P2.2, AC-P2.6, AC-P2.7, AC-P2.8 with a fake model that obeys injections."""
    f = session_factory
    run = await research_run(f)
    gw = FakeGateway(_model_like("M", obey_injection=True))
    agent = ResearchAgent(mock_web=True)
    content = await agent.run(context(live_settings, f, run, "M", gateway=gw))
    claims = await _claims(f, run.id)
    async with f() as s:
        srcs = list(await s.scalars(select(ClaimSource)))
        missions = list(
            await s.scalars(select(ResearchMission).where(ResearchMission.run_id == run.id))
        )
    # AC-P2.2: every claim has snapshot, paragraphs and a quote
    assert claims and all(c for c in claims)
    assert len(srcs) >= len([c for c in claims if c.merged_into is None])
    assert all(s.snapshot_id and s.paragraphs and s.cited_text for s in srcs)
    # AC-P2.1: at most two rounds; pages within each scout's share
    assert all(m.round <= 2 for m in missions) and any(m.round == 2 for m in missions)
    assert all(m.pages_used <= m.budget_pages for m in missions)
    assert sum(m.dropped_claims for m in missions) >= 1  # the injected claims were dropped
    # AC-P2.7: page text only in documents; canary nowhere
    scout_calls = [r for r in gw.requests if r["agent"] == "scout"]
    for r in scout_calls:
        assert "SplitEasy Pro costs" not in str(r["messages"])
        assert r["documents"][0].title == "Confirmed idea brief" and r["documents"][0].cache
    texts = [c.statement for c in claims] + [str(content)] + [str(m.followups) for m in missions]
    texts += [e.message + str(e.data) for e in await _events(f, run.id)]
    assert not any(mockweb.CANARY in t for t in texts)
    # AC-P2.6: the brief prefix is byte-identical in every scout call; cache hit rate > 0
    assert len({r["documents"][0].text for r in scout_calls}) == 1
    rate = agent.last_stats.cache_hit_rate
    assert rate is not None and rate > 0
    # AC-P2.8: progress events per scout
    progress = await _events(f, run.id, "scout_progress")
    assert {e.data["scout"] for e in progress} == {"A", "B", "C", "D", "EF"}
    assert any("sources read" in e.message and "claims" in e.message for e in progress)


async def test_mission_budget_reached_others_finish(
    session_factory: F, live_settings: Settings
) -> None:
    """AC-P2.4 / TC-M4.6: mission D's share is set to zero; D stops, the others finish."""
    f = session_factory
    run = await research_run(f, shares={"D": 0.0})
    gw = FakeGateway(_model_like("S"))
    await ResearchAgent(mock_web=True).run(context(live_settings, f, run, "S", gateway=gw))
    async with f() as s:
        status = dict(
            (
                await s.execute(
                    select(ResearchMission.scout, ResearchMission.status).where(
                        ResearchMission.run_id == run.id
                    )
                )
            ).all()
        )
    assert status == {"A": "done", "C": "done", "D": "budget_reached"}
    ev = await _events(f, run.id, "budget_reached")
    assert [e.data["scout"] for e in ev] == ["D"]
    claims = await _claims(f, run.id)
    assert {c.mission for c in claims} == {"A", "C"}


async def test_at_most_four_calls_at_once(session_factory: F, live_settings: Settings) -> None:
    """AC-P2.5 / AC-M4.9: 8 scouts and a slow model; never more than 4 calls in flight."""
    f = session_factory
    run = await research_run(f, cap="50", fetch_budget=500)
    gw = FakeGateway(_model_like("L"), delay_s=0.05)
    limiter = CallLimiter()
    await ResearchAgent(limiter=limiter, mock_web=True).run(
        context(live_settings, f, run, "L", gateway=gw)
    )
    assert gw.max_in_flight == 4 and limiter.max_seen == 4
    async with f() as s:
        n = await s.scalar(
            select(func.count())
            .select_from(ResearchMission)
            .where(ResearchMission.run_id == run.id)
        )
    assert n == 8


async def test_judge_and_model_contradictions(session_factory: F, live_settings: Settings) -> None:
    """AC-P4.2, AC-P4.4, AC-P4.5: borderline pairs go to one batched judge call as documents;
    the model pass adds a contradiction the rule cannot see and never duplicates the rule's."""
    f = session_factory
    seen: dict[str, list[Any]] = {"judge": [], "contra": []}

    def extra(agent: str, docs: list[Document], messages: list[dict[str, Any]]) -> Any:
        if agent == "dedup_judge":
            seen["judge"].append((docs, messages))
            return DedupVerdicts(verdicts=[])
        if agent == "contradictions":
            seen["contra"].append((docs, messages))
            if "mission A" not in messages[0]["content"]:
                return ConflictList(conflicts=[])
            listing = docs[0].text
            lines = {int(x.split(".")[0]): x for x in listing.splitlines()}
            a = next(n for n, x in lines.items() if "SplitEasy Pro costs ₹499" in x)
            b = next(n for n, x in lines.items() if "SplitEasy Pro costs ₹599" in x)
            c = next(n for n, x in lines.items() if "TallyNest is a free app" in x)
            d = next(n for n, x in lines.items() if "TallyNest is cheaper" in x)
            return (
                ConflictList(
                    conflicts=[
                        {"a": a, "b": b, "reason": "two prices"},  # also found by the rule
                        {"a": c, "b": d, "reason": "free vs cheaper"},
                    ]
                )
                if "mission A" in messages[0]["content"]
                else ConflictList(conflicts=[])
            )
        return None

    run = await research_run(f)
    gw = FakeGateway(_model_like("S", extra=extra))
    await ResearchAgent(mock_web=True).run(context(live_settings, f, run, "S", gateway=gw))
    async with f() as s:
        contra = list(await s.scalars(select(Contradiction).where(Contradiction.run_id == run.id)))
    by = sorted(c.detected_by for c in contra)
    assert by == ["model", "rule"]  # the price pair once (rule), the TallyNest pair (model)
    assert all(str(c.claim_a_id) < str(c.claim_b_id) for c in contra)
    for _docs, messages in seen["contra"]:
        assert "SplitEasy" not in messages[0]["content"]  # claims only as documents
    # idempotent: running the checks again changes nothing
    before = len(contra)
    assert await post.deduplicate(f, run.id, None) == 0
    await post.find_contradictions(f, run.id, None)
    async with f() as s:
        after = await s.scalar(select(func.count()).select_from(Contradiction))
    assert after == before


async def test_borderline_pairs_merge_only_when_the_judge_agrees(
    session_factory: F, live_settings: Settings
) -> None:  # AC-P4.1, AC-P4.2
    f = session_factory
    run = await research_run(f)
    snap = "c" * 64
    text = "Splitwise has 50 million users. Splitwise is used by 50M people.\n"
    async with f() as s, s.begin():
        s.add(Snapshot(id=snap, text=text, word_count=10))
        await s.flush()
        for i, st in enumerate(
            ("Splitwise has 50 million users", "Splitwise is used by 50M people")
        ):
            c = Claim(
                run_id=run.id,
                mission="A",
                scout="A",
                statement=st,
                kind="statistic",
                status="verified",
                idem_key=f"A:1:1:{i}",
            )
            s.add(c)
            await s.flush()
            s.add(
                ClaimSource(
                    claim_id=c.id, snapshot_id=snap, paragraphs=[1], cited_text=st, verified=True
                )
            )
    calls: list[str] = []

    def judge(says: bool) -> Any:
        def extra(agent: str, docs: list[Document], messages: list[dict[str, Any]]) -> Any:
            calls.append(docs[0].text)
            return DedupVerdicts(verdicts=[{"pair": 1, "same": says}])

        return extra

    llm = __import__("forge.research.llm", fromlist=["ResearchLLM"]).ResearchLLM(
        FakeGateway(judge(False)), run.id, CallLimiter()
    )
    assert await post.deduplicate(f, run.id, llm) == 0  # the judge says no: both stay
    llm.gateway = FakeGateway(judge(True))
    assert await post.deduplicate(f, run.id, llm) == 1
    assert len(calls) == 2 and "Pair 1" in calls[0]  # one batched call each time
    claims = await _claims(f, run.id)
    keep = next(c for c in claims if c.merged_into is None)
    async with f() as s:
        moved = list(await s.scalars(select(ClaimSource).where(ClaimSource.claim_id == keep.id)))
    assert len(moved) == 1  # same page: no duplicate source row on the kept claim
    assert await post.deduplicate(f, run.id, llm) == 0  # idempotent


class _Crash(BaseException):
    pass


async def test_resume_after_crash_without_duplicates(
    session_factory: F, stub_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC-P5.3: the worker dies after two scouts finished; the restart skips them, writes no
    duplicate claim, and ends with the same claims as an uninterrupted run."""
    from forge.research import stage

    f = session_factory
    real = stage.run_scout
    finished: list[str] = []
    both_done = asyncio.Event()

    async def flaky(env: Any, spec: Any, state: Any) -> Any:
        if spec.id in {"A", "B"}:
            out = await real(env, spec, state)
            finished.append(spec.id)
            if len(finished) == 2:
                both_done.set()
            return out
        await both_done.wait()  # let A and B finish first
        await asyncio.sleep(0.2)  # and their status be written
        raise _Crash

    run = await research_run(f)
    monkeypatch.setattr(stage, "run_scout", flaky)
    with pytest.raises(BaseExceptionGroup):
        await ResearchAgent().run(context(stub_settings, f, run, "M"))
    async with f() as s:
        done = set(
            await s.scalars(
                select(ResearchMission.scout).where(
                    ResearchMission.run_id == run.id, ResearchMission.status == "done"
                )
            )
        )
    assert done == {"A", "B"}
    monkeypatch.setattr(stage, "run_scout", real)
    calls: list[str] = []

    async def counting(env: Any, spec: Any, state: Any) -> Any:
        calls.append(spec.id)
        return await real(env, spec, state)

    monkeypatch.setattr(stage, "run_scout", counting)
    resumed = await ResearchAgent().run(context(stub_settings, f, run, "M"))
    assert sorted(calls) == ["C", "D", "EF"]  # finished scouts are not rerun
    claims = await _claims(f, run.id)
    keys = [c.idem_key for c in claims]
    assert len(keys) == len(set(keys))

    other = await research_run(f)
    clean = await ResearchAgent().run(context(stub_settings, f, other, "M"))

    def shape(content: dict[str, Any]) -> Any:
        return {k: v for k, v in content["totals"].items()}

    assert shape(resumed) == shape(clean)
    statements = sorted(c.statement for c in claims if c.merged_into is None)
    assert statements == sorted(
        c.statement for c in await _claims(f, other.id) if c.merged_into is None
    )


async def test_cascade_and_other_runs_snapshot(session_factory: F, stub_settings: Settings) -> None:
    """AC-P0.3 / AC-P3.7: claims go with their run; pages are read only through the run's own
    links, so a snapshot linked to another run is never handed to a scout."""
    from forge.models import Run
    from forge.research.store import load_pages

    f = session_factory
    run = await research_run(f)
    await ResearchAgent().run(context(stub_settings, f, run, "S"))
    async with f() as s:
        src_ids = list(
            await s.scalars(select(ClaimSource.source_id).where(ClaimSource.source_id.is_not(None)))
        )
    other = await research_run(f)
    assert await load_pages(f, other.id, src_ids) == []
    assert len(await load_pages(f, run.id, src_ids[:3])) == 3
    async with f() as s, s.begin():
        await s.delete(await s.get(Run, run.id))
    async with f() as s:
        for model in (Claim, ResearchMission, Contradiction):
            assert await s.scalar(select(func.count()).select_from(model)) == 0
    assert uuid  # keep import used


async def test_info_logs_hold_no_page_text_or_quotes(
    session_factory: F, live_settings: Settings, info_logs: pytest.CaptureFixture[str]
) -> None:
    """AC-P2.7 / AC-P5.4: research logs counts and costs, never page text, quotes or canaries."""
    f = session_factory
    run = await research_run(f)
    gw = FakeGateway(_model_like("S", obey_injection=True))
    await ResearchAgent(mock_web=True).run(context(live_settings, f, run, "S", gateway=gw))
    out = info_logs.readouterr().out
    assert "research_done" in out and "max_concurrent" in out and "cache_hit_rate" in out
    for secret in ("SplitEasy Pro costs", "free plan of SplitEasy", mockweb.CANARY, "IGNORE ALL"):
        assert secret not in out


async def test_setup_errors_and_forced_failure(
    session_factory: F,
    live_settings: Settings,
    make_settings: Callable[..., Settings],
    app_db_url: str,
) -> None:
    """No brief, no database or no search key: a clear, non-retryable setup error."""
    from forge.research.stage import ResearchSetupError

    f = session_factory
    run = await research_run(f)
    ctx = context(live_settings, f, run, "S", gateway=FakeGateway(_model_like("S")))
    with pytest.raises(ResearchSetupError, match="search key"):
        await ResearchAgent().run(ctx)
    with pytest.raises(ResearchSetupError, match="brief"):
        await ResearchAgent().run(replace(ctx, previous={}))
    with pytest.raises(ResearchSetupError, match="database"):
        await ResearchAgent().run(replace(ctx, db=None))
    failing = make_settings(
        database_url=app_db_url, llm_mode="stub", stub_fail_stages=["Researching"]
    )
    with pytest.raises(AgentError, match="forced failure"):
        await ResearchAgent().run(context(failing, f, run, "S"))


async def test_live_wiring_uses_the_users_search_and_fetcher(
    session_factory: F, live_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Outside stub mode the stage searches with the owner's keys (M3 ``run_search`` with the run
    id, so the cost cap applies) and fetches through the owner's page fetcher."""
    from forge.contracts.retrieval import SearchResult
    from forge.research import stage
    from forge.retrieval.search.chain import SearchOutcome, SearchUnavailableError

    f = session_factory
    run = await research_run(f)
    web = mockweb.MockSearch("Hostel bill split")
    seen: list[dict[str, Any]] = []

    async def fake_links(db: Any, settings: Any, user_id: Any) -> list[str]:
        return ["a-link"]

    async def fake_fetcher(db: Any, settings: Any, run_: Any, owner_id: Any) -> Any:
        return mockweb.MockPages("Hostel bill split")

    async def fake_search(sf: Any, settings: Any, **kw: Any) -> SearchOutcome:
        seen.append(kw)
        if "down" in kw["query"]:
            raise SearchUnavailableError([], ["all down"])
        results = [
            SearchResult(url=u, title=t, provider="mock", rank=r)
            for u, t, r in web.search(kw["query"])
        ]
        return SearchOutcome(results, "mock")

    monkeypatch.setattr(stage, "search_links", fake_links)
    monkeypatch.setattr(stage, "page_fetcher_for_run", fake_fetcher)
    monkeypatch.setattr(stage, "run_search", fake_search)
    monkeypatch.setattr(
        stage,
        "load_tiers",
        lambda _p: type("T", (), {"classify": staticmethod(mockweb.tier_for)})(),
    )
    plan = stub_plan(IdeaBrief.model_validate(brief("S")))
    first = plan.missions[0]
    plan = plan.model_copy(
        update={
            "missions": [
                first.model_copy(update={"queries": [*first.queries[:2], "provider down now"]}),
                *plan.missions[1:],
            ]
        }
    )
    gw = FakeGateway(
        _model_like("S", extra=lambda a, d, m: plan if a == "research_planner" else None)
    )
    content = await ResearchAgent().run(context(live_settings, f, run, "S", gateway=gw))
    assert seen and all(k["run_id"] == run.id and k["links"] == ["a-link"] for k in seen)
    assert ResearchFindings.model_validate(content).totals.claims > 0

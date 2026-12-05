"""The Researching stage (M4): plan → scouts in parallel → checks → the ``research_findings``
artifact.

One worker job runs the whole stage. Each scout is checkpointed in ``research_missions``; a
restarted job skips finished scouts and resumes the rest after their last committed round
(D16). Stub mode runs the same pipeline against the in-process mock web (D21).
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select

from forge.agents.base import AgentContext, AgentError
from forge.contracts.brief import IdeaBrief
from forge.contracts.research import ResearchFindings
from forge.core.config import LLMMode
from forge.core.logging import get_logger
from forge.gateway.errors import BudgetExceededError
from forge.models import Claim, Contradiction, Project, ResearchMission, Run
from forge.models.evidence import RunSource
from forge.research import mockweb
from forge.research.budget import CallLimiter, ScoutBudget, split_budgets
from forge.research.llm import CallStats, ResearchLLM
from forge.research.plan import (
    ScoutSpec,
    assign_scouts,
    brief_document,
    make_plan,
    plan_summary,
    stub_plan,
)
from forge.research.post import deduplicate, finalise, find_contradictions
from forge.research.scout import Hit, ScoutEnv, ScoutReport, ScoutState, run_scout
from forge.research.store import SF, set_mission
from forge.retrieval.search.chain import NoSearchProviderError, SearchUnavailableError
from forge.retrieval.service import page_fetcher_for_run, run_search, search_links
from forge.retrieval.store import RunRetriever
from forge.retrieval.tiers import load_tiers

log = get_logger("forge.research")
SEARCH_RESULTS = 10


class ResearchSetupError(AgentError):
    """Research cannot start (no search key, no brief). Retrying will not help."""


class ResearchAgent:
    name = "research"

    def __init__(self, *, limiter: CallLimiter | None = None, mock_web: bool = False) -> None:
        self.limiter = limiter or CallLimiter()
        #: Use the in-process mock web even with a model (tests: real pipeline, fake model).
        self.mock_web = mock_web
        self.last_stats = CallStats()

    async def run(self, ctx: AgentContext) -> dict[str, Any]:
        sf: SF | None = ctx.db
        if sf is None:
            raise ResearchSetupError("research needs the database")
        raw = ctx.previous.get(IdeaBrief.KIND)
        if raw is None:
            raise ResearchSetupError("research needs a confirmed idea brief")
        brief = IdeaBrief.model_validate(raw)
        stub = ctx.settings.llm_mode is LLMMode.STUB
        if stub:
            if ctx.settings.stub_stage_delay_s:
                await asyncio.sleep(ctx.settings.stub_stage_delay_s)
            if "Researching" in ctx.settings.stub_fail_stages:
                raise AgentError("research: forced failure (STUB_FAIL_STAGES)")
        llm = None if stub else ResearchLLM(ctx.gateway, ctx.run_id, self.limiter)

        specs, rows = await self._plan(ctx, sf, brief, llm)
        today = await self._started(sf, ctx.run_id)
        async with sf() as db:
            run = await db.get(Run, ctx.run_id)
            project = await db.get(Project, run.project_id) if run else None
            if run is None or project is None:
                raise ResearchSetupError("the run disappeared")
            owner_id = project.owner_id
            offline = stub or self.mock_web
            if offline:
                pages: Any = mockweb.MockPages(brief.title)
                tier_for = mockweb.tier_for
            else:
                pages = await page_fetcher_for_run(db, ctx.settings, run, owner_id)
                tiers = load_tiers(ctx.settings.source_tiers_file)
                tier_for = tiers.classify
            links = None if offline else await search_links(db, ctx.settings, owner_id)
        if links is not None and not links:
            raise ResearchSetupError(
                "Add a search key (Settings → Search) before research can run."
            )

        async def search(query: str) -> list[Hit]:
            if offline:
                return [Hit(u, t, r) for u, t, r in mockweb.MockSearch(brief.title).search(query)]
            try:
                out = await run_search(
                    sf,
                    ctx.settings,
                    user_id=owner_id,
                    query=query,
                    run_id=ctx.run_id,
                    n=SEARCH_RESULTS,
                    links=links,
                )
            except (SearchUnavailableError, NoSearchProviderError) as exc:
                log.warning("research_search_failed", error=type(exc).__name__)
                return []
            return [Hit(r.url, r.title, r.rank) for r in out.results]

        async with sf() as rdb:
            retriever = RunRetriever(rdb, ctx.run_id, pages, tier_for=tier_for, commit_each=True)
            env = ScoutEnv(
                run_id=ctx.run_id,
                sf=sf,
                size=brief.size,
                retriever=retriever,
                search=search,
                tier_for=tier_for,
                brief_doc=brief_document(brief),
                today=today,
                prompts_dir=ctx.settings.prompts_dir,
                llm=llm,
                stub=stub,
            )
            reports = await self._scouts(env, specs, rows, charged=not stub and self._charged(ctx))

        merged = await deduplicate(sf, ctx.run_id, llm)
        await env.event(
            "claims_checked", f"Claims checked; {merged} duplicates merged", {"merged": merged}
        )
        found = await find_contradictions(sf, ctx.run_id, llm)
        await finalise(sf, ctx.run_id, today)
        if found:
            await env.event(
                "contradictions_found", f"{found} contradictions found", {"contradictions": found}
            )
        stats = CallStats()
        for r in reports.values():
            stats.add(r.stats)
        if llm is not None:
            stats = llm.stats
        self.last_stats = stats
        rate = stats.cache_hit_rate
        log.info(
            "research_done",
            calls=stats.calls,
            max_concurrent=self.limiter.max_seen,
            cache_hit_rate="n/a" if rate is None else f"{rate:.3f}",
            cost_usd=str(stats.cost_usd),
        )
        return await self._artifact(sf, ctx.run_id, brief.size)

    @staticmethod
    def _charged(ctx: AgentContext) -> bool:
        return ctx.settings.llm_mode in {LLMMode.LIVE, LLMMode.RECORD}

    # ---- planning and checkpoints --------------------------------------------------------
    async def _plan(
        self, ctx: AgentContext, sf: SF, brief: IdeaBrief, llm: ResearchLLM | None
    ) -> tuple[list[ScoutSpec], list[ResearchMission]]:
        async with sf() as db:
            rows = list(
                await db.scalars(
                    select(ResearchMission)
                    .where(ResearchMission.run_id == ctx.run_id)
                    .order_by(ResearchMission.position)
                )
            )
        if rows:  # resume (D16)
            specs = [
                ScoutSpec(
                    r.scout,
                    r.position,
                    tuple(r.missions),
                    r.half,
                    tuple(r.questions),
                    tuple(r.queries),
                )
                for r in rows
            ]
            return specs, rows
        plan = stub_plan(brief) if llm is None else (await make_plan(llm, brief))[0]
        specs = assign_scouts(plan, brief.size)
        async with sf() as db, db.begin():
            run = await db.get(Run, ctx.run_id, with_for_update=True)
            if run is None:
                raise ResearchSetupError("the run disappeared")
            shares = split_budgets(
                [(s.id, s.missions) for s in specs],
                remaining_usd=run.cost_cap_usd - run.cost_usd,
                remaining_pages=max(0, run.fetch_budget - run.fetches_used),
                overrides=run.research_budget_shares,
            )
            rows = [
                ResearchMission(
                    run_id=ctx.run_id,
                    scout=s.id,
                    position=s.position,
                    missions=list(s.missions),
                    half=s.half,
                    questions=list(s.questions),
                    queries=list(s.queries),
                    budget_usd=shares[s.id].usd,
                    budget_pages=shares[s.id].pages,
                )
                for s in specs
            ]
            db.add_all(rows)
            from forge.pipeline.events import emit  # local: keeps the import list short

            await emit(
                db,
                ctx.run_id,
                "research_planned",
                stage="Researching",
                message=f"{len(specs)} scouts planned for a size {brief.size} idea",
                data={"size": brief.size, "scouts": plan_summary(specs)},
            )
        return specs, rows

    @staticmethod
    async def _started(sf: SF, run_id: uuid.UUID) -> date:
        """Freshness is measured against when research started, so a resume or a replay gives
        the same answer (D9)."""
        async with sf() as db:
            first = await db.scalar(
                select(func.min(ResearchMission.created_at)).where(ResearchMission.run_id == run_id)
            )
        return (first or datetime.now(UTC)).date()

    async def _scouts(
        self, env: ScoutEnv, specs: list[ScoutSpec], rows: list[ResearchMission], *, charged: bool
    ) -> dict[str, ScoutReport]:
        reports: dict[str, ScoutReport] = {}
        by_id = {r.scout: r for r in rows}

        async def one(spec: ScoutSpec) -> None:
            row = by_id[spec.id]
            if row.status in {"done", "budget_reached"}:
                return
            budget = ScoutBudget(
                usd=row.budget_usd,
                pages=row.budget_pages,
                spent_usd=row.spent_usd,
                pages_used=row.pages_used,
                charged=charged,
            )
            state = ScoutState(row.id, row.round, list(row.followups), budget)
            await set_mission(env.sf, row.id, status="running")
            await env.event(
                "scout_started",
                f"Scout {spec.id} started",
                {"scout": spec.id, "missions": list(spec.missions)},
            )
            try:
                report = await run_scout(env, spec, state)
            except (BudgetExceededError, asyncio.CancelledError):
                raise
            except Exception as exc:  # one scout failing does not stop the others
                log.warning("scout_failed", scout=spec.id, error_type=type(exc).__name__)
                await set_mission(
                    env.sf, row.id, status="failed", error=f"{type(exc).__name__}: {exc}"[:2000]
                )
                reports[spec.id] = ScoutReport(status="failed", reason=type(exc).__name__)
                return
            reports[spec.id] = report
            await set_mission(env.sf, row.id, status=report.status)
            if report.status == "budget_reached":
                await env.event(
                    "budget_reached",
                    f"Scout {spec.id}: budget reached",
                    {"scout": spec.id, "missions": list(spec.missions), "detail": report.reason},
                )
            await env.event(
                "scout_done",
                f"Scout {spec.id}: {report.claims} claims from {report.sources} sources",
                {
                    "scout": spec.id,
                    "status": report.status,
                    "claims": report.claims,
                    "sources": report.sources,
                    "dropped": report.dropped,
                },
            )

        async with asyncio.TaskGroup() as tg:
            for spec in specs:
                tg.create_task(one(spec))
        async with env.sf() as db:
            statuses = list(
                await db.scalars(
                    select(ResearchMission.status).where(ResearchMission.run_id == env.run_id)
                )
            )
        if statuses and all(s == "failed" for s in statuses):
            raise AgentError("research: every scout failed")
        return reports

    # ---- artifact ------------------------------------------------------------------------
    @staticmethod
    async def _artifact(sf: SF, run_id: uuid.UUID, size: str) -> dict[str, Any]:
        async with sf() as db:
            missions = list(
                await db.scalars(
                    select(ResearchMission)
                    .where(ResearchMission.run_id == run_id)
                    .order_by(ResearchMission.position)
                )
            )
            claims = list(
                await db.execute(
                    select(Claim.id, Claim.scout, Claim.status, Claim.stale, Claim.contradicted)
                    .where(Claim.run_id == run_id, Claim.merged_into.is_(None))
                    .order_by(Claim.created_at, Claim.idem_key)
                )
            )
            n_contra = await db.scalar(
                select(func.count())
                .select_from(Contradiction)
                .where(Contradiction.run_id == run_id)
            )
            n_merged = await db.scalar(
                select(func.count())
                .select_from(Claim)
                .where(Claim.run_id == run_id, Claim.merged_into.is_not(None))
            )
            n_sources = await db.scalar(
                select(func.count()).select_from(RunSource).where(RunSource.run_id == run_id)
            )
        per_scout: dict[str, list[Any]] = {}
        for c in claims:
            per_scout.setdefault(c.scout, []).append(c)
        verified = [c for c in claims if c.status != "unverified"]
        content = {
            "size": size,
            "scouts": [
                {
                    "scout": m.scout,
                    "missions": list(m.missions),
                    "status": m.status,
                    "rounds": m.round,
                    "sources_read": m.sources_read,
                    "claims": len(per_scout.get(m.scout, [])),
                    "verified": sum(c.status != "unverified" for c in per_scout.get(m.scout, [])),
                    "spent_usd": f"{Decimal(m.spent_usd):f}",
                    "unanswered": list(m.unanswered)[:10],
                }
                for m in missions
            ],
            "totals": {
                "claims": len(claims),
                "verified": len(verified),
                "unverified": len(claims) - len(verified),
                "stale": sum(bool(c.stale) for c in claims),
                "contradicted": sum(bool(c.contradicted) for c in claims),
                "merged": n_merged or 0,
                "contradictions": n_contra or 0,
                "sources": n_sources or 0,
            },
            "claim_ids": [str(c.id) for c in claims][:2000],
        }
        return ResearchFindings.model_validate(content).model_dump(mode="json")

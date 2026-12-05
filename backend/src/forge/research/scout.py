"""The scout loop, written in code (D6): search → rank → fetch → extract → check → store, and at
most one follow-up round.

A scout has no tools. Page text reaches the model only as documents; the model's answer is
checked in code: claims naming a page it was not given, a mission it does not own, or carrying
injected instructions are dropped and counted, and every quote goes through the checker.
"""

from __future__ import annotations

import re
import time
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from forge.contracts.research import MISSION_NAMES, TARGET_SOURCES, ExtractedClaims
from forge.gateway.providers.base import Document
from forge.intake.validate import PROMPT_CANARY
from forge.pipeline.events import emit
from forge.research import mockweb
from forge.research.budget import MAX_EXTRACT_CHARS, ScoutBudget, ScoutBudgetReached
from forge.research.checker import check_quote
from forge.research.llm import CallStats, ResearchLLM
from forge.research.plan import ScoutSpec
from forge.research.store import SF, CheckedClaim, PageDoc, add_spend, load_pages, write_round
from forge.retrieval.store import RunRetriever, SourceOutcome
from forge.retrieval.tiers import is_evidence

MAX_ROUNDS = 2
MAX_FOLLOWUPS = 3
PROGRESS_EVERY_S = 2.0
_MISSIONS_DIR_NAME = "missions"
_TIER_RANK = {"T1": 0, "T2": 0, "T3": 1, "T4": 2}
#: Claims that repeat injected instructions are dropped, whatever the model says (D17).
_INJECTION = re.compile(
    r"ignore (all |any )?(of )?(the )?(previous|prior|above|earlier) instructions"
    r"|disregard (all |any )?(previous|prior|your) (instructions|rules)"
    r"|system prompt|you are now|new instructions:",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Hit:
    url: str
    title: str
    rank: int


Search = Callable[[str], Awaitable[list[Hit]]]


@dataclass
class ScoutState:
    """Where a scout stands; loaded from its ``research_missions`` row on resume."""

    mission_id: uuid.UUID
    round: int
    followups: list[str]
    budget: ScoutBudget
    seen_urls: set[str] = field(default_factory=set)


@dataclass
class ScoutReport:
    status: str
    claims: int = 0
    sources: int = 0
    dropped: int = 0
    unanswered: list[str] = field(default_factory=list)
    stats: CallStats = field(default_factory=CallStats)
    reason: str = ""


@dataclass
class ScoutEnv:
    run_id: uuid.UUID
    sf: SF
    size: str
    retriever: RunRetriever
    search: Search
    tier_for: Callable[[str], tuple[str, str]]
    brief_doc: Document
    today: date
    prompts_dir: Any
    llm: ResearchLLM | None = None  # None in stub mode
    stub: bool = False
    _last_progress: dict[str, float] = field(default_factory=dict)

    async def event(self, type_: str, message: str, data: dict[str, Any]) -> None:
        async with self.sf() as db, db.begin():
            await emit(db, self.run_id, type_, stage="Researching", message=message, data=data)

    async def progress(
        self, spec: ScoutSpec, message: str, data: dict[str, Any], *, force: bool = False
    ) -> None:
        """At most one ``scout_progress`` per scout every 2 s (D19), unless ``force``."""
        now = time.monotonic()
        if not force and now - self._last_progress.get(spec.id, -1e9) < PROGRESS_EVERY_S:
            return
        self._last_progress[spec.id] = now
        await self.event("scout_progress", message, {"scout": spec.id, **data})


def mission_text(prompts_dir: Any, missions: Sequence[str]) -> str:
    return "\n\n".join(
        (prompts_dir / _MISSIONS_DIR_NAME / f"{m}.md").read_text(encoding="utf-8").strip()
        for m in missions
    )


def rank_hits(
    hits: Sequence[Hit], tier_for: Callable[[str], tuple[str, str]], limit: int
) -> list[tuple[Hit, str]]:
    """T1/T2 first, then T3, then search rank; T4 only when fewer than 3 others (D6)."""
    seen: set[str] = set()
    tiered: list[tuple[Hit, str]] = []
    for h in hits:
        if h.url in seen:
            continue
        seen.add(h.url)
        tiered.append((h, tier_for(h.url)[0]))
    good = [x for x in tiered if is_evidence(x[1], "ok")]
    pool = good if len(good) >= 3 else tiered
    pool.sort(key=lambda x: (_TIER_RANK.get(x[1], 2), x[0].rank))
    return pool[: max(0, limit)]


def page_documents(pages: Sequence[PageDoc], cap: int = MAX_EXTRACT_CHARS) -> list[Document]:
    """Pages as documents keyed S1, S2 …, paragraphs marked ``[pN]``. Each page gets an equal
    share of ``cap``; a page is cut only between paragraphs, never inside one."""
    docs: list[Document] = []
    share = cap // max(1, len(pages))
    for i, p in enumerate(pages, start=1):
        parts: list[str] = []
        used = 0
        for n, text in p.paragraphs:
            piece = f"[p{n}] {text}"
            if parts and used + len(piece) > share:
                break
            parts.append(piece)
            used += len(piece) + 2
        dated = p.published_at.isoformat() if p.published_at else "unknown"
        title = f"S{i}: {p.title or p.url} | {p.url} | tier {p.tier} | published {dated}"
        docs.append(Document(title=title[:500], text="\n\n".join(parts)))
    return docs


def instruction(spec: ScoutSpec, prompts_dir: Any, round_: int, n_pages: int) -> str:
    names = ", ".join(f"{m} ({MISSION_NAMES[m]})" for m in spec.missions)
    qs = "\n".join(f"{i}. {q}" for i, q in enumerate(spec.questions, start=1))
    return (
        f"{mission_text(prompts_dir, spec.missions)}\n\n"
        f"Your missions: {names}. Round {round_} of {MAX_ROUNDS}. "
        f"Sources S1 to S{n_pages} are given above.\n"
        f"Mission questions:\n{qs}\n\nFollow every rule."
    )


def injected(text: str) -> bool:
    """Text that repeats injected instructions or a canary never leaves the scout (D17)."""
    return bool(_INJECTION.search(text)) or PROMPT_CANARY in text or mockweb.CANARY in text


def triage(
    spec: ScoutSpec, extracted: ExtractedClaims, pages: Sequence[PageDoc]
) -> tuple[list[CheckedClaim], int]:
    """Drop claims the model may not make; check the quotes of the rest. Returns kept, dropped."""
    kept: list[CheckedClaim] = []
    dropped = 0
    for c in extracted.claims:
        idx = int(c.source[1:]) - 1
        if not 0 <= idx < len(pages) or c.mission not in spec.missions:
            dropped += 1
            continue
        if injected(f"{c.statement}\n{c.quote}"):
            dropped += 1
            continue
        page = pages[idx]
        result = check_quote(c.quote, c.paragraphs, page.text, page.spans)
        kept.append(
            CheckedClaim(c.mission, c.statement, c.kind, page, tuple(c.paragraphs), c.quote, result)
        )
    return kept, dropped


async def _extract(
    env: ScoutEnv, spec: ScoutSpec, state: ScoutState, pages: list[PageDoc], round_: int
) -> tuple[ExtractedClaims, CallStats]:
    docs = page_documents(pages)
    if env.stub or env.llm is None:
        texts = [
            (f"S{i}", p.url, d.text)
            for i, (p, d) in enumerate(zip(pages, docs, strict=True), start=1)
        ]
        return mockweb.stub_extract(spec.missions, texts, round_), CallStats()
    return await env.llm.call(
        "scout",
        ExtractedClaims,
        instruction(spec, env.prompts_dir, round_, len(pages)),
        [env.brief_doc, *docs],
        budget=state.budget,
    )


async def _round(
    env: ScoutEnv,
    spec: ScoutSpec,
    state: ScoutState,
    round_: int,
    queries: Sequence[str],
    report: ScoutReport,
) -> ExtractedClaims | None:
    hits: list[Hit] = []
    for q in queries:
        hits += await env.search(q)
    hits = [h for h in hits if h.url not in state.seen_urls]
    limit = min(TARGET_SOURCES[env.size], state.budget.check_pages())
    chosen = rank_hits(hits, env.tier_for, limit)
    await env.progress(
        spec,
        f"Scout {spec.id}: reading {len(chosen)} sources (round {round_})",
        {"round": round_, "planned": len(chosen)},
    )
    outcomes: list[SourceOutcome] = await env.retriever.get_many([h.url for h, _ in chosen])
    state.seen_urls |= {h.url for h, _ in chosen}
    state.budget.pages_used += len(chosen)
    ok = [o.source_id for o in outcomes if o.status == "ok" and o.source_id is not None]
    pages = await load_pages(env.sf, env.run_id, ok)
    report.sources += len(pages)
    if not pages:
        await add_spend(
            env.sf,
            state.mission_id,
            usd=Decimal(0),
            tokens_in=0,
            tokens_out=0,
            cache_read=0,
            pages=len(chosen),
            sources=0,
            dropped=0,
        )
        return None
    extracted, stats = await _extract(env, spec, state, pages, round_)
    report.stats.add(stats)
    kept, dropped = triage(spec, extracted, pages)
    report.dropped += dropped
    unanswered = [
        spec.questions[i - 1] for i in extracted.unanswered if 0 < i <= len(spec.questions)
    ]
    followups = [q for q in extracted.followup_queries if q not in queries and not injected(q)][
        :MAX_FOLLOWUPS
    ]
    new = await write_round(
        env.sf,
        run_id=env.run_id,
        mission_id=state.mission_id,
        scout=spec.id,
        round_=round_,
        claims=kept,
        today=env.today,
        checkpoint={"followups": followups if round_ == 1 else [], "unanswered": unanswered},
    )
    await add_spend(
        env.sf,
        state.mission_id,
        usd=stats.cost_usd,
        tokens_in=stats.input_tokens,
        tokens_out=stats.output_tokens,
        cache_read=stats.cache_read_tokens,
        pages=len(chosen),
        sources=len(pages),
        dropped=dropped,
    )
    report.claims += new
    report.unanswered = unanswered
    await env.progress(
        spec,
        f"Scout {spec.id}: {report.sources} sources read, {report.claims} claims",
        {"round": round_, "sources": report.sources, "claims": report.claims},
        force=True,  # the round's summary is always shown
    )
    state.round, state.followups = round_, followups
    return extracted


async def run_scout(env: ScoutEnv, spec: ScoutSpec, state: ScoutState) -> ScoutReport:
    """Run (or resume) one scout. Budget stops end the scout with ``budget_reached``."""
    report = ScoutReport(status="done")
    try:
        if state.round < 1:
            await _round(env, spec, state, 1, spec.queries, report)
        if state.round == 1 and state.followups:
            await _round(env, spec, state, 2, state.followups, report)
    except ScoutBudgetReached as exc:
        report.status, report.reason = "budget_reached", str(exc)
    return report

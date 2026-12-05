"""Research planner and scout assignment (D4, D5; AC-M4.8).

The planner sees only the confirmed brief, as a document. Its plan is checked in code
(:func:`forge.contracts.research.plan_errors`) with one repair call; then scouts are assigned by
size from the fixed table in ``contracts/research.py``.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from forge.contracts.brief import IdeaBrief
from forge.contracts.research import (
    MISSION_NAMES,
    SCOUTS,
    SIZE_MISSIONS,
    SPLIT_AT_L,
    MissionPlan,
    ResearchPlan,
    plan_errors,
)
from forge.gateway.providers.base import Document
from forge.research.llm import CallStats, ResearchLLM
from forge.research.mockweb import MISSION_WORDS

#: Brief fields the planner and scouts see. Provenance and source IDs are left out: they help
#: no search and only cost tokens.
BRIEF_FIELDS = (
    "title",
    "one_liner",
    "problem",
    "target_users",
    "jobs_to_be_done",
    "core_features",
    "non_goals",
    "constraints",
    "success_metrics",
    "assumptions",
    "size",
)


@dataclass(frozen=True)
class ScoutSpec:
    id: str
    position: int
    missions: tuple[str, ...]
    half: int
    questions: tuple[str, ...]
    queries: tuple[str, ...]


def brief_document(brief: IdeaBrief) -> Document:
    """The brief as the first, cacheable document of every research call (D14). The text is
    byte-identical for every call of a run, so providers can reuse the cached prefix."""
    data = brief.model_dump(mode="json", include=set(BRIEF_FIELDS))
    text = json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True)
    return Document(title="Confirmed idea brief", text=text, cache=True)


def planner_instruction(size: str) -> str:
    lines = [f"Plan research for a size {size} idea. Plan exactly these missions:"]
    for m in SIZE_MISSIONS[size]:
        n = "exactly 6" if size == "L" and m in SPLIT_AT_L else "3 to 6"
        lines.append(f"- {m}: {MISSION_NAMES[m]} ({n} queries, 2 to 5 questions)")
    lines.append("Follow every rule.")
    return "\n".join(lines)


async def make_plan(llm: ResearchLLM, brief: IdeaBrief) -> tuple[ResearchPlan, CallStats]:
    size = brief.size
    return await llm.call(
        "research_planner",
        ResearchPlan,
        planner_instruction(size),
        [brief_document(brief)],
        check=lambda p: plan_errors(p, size),
    )


def _words(title: str) -> str:
    return " ".join(re.findall(r"[A-Za-z0-9]+", title.lower())[:6]) or "idea"


def stub_plan(brief: IdeaBrief) -> ResearchPlan:
    """Deterministic plan for stub mode. Queries carry the mock web's mission words."""
    base = _words(brief.title)
    missions = []
    for m in SIZE_MISSIONS[brief.size]:
        n = 6 if brief.size == "L" and m in SPLIT_AT_L else 3
        words = MISSION_WORDS[m]
        missions.append(
            MissionPlan(
                mission=m,
                questions=[
                    f"(stub) What does {MISSION_NAMES[m].lower()} research say about {base}?",
                    f"(stub) Which {MISSION_NAMES[m].lower()} facts change the design of {base}?",
                ],
                queries=[f"{base} {words} {i}" for i in range(1, n + 1)],
            )
        )
    return ResearchPlan(missions=missions)


def assign_scouts(plan: ResearchPlan, size: str) -> list[ScoutSpec]:
    """Scouts for the size (S 3, M 5, L 8). A size L half takes half of its mission's queries;
    a two-mission scout (E+F at size M) takes both missions' questions and queries."""
    specs: list[ScoutSpec] = []
    for position, (sid, missions, half) in enumerate(SCOUTS[size]):
        questions: list[str] = []
        queries: list[str] = []
        for m in missions:
            mp = plan.for_mission(m)
            if mp is None:  # pragma: no cover - plan_errors refuses plans with missing missions
                continue
            questions += mp.questions
            q = list(mp.queries)
            mid = len(q) // 2
            queries += q if half == 0 else (q[:mid] if half == 1 else q[mid:])
        specs.append(
            ScoutSpec(sid, position, missions, half, tuple(questions[:10]), tuple(queries))
        )
    return specs


def plan_summary(specs: list[ScoutSpec]) -> list[dict[str, Any]]:
    return [{"scout": s.id, "missions": list(s.missions), "queries": len(s.queries)} for s in specs]

"""Research contracts (M4, ADR-015): the plan, what a scout's model returns, stored claims, and
the ``research_findings`` artifact.

Two kinds of model output are defined here and both are checked again in code:

* :class:`ResearchPlan` from the planner (D5): per mission, 3-6 queries and 2-5 questions;
* :class:`ExtractedClaims` from a scout's extraction call (D2): each claim names a source by its
  short key (``S1`` …, never the 64-character hash, which models copy badly), the paragraph
  numbers and a verbatim quote of 20-400 characters (D7).

:class:`ClaimOut` is the API and M5 view of a stored claim. :class:`ResearchFindings` v1.0 is
the stage artifact: a per-mission summary and the claim IDs; claims stay in their tables (D18).
"""

from __future__ import annotations

import re
from datetime import date
from typing import Annotated, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from forge.contracts.base import Contract

Mission = Literal["A", "B", "C", "D", "E", "F"]
ScoutId = Literal["A", "A1", "A2", "B", "C", "C1", "C2", "D", "E", "F", "EF"]
ClaimKind = Literal["fact", "statistic", "pricing", "opinion", "comparison"]
ClaimStatus = Literal["verified", "unverified", "contradicted", "stale"]
Confidence = Literal["high", "medium", "low"]
Tier = Literal["T1", "T2", "T3", "T4"]
Size = Literal["S", "M", "L"]
MissionStatus = Literal["pending", "running", "done", "budget_reached", "failed"]
UnverifiedReason = Literal[
    "quote_not_found",
    "paragraph_missing",
    "snapshot_not_in_run",
    "quote_too_short",
    "quote_too_long",
]

MISSIONS: tuple[Mission, ...] = ("A", "B", "C", "D", "E", "F")
MISSION_NAMES: dict[str, str] = {
    "A": "Market and competitors",
    "B": "Users and problem",
    "C": "Technical approach",
    "D": "Services and integrations",
    "E": "Risks and compliance",
    "F": "Reuse",
}
#: D4. Each scout: (id, missions it covers, which half of the mission's queries it runs).
#: ``half`` 0 = all queries, 1 = first half, 2 = second half (size L splits A and C).
SCOUTS: dict[str, tuple[tuple[str, tuple[Mission, ...], int], ...]] = {
    "S": (("A", ("A",), 0), ("C", ("C",), 0), ("D", ("D",), 0)),
    "M": (("A", ("A",), 0), ("B", ("B",), 0), ("C", ("C",), 0), ("D", ("D",), 0),
          ("EF", ("E", "F"), 0)),
    "L": (("A1", ("A",), 1), ("A2", ("A",), 2), ("B", ("B",), 0), ("C1", ("C",), 1),
          ("C2", ("C",), 2), ("D", ("D",), 0), ("E", ("E",), 0), ("F", ("F",), 0)),
}  # fmt: skip
#: Missions a plan must contain for each size.
SIZE_MISSIONS: dict[str, tuple[Mission, ...]] = {
    "S": ("A", "C", "D"),
    "M": MISSIONS,
    "L": MISSIONS,
}
#: Missions split in two at size L need 6 queries so each half gets 3.
SPLIT_AT_L: tuple[Mission, ...] = ("A", "C")
#: D5: target number of sources each scout reads.
TARGET_SOURCES: dict[str, int] = {"S": 5, "M": 6, "L": 8}

QUOTE_MIN, QUOTE_MAX = 20, 400
_SOURCE_KEY = r"^S\d{1,2}$"
_HEX64 = re.compile(r"^[0-9a-f]{64}$")

Query = Annotated[str, Field(min_length=3, max_length=200)]
Question = Annotated[str, Field(min_length=5, max_length=300)]


class _Part(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


# ---- planner output (D5) ---------------------------------------------------------------------
class MissionPlan(_Part):
    mission: Mission
    questions: Annotated[list[Question], Field(min_length=2, max_length=5)]
    queries: Annotated[list[Query], Field(min_length=3, max_length=6)]

    @model_validator(mode="after")
    def _distinct(self) -> MissionPlan:
        if len({q.lower() for q in self.queries}) != len(self.queries):
            raise ValueError("queries must be different from each other")
        return self


class ResearchPlan(_Part):
    """What the planner returns. Size rules are checked by :func:`plan_errors`, so the repair
    call can name every problem at once."""

    missions: Annotated[list[MissionPlan], Field(min_length=1, max_length=6)]

    def for_mission(self, mission: str) -> MissionPlan | None:
        return next((m for m in self.missions if m.mission == mission), None)


def plan_errors(plan: ResearchPlan, size: str) -> list[str]:
    """Rules that depend on the run's size (D4, D5)."""
    errors: list[str] = []
    wanted = SIZE_MISSIONS[size]
    seen = [m.mission for m in plan.missions]
    if len(set(seen)) != len(seen):
        errors.append("each mission may appear only once")
    for m in wanted:
        if m not in seen:
            errors.append(f"mission {m} ({MISSION_NAMES[m]}) is missing")
    for m in seen:
        if m not in wanted:
            errors.append(f"mission {m} is not researched for a size {size} idea; remove it")
    if size == "L":
        for mp in plan.missions:
            if mp.mission in SPLIT_AT_L and len(mp.queries) != 6:
                errors.append(
                    f"mission {mp.mission} needs exactly 6 queries for a size L idea "
                    "(two scouts share them)"
                )
    return errors


# ---- scout extraction output (D2, D6) --------------------------------------------------------
class ExtractedClaim(_Part):
    mission: Mission
    statement: Annotated[str, Field(min_length=10, max_length=600)]
    kind: ClaimKind
    source: Annotated[str, Field(pattern=_SOURCE_KEY)]
    paragraphs: Annotated[list[Annotated[int, Field(ge=1, le=99_999)]],
                          Field(min_length=1, max_length=5)]  # fmt: skip
    #: Copied word for word from the cited paragraphs. Not stripped by the checker.
    quote: Annotated[str, Field(min_length=QUOTE_MIN, max_length=QUOTE_MAX)]


class ExtractedClaims(_Part):
    claims: Annotated[list[ExtractedClaim], Field(max_length=40)]
    #: Numbers (1-based) of the mission questions the sources did not answer.
    unanswered: Annotated[list[Annotated[int, Field(ge=1, le=10)]], Field(max_length=10)] = []
    #: At most 3 new searches for the unanswered questions (D6).
    followup_queries: Annotated[list[Query], Field(max_length=3)] = []


# ---- dedup and contradiction judges (D11, D12) -----------------------------------------------
class PairVerdict(_Part):
    pair: Annotated[int, Field(ge=1, le=100)]
    same: bool


class DedupVerdicts(_Part):
    verdicts: Annotated[list[PairVerdict], Field(max_length=100)]


class ConflictPair(_Part):
    a: Annotated[int, Field(ge=1, le=200)]
    b: Annotated[int, Field(ge=1, le=200)]
    reason: Annotated[str, Field(min_length=3, max_length=300)]


class ConflictList(_Part):
    conflicts: Annotated[list[ConflictPair], Field(max_length=50)]


# ---- stored claims as the API and M5 see them -------------------------------------------------
class ClaimSourceOut(_Part):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=False)

    snapshot_id: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    paragraphs: Annotated[list[Annotated[int, Field(ge=1)]], Field(min_length=1, max_length=5)]
    cited_text: Annotated[str, Field(min_length=1, max_length=QUOTE_MAX)]
    start_char: int | None = None
    end_char: int | None = None
    match_score: Annotated[int, Field(ge=0, le=100)] = 0
    verified: bool = False
    url: Annotated[str, Field(max_length=2048)] = ""
    title: Annotated[str, Field(max_length=500)] = ""
    tier: Tier = "T4"
    published_at: date | None = None


class ClaimOut(_Part):
    id: str
    mission: Mission
    statement: Annotated[str, Field(min_length=1, max_length=600)]
    kind: ClaimKind
    status: ClaimStatus
    confidence: Confidence
    best_tier: Tier
    published_at: date | None = None
    stale: bool = False
    undated: bool = False
    contradicted: bool = False
    unverified_reason: UnverifiedReason | None = None
    merged_count: Annotated[int, Field(ge=0)] = 0
    sources: Annotated[list[ClaimSourceOut], Field(min_length=1, max_length=20)]


# ---- the stage artifact (D18) ----------------------------------------------------------------
class MissionSummary(_Part):
    scout: ScoutId
    missions: Annotated[list[Mission], Field(min_length=1, max_length=2)]
    status: MissionStatus
    rounds: Annotated[int, Field(ge=0, le=2)] = 0
    sources_read: Annotated[int, Field(ge=0)] = 0
    claims: Annotated[int, Field(ge=0)] = 0
    verified: Annotated[int, Field(ge=0)] = 0
    spent_usd: Annotated[str, Field(pattern=r"^\d+(\.\d+)?$", max_length=20)] = "0"
    unanswered: Annotated[list[Question], Field(max_length=10)] = []


class FindingsTotals(_Part):
    claims: Annotated[int, Field(ge=0)] = 0
    verified: Annotated[int, Field(ge=0)] = 0
    unverified: Annotated[int, Field(ge=0)] = 0
    stale: Annotated[int, Field(ge=0)] = 0
    contradicted: Annotated[int, Field(ge=0)] = 0
    merged: Annotated[int, Field(ge=0)] = 0
    contradictions: Annotated[int, Field(ge=0)] = 0
    sources: Annotated[int, Field(ge=0)] = 0


class ResearchFindings(Contract):
    KIND: ClassVar[str] = "research_findings"
    schema_version: Literal["1.0"] = "1.0"
    size: Size
    scouts: Annotated[list[MissionSummary], Field(max_length=8)]
    totals: FindingsTotals
    #: IDs of claims that survived deduplication (merged duplicates are not listed).
    claim_ids: Annotated[list[Annotated[str, Field(max_length=36)]], Field(max_length=2000)]
    #: Present only on artifacts migrated from the M1 placeholder.
    note: Annotated[str, Field(max_length=300)] | None = None


def is_snapshot_id(value: str) -> bool:
    return bool(_HEX64.match(value))


#: Exported to ``docs/schemas/`` with the other data contracts.
RESEARCH_DATA_CONTRACTS: tuple[type[BaseModel], ...] = (
    ResearchPlan,
    ExtractedClaims,
    DedupVerdicts,
    ConflictList,
    ClaimOut,
)

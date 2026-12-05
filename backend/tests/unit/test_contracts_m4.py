"""M4 P0 (AC-P0.1): research contracts accept valid data and refuse everything else."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from forge.contracts.research import (
    SCOUTS,
    SIZE_MISSIONS,
    ClaimOut,
    ExtractedClaims,
    ResearchFindings,
    ResearchPlan,
    is_snapshot_id,
    plan_errors,
)


def _mission(m: str, n: int = 3) -> dict[str, Any]:
    return {
        "mission": m,
        "questions": ["Who competes with this idea?", "What do they charge per month?"],
        "queries": [f"hostel bill split app query {i}" for i in range(n)],
    }


def _plan(size: str) -> ResearchPlan:
    n = 6 if size == "L" else 3
    return ResearchPlan.model_validate(
        {"missions": [_mission(m, n if m in "AC" else 3) for m in SIZE_MISSIONS[size]]}
    )


CLAIM = {
    "mission": "A",
    "statement": "Splitwise offers a free plan with ads.",
    "kind": "pricing",
    "source": "S1",
    "paragraphs": [3],
    "quote": "The free plan is supported by ads and limits",
}


@pytest.mark.parametrize("size", ["S", "M", "L"])
def test_valid_plans_for_each_size(size: str) -> None:
    assert plan_errors(_plan(size), size) == []


def test_plan_refuses_bad_query_counts_and_unknown_missions() -> None:
    for bad in (_mission("A", 2), _mission("A", 7), _mission("G"), _mission("A") | {"x": 1}):
        with pytest.raises(ValidationError):
            ResearchPlan.model_validate({"missions": [bad]})
    dup = _mission("A") | {"queries": ["same query", "Same query", "other query"]}
    with pytest.raises(ValidationError, match="different"):
        ResearchPlan.model_validate({"missions": [dup]})
    with pytest.raises(ValidationError):
        ResearchPlan.model_validate({"missions": [_mission("A") | {"questions": ["Only one?"]}]})


def test_plan_errors_name_size_problems() -> None:
    errors = plan_errors(_plan("M"), "S")
    assert any("mission B is not researched" in e for e in errors)
    small = ResearchPlan.model_validate({"missions": [_mission("A"), _mission("A")]})
    errors = plan_errors(small, "S")
    assert "each mission may appear only once" in errors
    assert any("mission C" in e and "missing" in e for e in errors)
    three = ResearchPlan.model_validate({"missions": [_mission(m) for m in SIZE_MISSIONS["L"]]})
    assert any("exactly 6 queries" in e for e in plan_errors(three, "L"))


def test_scout_table_matches_the_roadmap() -> None:  # AC-M4.8 (contract side)
    assert {k: len(v) for k, v in SCOUTS.items()} == {"S": 3, "M": 5, "L": 8}
    for size, scouts in SCOUTS.items():
        covered = {m for _, ms, _ in scouts for m in ms}
        assert covered == set(SIZE_MISSIONS[size])


def test_extracted_claims_valid_and_refused() -> None:
    ok = ExtractedClaims.model_validate({"claims": [CLAIM], "followup_queries": ["x y z"]})
    assert ok.claims[0].paragraphs == [3]
    for bad in (
        {"quote": "too short"},  # < 20 characters
        {"quote": "q" * 401},
        {"paragraphs": []},
        {"paragraphs": [0]},
        {"source": "a" * 64},  # the hash is not accepted, only the short key
        {"source": "S100"},
        {"kind": "rumour"},
        {"mission": "G"},
        {"extra": True},
    ):
        with pytest.raises(ValidationError):
            ExtractedClaims.model_validate({"claims": [CLAIM | bad]})
    with pytest.raises(ValidationError):
        ExtractedClaims.model_validate({"claims": [], "followup_queries": ["a b c"] * 4})
    with pytest.raises(ValidationError):
        ExtractedClaims.model_validate({"claims": [CLAIM] * 41})


def test_claim_out_and_findings() -> None:
    src = {"snapshot_id": "a" * 64, "paragraphs": [1], "cited_text": "  exact text  "}
    claim = ClaimOut.model_validate(
        {
            "id": "c1",
            "mission": "A",
            "statement": "s",
            "kind": "fact",
            "status": "verified",
            "confidence": "high",
            "best_tier": "T1",
            "sources": [src],
        }
    )
    assert claim.sources[0].cited_text == "  exact text  "  # quotes are never stripped
    for bad in ({"status": "maybe"}, {"confidence": "certain"}, {"sources": []}):
        with pytest.raises(ValidationError):
            ClaimOut.model_validate(claim.model_dump() | bad)
    with pytest.raises(ValidationError):
        ClaimOut.model_validate(claim.model_dump() | {"sources": [src | {"snapshot_id": "nothex"}]})
    f = ResearchFindings.model_validate(
        {"size": "M", "scouts": [], "totals": {"claims": 3}, "claim_ids": ["x"]}
    )
    assert f.schema_version == "1.0" and f.totals.claims == 3
    with pytest.raises(ValidationError):
        ResearchFindings.model_validate({"findings": []})  # the M1 placeholder shape
    assert is_snapshot_id("f" * 64) and not is_snapshot_id("F" * 64)

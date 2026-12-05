"""M2 P0 (AC-P0.1): IdeaBrief and ClarificationSet hold the roadmap fields and enforce caps."""

from typing import Any

import pytest
from pydantic import ValidationError

from forge.contracts.brief import IdeaBrief, Provenance
from forge.contracts.clarification import QUESTION_LIMITS, ClarificationSet
from forge.contracts.registry import STAGE_CONTRACTS
from forge.pipeline.states import RunState
from tests.unit.test_contracts import BRIEF, QUESTION

ROADMAP_FIELDS = {
    "title", "one_liner", "problem", "target_users", "jobs_to_be_done", "core_features",
    "non_goals", "constraints", "success_metrics", "assumptions", "open_questions", "size",
    "size_reason", "source_material", "provenance",
}  # fmt: skip


def _cs(**over: Any) -> dict[str, Any]:
    return {"draft": BRIEF, "size": "S", "size_reason": "small", "questions": [QUESTION], **over}


def test_brief_has_every_roadmap_field() -> None:
    assert set(IdeaBrief.model_fields) >= ROADMAP_FIELDS
    constraints = IdeaBrief.model_validate(BRIEF).constraints
    assert constraints.team_skills == [] and constraints.budget is None


def test_stage_contracts_cover_clarifying_and_briefing() -> None:
    assert STAGE_CONTRACTS[RunState.CLARIFYING] is ClarificationSet
    assert STAGE_CONTRACTS[RunState.BRIEFING] is IdeaBrief


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("title", "x" * 201),
        ("problem", "x" * 4001),
        ("target_users", []),
        ("target_users", ["u"] * 21),
        ("core_features", []),
        ("size", "XL"),
        ("assumptions", ["a"] * 41),
        ("one_liner", ""),
    ],
)
def test_brief_caps(field: str, value: object) -> None:
    with pytest.raises(ValidationError):
        IdeaBrief.model_validate({**BRIEF, field: value})


def test_feature_priority_is_moscow() -> None:
    with pytest.raises(ValidationError):
        IdeaBrief.model_validate({**BRIEF, "core_features": [{"name": "x", "priority": "high"}]})


@pytest.mark.parametrize(
    ("item", "ok"),
    [
        ({"field": "problem", "kind": "stated", "quote": "argue about who paid"}, True),
        ({"field": "problem", "kind": "stated"}, False),
        ({"field": "constraints.budget", "kind": "answered", "question_id": "Q-2"}, True),
        ({"field": "constraints.budget", "kind": "answered"}, False),
        ({"field": "size", "kind": "default"}, False),
        ({"field": "core_features[0].name", "kind": "assumed"}, True),
        ({"field": "Problem; DROP", "kind": "assumed"}, False),
    ],
)
def test_provenance_needs_evidence(item: dict[str, str], ok: bool) -> None:
    if ok:
        Provenance.model_validate(item)
    else:
        with pytest.raises(ValidationError):
            Provenance.model_validate(item)


def test_clarification_question_shape() -> None:
    ClarificationSet.model_validate(_cs())
    for bad in (
        {**QUESTION, "suggestions": ["only one"]},
        {**QUESTION, "suggestions": ["a", "b", "c", "d", "e"]},
        {**QUESTION, "id": "question-1"},
        {k: v for k, v in QUESTION.items() if k != "decision"},
        {k: v for k, v in QUESTION.items() if k != "default"},
    ):
        with pytest.raises(ValidationError):
            ClarificationSet.model_validate(_cs(questions=[bad]))


def test_clarification_ids_unique_and_answers_known() -> None:
    with pytest.raises(ValidationError, match="unique"):
        ClarificationSet.model_validate(_cs(questions=[QUESTION, QUESTION]))
    with pytest.raises(ValidationError, match="unknown questions"):
        ClarificationSet.model_validate(
            _cs(answers=[{"question_id": "Q-9", "source": "text", "value": "x"}])
        )
    ok = ClarificationSet.model_validate(
        _cs(answers=[{"question_id": "Q-1", "source": "default", "value": "Yes"}])
    )
    assert ok.answers[0].source == "default"


def test_clarification_caps() -> None:
    many = [{**QUESTION, "id": f"Q-{i}"} for i in range(16)]
    with pytest.raises(ValidationError):
        ClarificationSet.model_validate(_cs(questions=many))
    with pytest.raises(ValidationError):
        ClarificationSet.model_validate(
            _cs(answers=[{"question_id": "Q-1", "source": "text", "value": "x" * 2001}])
        )


def test_question_limits_match_plan() -> None:  # D8
    assert QUESTION_LIMITS == {"S": (3, 5), "M": (8, 15), "L": (8, 15)}

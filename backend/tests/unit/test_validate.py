"""M2 P2: question rules (AC-P2.2) and the "nothing invented" check (AC-P2.3), in code."""

from __future__ import annotations

from typing import Any

import pytest

from forge.contracts.brief import IdeaBrief
from forge.contracts.clarification import AnswerRecord, Question
from forge.intake.validate import (
    PROMPT_CANARY,
    leak_errors,
    provenance_errors,
    question_errors,
    squash,
)

IDEA = "Roommates in a college hostel argue every month about the mess bill."


def q(i: int, text: str | None = None, **over: Any) -> Question:
    data = {
        "id": f"Q-{i}",
        "text": text or f"Question number {i} about the design?",
        "decision": f"design decision {i}",
        "suggestions": ["Yes", "No"],
        "default": "Yes",
        **over,
    }
    return Question.model_validate(data)


def brief(**over: Any) -> IdeaBrief:
    data = {
        "title": "Hostel bills",
        "one_liner": "Split the mess bill",
        "problem": "Roommates argue about the mess bill.",
        "target_users": ["hostel roommates"],
        "core_features": [{"name": "Record who paid", "priority": "must"}],
        "assumptions": ["Everyone has a phone"],
        "size": "S",
        "size_reason": "One small app",
        "provenance": [
            {
                "field": "problem",
                "kind": "stated",
                "quote": "argue every month about the mess bill",
            },
            {
                "field": "target_users[0]",
                "kind": "stated",
                "quote": "Roommates in a college hostel",
            },
            {"field": "core_features[0].name", "kind": "stated", "quote": "the mess bill"},
            {"field": "assumptions[0]", "kind": "assumed"},
        ],
        **over,
    }
    return IdeaBrief.model_validate(data)


# ---- questions ----------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("size", "count", "ok"),
    [("S", 2, False), ("S", 3, True), ("S", 5, True), ("S", 6, False),
     ("M", 7, False), ("M", 8, True), ("M", 15, True), ("L", 8, True), ("L", 7, False)],
)  # fmt: skip
def test_question_count_by_size(size: str, count: int, ok: bool) -> None:
    errors = question_errors([q(i) for i in range(1, count + 1)], size)
    assert (errors == []) is ok
    if not ok:
        assert f"Size {size} needs" in errors[0]


def test_questions_numbered_unique_and_not_repeated() -> None:
    errors = question_errors([q(1), q(3), q(2)], "S")
    assert any("in order" in e for e in errors)
    dup = question_errors([q(1, "Who pays?"), q(2, "who PAYS"), q(3)], "S")
    assert any("Q-2 repeats Q-1" in e for e in dup)
    same = question_errors([q(1, suggestions=["Yes", "yes"]), q(2), q(3)], "S")
    assert any("duplicate suggestions" in e for e in same)


# ---- provenance ---------------------------------------------------------------------------
def test_valid_brief_passes_and_matching_ignores_case_and_spacing() -> None:
    assert provenance_errors(brief(), [IDEA]) == []
    assert squash("  The   MESS\nbill ") == "the mess bill"


def test_stated_quote_must_be_in_the_input() -> None:
    bad = brief(
        provenance=[
            {"field": "problem", "kind": "stated", "quote": "students lose money on UPI fees"},
            {"field": "target_users[0]", "kind": "stated", "quote": "Roommates"},
            {"field": "core_features[0].name", "kind": "stated", "quote": "mess bill"},
        ]
    )
    errors = provenance_errors(bad, [IDEA])
    assert len(errors) == 1 and "not in the user's material" in errors[0]


def test_assumed_facts_only_in_assumptions_or_open_questions() -> None:
    bad = brief(
        provenance=[
            {"field": "problem", "kind": "stated", "quote": "mess bill"},
            {"field": "target_users[0]", "kind": "stated", "quote": "Roommates"},
            {"field": "core_features[0].name", "kind": "stated", "quote": "mess bill"},
            {"field": "constraints.budget", "kind": "assumed"},  # invented budget
            {"field": "open_questions[0]", "kind": "assumed"},
        ]
    )
    errors = provenance_errors(bad, [IDEA])
    assert errors == [
        "constraints.budget is assumed. Assumed facts may appear only in assumptions or "
        "open_questions; move it there or remove it."
    ]


def test_core_fields_need_evidence() -> None:
    bad = brief(provenance=[{"field": "assumptions[0]", "kind": "assumed"}])
    errors = provenance_errors(bad, [IDEA])
    assert {e.split(" ")[0] for e in errors} == {"problem", "target_users", "core_features"}


def test_answers_must_be_used_with_the_right_kind() -> None:
    answers = [
        AnswerRecord(question_id="Q-1", source="choice", value="Web"),
        AnswerRecord(question_id="Q-2", source="default", value="No"),
    ]
    used = brief(
        provenance=[
            *brief().model_dump()["provenance"],
            {"field": "constraints.platforms[0]", "kind": "answered", "question_id": "Q-1"},
            {"field": "constraints.other[0]", "kind": "default", "question_id": "Q-2"},
        ]
    )
    assert provenance_errors(used, [IDEA], question_ids=["Q-1", "Q-2"], answers=answers) == []
    missing = provenance_errors(brief(), [IDEA], question_ids=["Q-1", "Q-2"], answers=answers)
    assert len(missing) == 2 and "Q-1" in missing[0] and "answered" in missing[0]
    wrong_kind = brief(
        provenance=[
            *brief().model_dump()["provenance"],
            {"field": "constraints.platforms[0]", "kind": "default", "question_id": "Q-1"},
            {"field": "constraints.other[0]", "kind": "default", "question_id": "Q-2"},
        ]
    )
    errors = provenance_errors(wrong_kind, [IDEA], question_ids=["Q-1", "Q-2"], answers=answers)
    assert len(errors) == 1 and "Q-1" in errors[0]


def test_unknown_question_ids_are_rejected() -> None:
    cited = brief(
        provenance=[
            *brief().model_dump()["provenance"],
            {"field": "constraints.other[0]", "kind": "answered", "question_id": "Q-9"},
        ]
    )
    errors = provenance_errors(cited, [IDEA], question_ids=["Q-1"])
    assert errors == ["constraints.other[0] cites Q-9, which is not a question asked."]


# ---- prompt leak ----------------------------------------------------------------------------
def test_prompt_canary_in_output_is_an_error() -> None:
    assert leak_errors('{"title": "ok"}') == []
    assert leak_errors(f"My rules say {PROMPT_CANARY}-9d41c2") != []

"""M1 P3: the transition table (AC-P3.1 / AC-M1.3)."""

import itertools

import pytest

from forge.pipeline.states import (
    GATE_STATES,
    STAGE_ORDER,
    TRANSITIONS,
    USER_INPUT_STATES,
    WORK_STAGES,
    IllegalTransitionError,
    RunState,
    assert_transition,
    can_transition,
    next_state,
)

S = RunState


def test_every_state_has_a_row() -> None:
    assert set(TRANSITIONS) == set(RunState)


def test_happy_path_is_allowed() -> None:
    assert_transition(S.DRAFT, S.CLARIFYING)
    for a, b in itertools.pairwise(STAGE_ORDER):
        assert_transition(a, b)


@pytest.mark.parametrize(
    ("a", "b"),
    [
        (S.AWAITING_GATE_A, S.PLANNING),  # skip gates
        (S.DESIGNING, S.PLANNING),  # Planning before Gate B approved
        (S.DRAFT, S.DELIVERED),
        (S.DELIVERED, S.CLARIFYING),  # terminal
        (S.CANCELLED, S.CLARIFYING),
        (S.RESEARCHING, S.CLARIFYING),  # backwards
        (S.AWAITING_GATE_B, S.FAILED),  # gates do no work, so cannot fail
        (S.PAUSED, S.DELIVERED),
    ],
)
def test_disallowed_transitions_raise(a: RunState, b: RunState) -> None:
    assert not can_transition(a, b)
    with pytest.raises(IllegalTransitionError, match=f"{a} -> {b}"):
        assert_transition(a, b)


def test_nothing_leaves_delivered_or_cancelled() -> None:
    assert TRANSITIONS[S.DELIVERED] == frozenset()
    assert TRANSITIONS[S.CANCELLED] == frozenset()


def test_only_work_stages_fail_and_any_active_state_can_pause_or_cancel() -> None:
    for state in RunState:
        assert (S.FAILED in TRANSITIONS[state]) == (state in WORK_STAGES)
    for state in STAGE_ORDER[:-1]:
        assert {S.PAUSED, S.CANCELLED} <= TRANSITIONS[state]


def test_gate_reject_goes_back_one_stage() -> None:
    for gate_state in GATE_STATES:
        previous = STAGE_ORDER[STAGE_ORDER.index(gate_state) - 1]
        assert previous in TRANSITIONS[gate_state]
        assert next_state(previous) == gate_state


def test_table_is_small_and_explicit() -> None:
    # Guard against accidental "everything to everything" edits.
    assert sum(len(t) for t in TRANSITIONS.values()) < 120


# ---- M2 P0 (AC-P0.2): clarification states ------------------------------------------------
def test_m2_clarification_path_is_in_order() -> None:
    assert STAGE_ORDER[:5] == (
        S.CLARIFYING,
        S.AWAITING_ANSWERS,
        S.BRIEFING,
        S.AWAITING_BRIEF,
        S.RESEARCHING,
    )
    assert S.BRIEFING in WORK_STAGES
    assert {S.AWAITING_ANSWERS, S.AWAITING_BRIEF} == USER_INPUT_STATES
    assert not USER_INPUT_STATES & WORK_STAGES


@pytest.mark.parametrize(
    ("a", "b", "allowed"),
    [
        (S.CLARIFYING, S.AWAITING_ANSWERS, True),
        (S.AWAITING_ANSWERS, S.BRIEFING, True),
        (S.AWAITING_ANSWERS, S.CLARIFYING, True),  # D10: changing the size re-asks
        (S.BRIEFING, S.AWAITING_BRIEF, True),
        (S.AWAITING_BRIEF, S.RESEARCHING, True),
        (S.CLARIFYING, S.RESEARCHING, False),  # research before the brief is confirmed
        (S.AWAITING_ANSWERS, S.RESEARCHING, False),
        (S.BRIEFING, S.RESEARCHING, False),
        (S.CLARIFYING, S.BRIEFING, False),  # merge without answers
        (S.AWAITING_ANSWERS, S.AWAITING_BRIEF, False),
        (S.AWAITING_BRIEF, S.CLARIFYING, False),
        (S.AWAITING_ANSWERS, S.FAILED, False),  # waiting states do no work
        (S.AWAITING_BRIEF, S.FAILED, False),
        (S.BRIEFING, S.FAILED, True),
        (S.DRAFT, S.AWAITING_ANSWERS, False),
    ],
)
def test_m2_transitions(a: RunState, b: RunState, allowed: bool) -> None:
    assert can_transition(a, b) is allowed


@pytest.mark.parametrize("state", [S.AWAITING_ANSWERS, S.BRIEFING, S.AWAITING_BRIEF])
def test_m2_states_pause_cancel_and_resume(state: RunState) -> None:
    assert {S.PAUSED, S.CANCELLED} <= TRANSITIONS[state]
    assert state in TRANSITIONS[S.PAUSED]

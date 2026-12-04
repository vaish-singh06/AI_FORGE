"""M1 P3: the transition table (AC-P3.1 / AC-M1.3)."""

import itertools

import pytest

from forge.pipeline.states import (
    GATE_STATES,
    STAGE_ORDER,
    TRANSITIONS,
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

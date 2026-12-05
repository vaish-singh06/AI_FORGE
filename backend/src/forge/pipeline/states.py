"""Run states and the single table of allowed transitions.

Every state change in FORGE goes through ``assert_transition``. Anything not listed in
``TRANSITIONS`` raises ``IllegalTransitionError`` — there is no other way to move a run.
"""

from __future__ import annotations

from enum import StrEnum


class RunState(StrEnum):
    DRAFT = "Draft"
    CLARIFYING = "Clarifying"
    AWAITING_ANSWERS = "AwaitingAnswers"
    BRIEFING = "Briefing"
    AWAITING_BRIEF = "AwaitingBrief"
    RESEARCHING = "Researching"
    SYNTHESISING = "Synthesising"
    AWAITING_GATE_A = "AwaitingGateA"
    DESIGNING = "Designing"
    AWAITING_GATE_B = "AwaitingGateB"
    DOCUMENTING = "Documenting"
    PLANNING = "Planning"
    PROVISIONING = "Provisioning"
    AWAITING_GATE_C = "AwaitingGateC"
    EXPORTING = "Exporting"
    DELIVERED = "Delivered"
    PAUSED = "Paused"
    FAILED = "Failed"
    CANCELLED = "Cancelled"


class Gate(StrEnum):
    A = "A"
    B = "B"
    C = "C"


#: Stages that do work (a worker job runs them), in pipeline order, with the gate
#: (if any) that follows the stage.
STAGE_ORDER: tuple[RunState, ...] = (
    RunState.CLARIFYING,
    RunState.AWAITING_ANSWERS,
    RunState.BRIEFING,
    RunState.AWAITING_BRIEF,
    RunState.RESEARCHING,
    RunState.SYNTHESISING,
    RunState.AWAITING_GATE_A,
    RunState.DESIGNING,
    RunState.AWAITING_GATE_B,
    RunState.DOCUMENTING,
    RunState.PLANNING,
    RunState.PROVISIONING,
    RunState.AWAITING_GATE_C,
    RunState.EXPORTING,
    RunState.DELIVERED,
)

WORK_STAGES: frozenset[RunState] = frozenset(
    {
        RunState.CLARIFYING,
        RunState.BRIEFING,
        RunState.RESEARCHING,
        RunState.SYNTHESISING,
        RunState.DESIGNING,
        RunState.DOCUMENTING,
        RunState.PLANNING,
        RunState.PROVISIONING,
        RunState.EXPORTING,
    }
)

GATE_STATES: dict[RunState, Gate] = {
    RunState.AWAITING_GATE_A: Gate.A,
    RunState.AWAITING_GATE_B: Gate.B,
    RunState.AWAITING_GATE_C: Gate.C,
}

#: States where the run waits for the user's own input (M2, ADR-013). Like gates, the run
#: leaves them only through a dedicated user action (submit answers, confirm the brief).
USER_INPUT_STATES: frozenset[RunState] = frozenset(
    {RunState.AWAITING_ANSWERS, RunState.AWAITING_BRIEF}
)

#: Where a rejected gate sends the run back to (the stage that produced the gated artifact).
GATE_REJECT_TARGET: dict[Gate, RunState] = {
    Gate.A: RunState.SYNTHESISING,
    Gate.B: RunState.DESIGNING,
    Gate.C: RunState.PROVISIONING,
}

TERMINAL_STATES: frozenset[RunState] = frozenset(
    {RunState.DELIVERED, RunState.CANCELLED, RunState.FAILED}
)
ACTIVE_STATES: frozenset[RunState] = frozenset(STAGE_ORDER) - {RunState.DELIVERED}


def next_state(state: RunState) -> RunState:
    """The state that follows ``state`` on the happy path."""
    index = STAGE_ORDER.index(state)
    return STAGE_ORDER[index + 1]


def _build_transitions() -> dict[RunState, frozenset[RunState]]:
    table: dict[RunState, set[RunState]] = {s: set() for s in RunState}
    table[RunState.DRAFT] = {RunState.CLARIFYING, RunState.CANCELLED}
    for state in STAGE_ORDER[:-1]:
        table[state].add(next_state(state))
    for state in ACTIVE_STATES:
        table[state] |= {RunState.PAUSED, RunState.CANCELLED}
    for state in WORK_STAGES:
        table[state].add(RunState.FAILED)
    for gate_state, gate in GATE_STATES.items():
        table[gate_state].add(GATE_REJECT_TARGET[gate])
    # Changing the proposed size re-runs only the question step (D10).
    table[RunState.AWAITING_ANSWERS].add(RunState.CLARIFYING)
    # Resume goes back to the state the run was paused in; retry goes back to the
    # stage that failed. Both are validated against the remembered state by the service.
    table[RunState.PAUSED] = set(ACTIVE_STATES) | {RunState.CANCELLED}
    table[RunState.FAILED] = set(WORK_STAGES) | {RunState.CANCELLED}
    return {state: frozenset(targets) for state, targets in table.items()}


TRANSITIONS: dict[RunState, frozenset[RunState]] = _build_transitions()


class IllegalTransitionError(ValueError):
    def __init__(self, current: RunState, target: RunState) -> None:
        super().__init__(f"illegal transition {current} -> {target}")
        self.current = current
        self.target = target


def can_transition(current: RunState, target: RunState) -> bool:
    return target in TRANSITIONS[current]


def assert_transition(current: RunState, target: RunState) -> None:
    if not can_transition(current, target):
        raise IllegalTransitionError(current, target)

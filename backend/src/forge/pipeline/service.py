"""Run operations. Every function runs inside the caller's transaction and locks the run row.

The rule that makes restarts safe: ``complete_stage`` writes the artifact version, marks the
job done, records the event, moves the state and enqueues the next job **in one transaction**.
Either all of it is committed or none of it is.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from forge.contracts.registry import STAGE_CONTRACTS
from forge.models import Artifact, ArtifactVersion, GateDecision, Job, Project, Run, User
from forge.pipeline.events import emit
from forge.pipeline.states import (
    ACTIVE_STATES,
    GATE_REJECT_TARGET,
    GATE_STATES,
    WORK_STAGES,
    Gate,
    RunState,
    assert_transition,
    next_state,
)

ACTIVE_JOB_STATUSES = ("queued", "running")


class RunOperationError(Exception):
    """An operation that is not allowed in the run's current state (maps to HTTP 409)."""


class GateDecisionRequiredError(RunOperationError):
    pass


class StaleStageError(RunOperationError):
    """A worker tried to finish a stage the run has already left (cancelled, paused, retried)."""


def utcnow() -> datetime:
    return datetime.now(UTC)


async def lock_run(db: AsyncSession, run_id: uuid.UUID) -> Run:
    run = await db.get(Run, run_id, with_for_update=True, populate_existing=True)
    if run is None:
        raise RunOperationError(f"run {run_id} not found")
    return run


async def _transition(
    db: AsyncSession,
    run: Run,
    target: RunState,
    *,
    decision: GateDecision | None = None,
) -> None:
    current = RunState(run.state)
    assert_transition(current, target)
    leaving_gate = current in GATE_STATES and target not in {RunState.PAUSED, RunState.CANCELLED}
    if leaving_gate and (decision is None or decision.gate != GATE_STATES[current].value):
        raise GateDecisionRequiredError(f"{current} needs a gate decision before moving on")
    run.state = target.value
    run.version += 1


async def _enqueue(db: AsyncSession, run: Run, stage: RunState) -> Job:
    job = Job(run_id=run.id, stage=stage.value)
    db.add(job)
    await db.flush()
    return job


async def _cancel_active_jobs(db: AsyncSession, run_id: uuid.UUID) -> None:
    await db.execute(
        update(Job)
        .where(Job.run_id == run_id, Job.status.in_(ACTIVE_JOB_STATUSES))
        .values(status="cancelled", locked_at=None, locked_by=None)
    )


async def _enter(db: AsyncSession, run: Run, state: RunState) -> None:
    """Side effects of arriving in ``state``."""
    if state in WORK_STAGES:
        await _enqueue(db, run, state)
    elif state in GATE_STATES:
        await emit(
            db,
            run.id,
            "gate_waiting",
            stage=state.value,
            message=f"Waiting for Gate {GATE_STATES[state]}",
        )
    elif state is RunState.DELIVERED:
        run.finished_at = utcnow()
        await emit(db, run.id, "delivered", message="Run delivered")


# ---- lifecycle ---------------------------------------------------------------------------
async def create_run(db: AsyncSession, project: Project, cost_cap_usd: Decimal) -> Run:
    run = Run(project_id=project.id, cost_cap_usd=cost_cap_usd, state=RunState.DRAFT.value)
    db.add(run)
    await db.flush()
    await emit(db, run.id, "run_created", message="Run created")
    return run


async def start_run(db: AsyncSession, run_id: uuid.UUID) -> Run:
    run = await lock_run(db, run_id)
    await _transition(db, run, RunState.CLARIFYING)
    run.started_at = utcnow()
    await _enter(db, run, RunState.CLARIFYING)
    return run


def _content_hash(content: dict[str, Any]) -> str:
    canonical = json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


async def complete_stage(
    db: AsyncSession, run_id: uuid.UUID, stage: RunState, job_id: uuid.UUID, content: dict[str, Any]
) -> ArtifactVersion:
    """Checkpoint: artifact + job done + event + next state + next job, atomically."""
    run = await lock_run(db, run_id)
    job = await db.get(Job, job_id, with_for_update=True, populate_existing=True)
    if run.state != stage.value or job is None or job.status != "running":
        raise StaleStageError(f"run is {run.state}, not {stage}; output discarded")

    contract = STAGE_CONTRACTS[stage]
    parsed = contract.model_validate(content)  # raises before anything is written
    data = parsed.model_dump(mode="json")

    artifact = await db.scalar(
        select(Artifact)
        .where(Artifact.run_id == run.id, Artifact.kind == contract.KIND)
        .with_for_update()
    )
    if artifact is None:
        artifact = Artifact(run_id=run.id, kind=contract.KIND, latest_version=0)
        db.add(artifact)
        await db.flush()
    artifact.latest_version += 1
    version = ArtifactVersion(
        artifact_id=artifact.id,
        version=artifact.latest_version,
        schema_version=data["schema_version"],
        content=data,
        content_sha256=_content_hash(data),
    )
    db.add(version)

    job.status = "succeeded"
    job.locked_at = None
    await emit(
        db,
        run.id,
        "stage_completed",
        stage=stage.value,
        message=f"{stage.value} finished",
        data={"artifact": contract.KIND, "version": artifact.latest_version},
    )
    target = next_state(stage)
    await _transition(db, run, target)
    await _enter(db, run, target)
    await db.flush()
    return version


async def decide_gate(
    db: AsyncSession, run_id: uuid.UUID, gate: Gate, decision: str, comment: str, user: User | None
) -> Run:
    run = await lock_run(db, run_id)
    current = RunState(run.state)
    if GATE_STATES.get(current) != gate:
        raise RunOperationError(f"run is {run.state}, not waiting for Gate {gate}")
    row = GateDecision(
        run_id=run.id,
        gate=gate.value,
        decision=decision,
        comment=comment,
        decided_by=user.id if user else None,
    )
    db.add(row)
    await db.flush()
    target = next_state(current) if decision == "approve" else GATE_REJECT_TARGET[gate]
    await emit(
        db,
        run.id,
        "gate_decided",
        stage=current.value,
        message=f"Gate {gate} {'approved' if decision == 'approve' else 'rejected'}",
        data={"gate": gate.value, "decision": decision},
    )
    await _transition(db, run, target, decision=row)
    await _enter(db, run, target)
    return run


async def pause(db: AsyncSession, run_id: uuid.UUID, reason: str, message: str = "") -> Run:
    run = await lock_run(db, run_id)
    current = RunState(run.state)
    if current not in ACTIVE_STATES:
        raise RunOperationError(f"cannot pause a run that is {run.state}")
    await _transition(db, run, RunState.PAUSED)
    run.resume_state = current.value
    run.paused_reason = reason
    await _cancel_active_jobs(db, run.id)
    await emit(
        db,
        run.id,
        "paused",
        stage=current.value,
        message=message or f"Paused ({reason})",
        data={"reason": reason},
    )
    return run


async def resume(db: AsyncSession, run_id: uuid.UUID, new_cap_usd: Decimal | None = None) -> Run:
    run = await lock_run(db, run_id)
    if run.state != RunState.PAUSED.value or run.resume_state is None:
        raise RunOperationError(f"cannot resume a run that is {run.state}")
    if new_cap_usd is not None:
        run.cost_cap_usd = new_cap_usd
    if run.paused_reason == "budget" and run.cost_usd >= run.cost_cap_usd:
        raise RunOperationError("raise the cost cap above the amount already spent to resume")
    target = RunState(run.resume_state)
    assert_transition(RunState.PAUSED, target)
    run.state = target.value
    run.version += 1
    run.resume_state = None
    run.paused_reason = None
    await emit(db, run.id, "resumed", stage=target.value, message=f"Resumed at {target.value}")
    await _enter(db, run, target)
    return run


async def cancel(db: AsyncSession, run_id: uuid.UUID) -> Run:
    run = await lock_run(db, run_id)
    await _transition(db, run, RunState.CANCELLED)
    run.finished_at = utcnow()
    await _cancel_active_jobs(db, run.id)
    await emit(db, run.id, "cancelled", message="Run cancelled")
    return run


async def fail(db: AsyncSession, run_id: uuid.UUID, stage: RunState, error: str) -> Run:
    run = await lock_run(db, run_id)
    if run.state != stage.value:
        raise StaleStageError(f"run is {run.state}, not {stage}")
    await _transition(db, run, RunState.FAILED)
    run.resume_state = stage.value
    run.failed_reason = error[:2000]
    await emit(
        db, run.id, "failed", stage=stage.value, message=f"{stage.value} failed: {error[:300]}"
    )
    return run


async def retry(db: AsyncSession, run_id: uuid.UUID) -> Run:
    run = await lock_run(db, run_id)
    if run.state != RunState.FAILED.value or run.resume_state is None:
        raise RunOperationError(f"cannot retry a run that is {run.state}")
    target = RunState(run.resume_state)
    assert_transition(RunState.FAILED, target)
    run.state = target.value
    run.version += 1
    run.resume_state = None
    run.failed_reason = None
    await emit(db, run.id, "retrying", stage=target.value, message=f"Retrying {target.value}")
    await _enter(db, run, target)
    return run

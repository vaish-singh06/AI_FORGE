"""The user's side of Clarifying and Briefing (M2 P3, ADR-013): answers, size, brief edits, idle.

Every change is a new artifact version (old versions are never edited) and counts as user
activity for the idle pause (D11). Callers hold the transaction; functions lock the run row.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from forge.contracts.brief import IdeaBrief
from forge.contracts.clarification import ClarificationSet
from forge.models import Artifact, ArtifactVersion, Run
from forge.pipeline import service
from forge.pipeline.events import emit
from forge.pipeline.service import (
    RunOperationError,
    _add_version,
    _content_hash,
    _enter,
    _latest_version,
    _transition,
    lock_run,
    utcnow,
)
from forge.pipeline.states import RunState

#: States in which the brief can no longer be edited: it does not exist yet, or the run ended.
_NO_BRIEF_EDIT = frozenset(
    {
        RunState.DRAFT,
        RunState.CLARIFYING,
        RunState.AWAITING_ANSWERS,
        RunState.BRIEFING,
        RunState.CANCELLED,
    }
)
IDLE_AFTER = timedelta(minutes=30)


def _require(run: Run, state: RunState, doing: str) -> None:
    if run.state != state.value:
        raise RunOperationError(f"run is {run.state}; {doing} needs {state.value}")


# ---- answers ------------------------------------------------------------------------------
def _resolve(
    questions: list[dict[str, Any]], answers: Sequence[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Turn API answers into AnswerRecords: ``default`` takes the question's default value."""
    by_id = {q["id"]: q for q in questions}
    out: dict[str, dict[str, Any]] = {}
    for a in answers:
        q = by_id.get(a["question_id"])
        if q is None:
            raise RunOperationError(f"{a['question_id']} is not one of the questions")
        if a["question_id"] in out:
            raise RunOperationError(f"{a['question_id']} is answered twice")
        if a["source"] == "default":
            value = q["default"]
        else:
            value = (a.get("value") or "").strip()
            if not value:
                raise RunOperationError(f"{a['question_id']}: an answer cannot be empty")
        out[a["question_id"]] = {"question_id": q["id"], "source": a["source"], "value": value}
    return list(out.values())


async def save_answers(
    db: AsyncSession, run_id: uuid.UUID, answers: Sequence[dict[str, Any]]
) -> ArtifactVersion:
    """Autosave: merge these answers into the saved ones. A new version only if they changed."""
    run = await lock_run(db, run_id)
    _require(run, RunState.AWAITING_ANSWERS, "saving answers")
    current = await _latest_version(db, run.id, ClarificationSet.KIND)
    questions = current.content["questions"]
    merged = {a["question_id"]: a for a in current.content.get("answers", [])}
    merged.update({a["question_id"]: a for a in _resolve(questions, answers)})
    order = [q["id"] for q in questions]
    new_answers = [merged[qid] for qid in order if qid in merged]
    run.last_user_activity_at = utcnow()
    content = {**current.content, "answers": new_answers}
    if _content_hash(ClarificationSet.model_validate(content).model_dump(mode="json")) == (
        current.content_sha256
    ):
        return current
    return await _add_version(db, run.id, ClarificationSet, content)


async def submit(
    db: AsyncSession,
    run_id: uuid.UUID,
    answers: Sequence[dict[str, Any]],
    *,
    skip_rest: bool,
    confirm: bool = False,
) -> Run:
    """Save any last answers, fill the rest with defaults if asked, then merge (Briefing).

    ``confirm``: accept the brief as soon as it is built ("Skip all, use defaults", AC-M2.8).
    """
    version = await save_answers(db, run_id, answers) if answers else None
    if version is None:
        run = await lock_run(db, run_id)
        _require(run, RunState.AWAITING_ANSWERS, "submitting answers")
        version = await _latest_version(db, run_id, ClarificationSet.KIND)
    saved = {a["question_id"]: a for a in version.content.get("answers", [])}
    missing = [q for q in version.content["questions"] if q["id"] not in saved]
    if missing and not skip_rest:
        ids = ", ".join(q["id"] for q in missing)
        raise RunOperationError(f"unanswered: {ids}. Answer them or skip the rest (defaults).")
    full = [
        saved.get(q["id"]) or {"question_id": q["id"], "source": "default", "value": q["default"]}
        for q in version.content["questions"]
    ]
    return await service.submit_answers(db, run_id, full, confirm=confirm)


async def override_size(db: AsyncSession, run_id: uuid.UUID, size: str) -> Run:
    """D10: the user sets the size; only the question step re-runs (the draft is kept)."""
    run = await lock_run(db, run_id)
    _require(run, RunState.AWAITING_ANSWERS, "changing the size")
    current = await _latest_version(db, run.id, ClarificationSet.KIND)
    if current.content["size"] == size:
        raise RunOperationError(f"the size is already {size}")
    run.size_override = size
    run.last_user_activity_at = utcnow()
    await emit(
        db,
        run.id,
        "size_changed",
        stage=RunState.AWAITING_ANSWERS.value,
        message=f"Size set to {size}; asking new questions",
        data={"from": current.content["size"], "to": size},
    )
    await _transition(db, run, RunState.CLARIFYING, user_action=True)
    await _enter(db, run, RunState.CLARIFYING)
    return run


# ---- brief --------------------------------------------------------------------------------
async def brief_versions(db: AsyncSession, run_id: uuid.UUID) -> list[ArtifactVersion]:
    rows = await db.scalars(
        select(ArtifactVersion)
        .join(Artifact, Artifact.id == ArtifactVersion.artifact_id)
        .where(Artifact.run_id == run_id, Artifact.kind == IdeaBrief.KIND)
        .order_by(ArtifactVersion.version)
    )
    return list(rows)


async def edit_brief(
    db: AsyncSession, run_id: uuid.UUID, content: dict[str, Any]
) -> ArtifactVersion:
    """Save the user's edited brief as a new version (AC-M2.7). Old versions stay.

    The user may edit any field except ``source_material``, which FORGE keeps.
    """
    run = await lock_run(db, run_id)
    state = RunState(run.state)
    if state in _NO_BRIEF_EDIT:
        raise RunOperationError(f"run is {run.state}; the brief cannot be edited now")
    current = await _latest_version(db, run.id, IdeaBrief.KIND)
    content = {**content, "source_material": current.content.get("source_material", [])}
    version = await _add_version(db, run.id, IdeaBrief, content)
    run.last_user_activity_at = utcnow()
    await emit(
        db,
        run.id,
        "brief_edited",
        stage=state.value,
        message=f"Idea brief v{version.version} saved",
        data={"version": version.version},
    )
    return version


# ---- idle pause (D11) ---------------------------------------------------------------------
async def sweep_idle(
    db: AsyncSession, *, now: datetime | None = None, idle_after: timedelta = IDLE_AFTER
) -> list[uuid.UUID]:
    """Pause runs that have waited for the user longer than ``idle_after``."""
    cutoff = (now or utcnow()) - idle_after
    ids = list(
        await db.scalars(
            select(Run.id).where(
                Run.state.in_([RunState.AWAITING_ANSWERS.value, RunState.AWAITING_BRIEF.value]),
                Run.last_user_activity_at < cutoff,
            )
        )
    )
    paused = []
    for run_id in ids:
        run = await lock_run(db, run_id)  # re-check under the lock: the user may just have acted
        if run.state in (RunState.AWAITING_ANSWERS.value, RunState.AWAITING_BRIEF.value) and (
            run.last_user_activity_at is not None and run.last_user_activity_at < cutoff
        ):
            await service.pause(db, run_id, "idle", "Paused after 30 minutes without activity")
            paused.append(run_id)
    return paused

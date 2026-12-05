"""Questions, answers, size and the idea brief (M2 P3, ADR-013).

Every route is owner-only (404 for anyone else), CSRF-protected when it changes data, and
checked against the run state (409 in the wrong state). Bodies are typed and capped: answers are
at most 2,000 characters each, and a brief must pass the IdeaBrief contract (422 otherwise).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, status
from fastapi.exceptions import RequestValidationError
from pydantic import Field, ValidationError, model_validator

from forge.api.deps import DB
from forge.api.schemas import RequestModel, ResponseModel
from forge.api.v1.runs import RunOut, run_out
from forge.auth.deps import CSRFProtected, CurrentUser, owned_run
from forge.contracts.brief import IdeaBrief
from forge.contracts.clarification import AnswerRecord, ClarificationSet, Question
from forge.pipeline import clarify, service
from forge.pipeline.states import IllegalTransitionError

router = APIRouter(prefix="/runs", tags=["clarify"])
_ERRORS: dict[int | str, dict[str, Any]] = {404: {}, 409: {}, 422: {}}


def _conflict(exc: Exception) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, str(exc))


def _invalid(exc: ValidationError) -> RequestValidationError:
    """Same 422 shape as any request validation error (locations and messages, no values)."""
    return RequestValidationError(
        [{**e, "loc": ("body", "brief", *e["loc"])} for e in exc.errors()[:20]]
    )


# ---- schemas ------------------------------------------------------------------------------
class AnswerIn(RequestModel):
    question_id: Annotated[str, Field(pattern=r"^Q-\d{1,2}$")]
    #: ``choice`` (a suggestion), ``text`` (free text) or ``default`` (use the default).
    source: Literal["choice", "text", "default"]
    value: Annotated[str | None, Field(max_length=2000)] = None

    @model_validator(mode="after")
    def _value_needed(self) -> AnswerIn:
        if self.source != "default" and not (self.value or "").strip():
            raise ValueError("value is required unless source is default")
        return self


class AnswersIn(RequestModel):
    answers: Annotated[list[AnswerIn], Field(max_length=15)]


class SubmitIn(RequestModel):
    answers: Annotated[list[AnswerIn], Field(default_factory=list, max_length=15)]
    #: Unanswered questions take their defaults (AC-M2.8).
    skip_rest: bool = False
    #: Accept the brief as soon as it is built: "Skip all, use defaults" in one click (AC-M2.8).
    #: The brief can still be viewed and edited later (an edit makes a new version).
    confirm: bool = False


class SizeIn(RequestModel):
    size: Literal["S", "M", "L"]


class BriefIn(RequestModel):
    brief: dict[str, Any]


class ClarificationOut(ResponseModel):
    version: int
    size: str
    size_reason: str
    size_overridden: bool
    draft: IdeaBrief
    questions: list[Question]
    answers: list[AnswerRecord]
    answered: int
    total: int


class BriefVersionOut(ResponseModel):
    version: int
    created_at: datetime


class BriefOut(ResponseModel):
    version: int
    brief: IdeaBrief
    versions: list[BriefVersionOut]


async def _clarification_out(db: DB, run_id: uuid.UUID, overridden: bool) -> ClarificationOut:
    try:
        version = await service._latest_version(db, run_id, ClarificationSet.KIND)
    except service.RunOperationError as exc:
        raise _conflict(exc) from exc
    cs = ClarificationSet.model_validate(version.content)
    return ClarificationOut(
        version=version.version,
        size=cs.size,
        size_reason=cs.size_reason,
        size_overridden=overridden,
        draft=cs.draft,
        questions=cs.questions,
        answers=cs.answers,
        answered=len(cs.answers),
        total=len(cs.questions),
    )


async def _brief_out(db: DB, run_id: uuid.UUID) -> BriefOut:
    versions = await clarify.brief_versions(db, run_id)
    if not versions:
        raise HTTPException(status.HTTP_409_CONFLICT, "The idea brief is not ready yet.")
    latest = versions[-1]
    return BriefOut(
        version=latest.version,
        brief=IdeaBrief.model_validate(latest.content),
        versions=[BriefVersionOut(version=v.version, created_at=v.created_at) for v in versions],
    )


# ---- questions and answers ----------------------------------------------------------------
@router.get(
    "/{run_id}/clarification",
    response_model=ClarificationOut,
    responses=_ERRORS,
    operation_id="getClarification",
)
async def get_clarification(run_id: uuid.UUID, db: DB, user: CurrentUser) -> ClarificationOut:
    run = await owned_run(db, run_id, user)
    return await _clarification_out(db, run_id, run.size_override is not None)


@router.put(
    "/{run_id}/answers",
    response_model=ClarificationOut,
    dependencies=[CSRFProtected],
    responses=_ERRORS,
    operation_id="saveAnswers",
)
async def save_answers(
    run_id: uuid.UUID, body: AnswersIn, db: DB, user: CurrentUser
) -> ClarificationOut:
    """Autosave: any number of times while the run waits for answers."""
    run = await owned_run(db, run_id, user)
    try:
        await clarify.save_answers(db, run_id, [a.model_dump() for a in body.answers])
    except service.RunOperationError as exc:
        raise _conflict(exc) from exc
    return await _clarification_out(db, run_id, run.size_override is not None)


@router.post(
    "/{run_id}/answers/submit",
    response_model=RunOut,
    dependencies=[CSRFProtected],
    responses=_ERRORS,
    operation_id="submitAnswers",
)
async def submit_answers(run_id: uuid.UUID, body: SubmitIn, db: DB, user: CurrentUser) -> RunOut:
    """Finish answering. With ``skip_rest`` unanswered questions use their defaults; with
    ``confirm`` the brief is confirmed as soon as it is built and research starts."""
    await owned_run(db, run_id, user)
    try:
        run = await clarify.submit(
            db,
            run_id,
            [a.model_dump() for a in body.answers],
            skip_rest=body.skip_rest,
            confirm=body.confirm,
        )
    except (service.RunOperationError, IllegalTransitionError) as exc:
        raise _conflict(exc) from exc
    return await run_out(db, run)


@router.post(
    "/{run_id}/size",
    response_model=RunOut,
    dependencies=[CSRFProtected],
    responses=_ERRORS,
    operation_id="overrideSize",
)
async def override_size(run_id: uuid.UUID, body: SizeIn, db: DB, user: CurrentUser) -> RunOut:
    """Set the idea size; only the question step runs again (D10)."""
    await owned_run(db, run_id, user)
    try:
        run = await clarify.override_size(db, run_id, body.size)
    except (service.RunOperationError, IllegalTransitionError) as exc:
        raise _conflict(exc) from exc
    return await run_out(db, run)


# ---- brief --------------------------------------------------------------------------------
@router.get("/{run_id}/brief", response_model=BriefOut, responses=_ERRORS, operation_id="getBrief")
async def get_brief(run_id: uuid.UUID, db: DB, user: CurrentUser) -> BriefOut:
    await owned_run(db, run_id, user)
    return await _brief_out(db, run_id)


@router.put(
    "/{run_id}/brief",
    response_model=BriefOut,
    dependencies=[CSRFProtected],
    responses=_ERRORS,
    operation_id="editBrief",
)
async def edit_brief(run_id: uuid.UUID, body: BriefIn, db: DB, user: CurrentUser) -> BriefOut:
    """Save an edited brief as a new version (also after confirmation; AC-M2.7)."""
    await owned_run(db, run_id, user)
    try:
        await clarify.edit_brief(db, run_id, body.brief)
    except ValidationError as exc:
        raise _invalid(exc) from exc
    except service.RunOperationError as exc:
        raise _conflict(exc) from exc
    return await _brief_out(db, run_id)


@router.post(
    "/{run_id}/brief/confirm",
    response_model=RunOut,
    dependencies=[CSRFProtected],
    responses=_ERRORS,
    operation_id="confirmBrief",
)
async def confirm_brief(run_id: uuid.UUID, db: DB, user: CurrentUser) -> RunOut:
    """Accept the latest brief version; research starts from it."""
    await owned_run(db, run_id, user)
    try:
        run = await service.confirm_brief(db, run_id)
    except (service.RunOperationError, IllegalTransitionError) as exc:
        raise _conflict(exc) from exc
    return await run_out(db, run)

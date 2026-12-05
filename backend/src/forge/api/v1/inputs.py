"""Idea inputs for a Draft run: links, files, listing, removal and start (M2 P1, ADR-013).

All routes are owner-only (404 otherwise) and CSRF-protected when they change state. Inputs
can change only while the run is a Draft (409 after it starts).
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import Field
from starlette.datastructures import UploadFile

from forge.api.deps import DB, AppSettings
from forge.api.schemas import RequestModel, ResponseModel
from forge.api.v1.runs import RunOut, run_out
from forge.auth.deps import CSRFProtected, CurrentUser, owned_run
from forge.intake import service as intake
from forge.intake.inputs import FILE_MAX_BYTES, estimate_tokens
from forge.intake.text import InputRefusedError
from forge.pipeline import service
from forge.pipeline.states import IllegalTransitionError
from forge.retrieval.fetch import system_resolver

router = APIRouter(prefix="/runs", tags=["inputs"])

PREVIEW_CHARS = 300
_ERRORS: dict[int | str, dict[str, Any]] = {404: {}, 409: {}, 422: {}}


class LinkIn(RequestModel):
    url: Annotated[str, Field(min_length=1, max_length=2000)]


class InputOut(ResponseModel):
    id: uuid.UUID
    kind: str
    name: str
    url: str | None
    media_type: str | None
    size_bytes: int
    status: str
    preview: str
    tokens: int
    included_tokens: int
    truncated: bool


class CutOut(ResponseModel):
    input_id: uuid.UUID
    name: str
    dropped_tokens: int


class BudgetOut(ResponseModel):
    limit_tokens: int
    used_tokens: int
    #: Inputs the token cap shortened, and by how much (AC-P1.3).
    cut: list[CutOut]


class InputsOut(ResponseModel):
    inputs: list[InputOut]
    budget: BudgetOut


async def _inputs_out(db: DB, run_id: uuid.UUID) -> InputsOut:
    rows = await intake.list_inputs(db, run_id)
    result = await intake.budget(db, run_id)
    items: list[InputOut] = []
    cut: list[CutOut] = []
    for row in rows:
        share = result.shares.get(row.id)
        tokens = estimate_tokens(row.text)
        included = share.included_tokens if share else 0
        items.append(
            InputOut(
                id=row.id,
                kind=row.kind,
                name=row.name,
                url=row.url,
                media_type=row.media_type,
                size_bytes=row.size_bytes,
                status=row.status,
                preview=row.text[:PREVIEW_CHARS],
                tokens=tokens,
                included_tokens=included,
                truncated=row.truncated,
            )
        )
        if share and share.truncated:
            cut.append(CutOut(input_id=row.id, name=row.name, dropped_tokens=share.dropped_tokens))
    return InputsOut(
        inputs=items,
        budget=BudgetOut(limit_tokens=result.limit_tokens, used_tokens=result.used_tokens, cut=cut),
    )


def _refused(exc: Exception) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc))


def _conflict(exc: Exception) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, str(exc))


@router.get(
    "/{run_id}/inputs", response_model=InputsOut, responses={404: {}}, operation_id="listInputs"
)
async def list_inputs(run_id: uuid.UUID, db: DB, user: CurrentUser) -> InputsOut:
    await owned_run(db, run_id, user)
    return await _inputs_out(db, run_id)


@router.post(
    "/{run_id}/inputs/links",
    response_model=InputsOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[CSRFProtected],
    responses=_ERRORS,
    operation_id="addLink",
)
async def add_link(
    run_id: uuid.UUID,
    body: LinkIn,
    request: Request,
    db: DB,
    user: CurrentUser,
    settings: AppSettings,
) -> InputsOut:
    run = await owned_run(db, run_id, user)
    state = request.app.state
    try:
        await intake.add_link(
            db,
            run,
            body.url,
            settings,
            resolver=getattr(state, "fetch_resolver", None) or system_resolver,
            transport=getattr(state, "fetch_transport", None),
        )
    except InputRefusedError as exc:
        raise _refused(exc) from exc
    except (intake.InputStateError, intake.DuplicateInputError) as exc:
        raise _conflict(exc) from exc
    return await _inputs_out(db, run_id)


@router.post(
    "/{run_id}/inputs/files",
    response_model=InputsOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[CSRFProtected],
    responses={**_ERRORS, 413: {}, 415: {}},
    operation_id="addFile",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["file"],
                        "properties": {"file": {"type": "string", "format": "binary"}},
                    }
                }
            },
        }
    },
)
async def add_file(run_id: uuid.UUID, request: Request, db: DB, user: CurrentUser) -> InputsOut:
    run = await owned_run(db, run_id, user)
    if not request.headers.get("content-type", "").startswith("multipart/form-data"):
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Upload the file as a form.")
    # One file, no other fields: anything more is refused by the parser itself.
    try:
        form = await request.form(max_files=1, max_fields=1, max_part_size=1024)
    except Exception as exc:
        raise _refused(InputRefusedError("Send exactly one file in the 'file' field.")) from exc
    try:
        upload = form.get("file")
        if not isinstance(upload, UploadFile):
            raise _refused(InputRefusedError("Send exactly one file in the 'file' field."))
        data = await upload.read(FILE_MAX_BYTES + 1)  # never read more than the limit
        try:
            await intake.add_file(db, run, upload.filename, data)
        except InputRefusedError as exc:
            raise _refused(exc) from exc
        except (intake.InputStateError, intake.DuplicateInputError) as exc:
            raise _conflict(exc) from exc
    finally:
        await form.close()
    return await _inputs_out(db, run_id)


@router.delete(
    "/{run_id}/inputs/{input_id}",
    response_model=InputsOut,
    dependencies=[CSRFProtected],
    responses=_ERRORS,
    operation_id="removeInput",
)
async def remove_input(
    run_id: uuid.UUID, input_id: uuid.UUID, db: DB, user: CurrentUser
) -> InputsOut:
    run = await owned_run(db, run_id, user)
    try:
        await intake.remove_input(db, run, input_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found") from exc
    except InputRefusedError as exc:
        raise _refused(exc) from exc
    except intake.InputStateError as exc:
        raise _conflict(exc) from exc
    return await _inputs_out(db, run_id)


@router.post(
    "/{run_id}/start",
    response_model=RunOut,
    dependencies=[CSRFProtected],
    responses=_ERRORS,
    operation_id="beginRun",
)
async def begin_run(run_id: uuid.UUID, db: DB, user: CurrentUser) -> RunOut:
    """Draft → Clarifying, once the run has its idea text (D14)."""
    await owned_run(db, run_id, user)
    texts = [r for r in await intake.list_inputs(db, run_id) if r.kind == "text"]
    if not texts:
        raise _refused(InputRefusedError("Add the idea text before starting."))
    try:
        run = await service.start_run(db, run_id)
    except (service.RunOperationError, IllegalTransitionError) as exc:
        raise _conflict(exc) from exc
    await intake.rebalance(db, run_id)
    return await run_out(db, run)

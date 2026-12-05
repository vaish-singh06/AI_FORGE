"""Projects and the runs under them. Every lookup is ownership-checked (404 for others')."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, HTTPException, status
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from forge.api.deps import DB, AppSettings
from forge.api.schemas import RequestModel, ResponseModel
from forge.api.v1.providers import owned_credential
from forge.api.v1.runs import RunOut, run_out
from forge.auth.deps import CSRFProtected, CurrentUser, owned_project
from forge.core.config import LLMMode, Settings
from forge.gateway.providers.catalog import known_price
from forge.intake import service as intake
from forge.intake.text import InputRefusedError
from forge.models import Project, Run, User
from forge.pipeline import service

router = APIRouter(prefix="/projects", tags=["projects"])


class ProjectCreate(RequestModel):
    title: Annotated[str, Field(min_length=1, max_length=200)]
    idea_text: Annotated[str, Field(min_length=20, max_length=20_000)]  # D4


class LatestRun(ResponseModel):
    id: uuid.UUID
    state: str


class ProjectOut(ResponseModel):
    id: uuid.UUID
    title: str
    idea_text: str
    created_at: datetime
    latest_run: LatestRun | None = None


Price = Annotated[Decimal, Field(ge=0, le=10_000, max_digits=12, decimal_places=6)]


class RunCreate(RequestModel):
    cost_cap_usd: (
        Annotated[Decimal, Field(gt=0, le=1000, max_digits=12, decimal_places=6)] | None
    ) = None
    #: The user's provider key and one of its models (ADR-012). Required in live/record mode.
    credential_id: uuid.UUID | None = None
    model: Annotated[str, Field(min_length=1, max_length=120)] | None = None
    #: USD per million tokens; required when FORGE has no known price for the model.
    price_input_per_mtok: Price | None = None
    price_output_per_mtok: Price | None = None
    #: False keeps the run in Draft so links and files can be added first (D14).
    start: bool = True


ModelChoice = tuple[uuid.UUID, str, str, Decimal, Decimal]


async def _model_choice(
    db: AsyncSession, user: User, settings: Settings, body: RunCreate
) -> ModelChoice | None:
    """Validate the chosen credential + model and fix the prices for the run (ADR-012 §3)."""
    if body.credential_id is None:
        if body.model is not None:
            raise HTTPException(422, "Choose a provider key for this model.")
        if settings.llm_mode in {LLMMode.LIVE, LLMMode.RECORD}:
            raise HTTPException(422, "Choose a model provider and model for this run.")
        return None
    cred = await owned_credential(db, body.credential_id, user)
    if cred.status != "valid":
        raise HTTPException(409, "This provider key failed validation; refresh or replace it.")
    if body.model is None or body.model not in {m["id"] for m in cred.models}:
        raise HTTPException(422, "Choose one of the models available to this key.")
    known = known_price(cred.provider, body.model)
    if known is not None:
        return cred.id, cred.provider, body.model, known.input, known.output
    if body.price_input_per_mtok is None or body.price_output_per_mtok is None:
        raise HTTPException(
            422,
            "FORGE does not know this model's price. Enter its input and output price per "
            "million tokens so the cost cap can be enforced.",
        )
    return (
        cred.id,
        cred.provider,
        body.model,
        body.price_input_per_mtok,
        body.price_output_per_mtok,
    )


@router.get("", response_model=list[ProjectOut], operation_id="listProjects")
async def list_projects(db: DB, user: CurrentUser) -> list[ProjectOut]:
    latest = select(
        Run.project_id,
        Run.id,
        Run.state,
        func.row_number()
        .over(partition_by=Run.project_id, order_by=Run.created_at.desc())
        .label("rn"),
    ).subquery()
    rows = await db.execute(
        select(Project, latest.c.id, latest.c.state)
        .outerjoin(latest, (latest.c.project_id == Project.id) & (latest.c.rn == 1))
        .where(Project.owner_id == user.id)
        .order_by(Project.created_at.desc())
        .limit(200)
    )
    return [
        ProjectOut(
            id=p.id,
            title=p.title,
            idea_text=p.idea_text,
            created_at=p.created_at,
            latest_run=LatestRun(id=run_id, state=state) if run_id else None,
        )
        for p, run_id, state in rows.all()
    ]


@router.post(
    "",
    response_model=ProjectOut,
    status_code=201,
    dependencies=[CSRFProtected],
    operation_id="createProject",
)
async def create_project(body: ProjectCreate, db: DB, user: CurrentUser) -> ProjectOut:
    project = Project(owner_id=user.id, title=body.title, idea_text=body.idea_text)
    db.add(project)
    await db.flush()
    await db.refresh(project)
    return ProjectOut.model_validate(project)


@router.get(
    "/{project_id}", response_model=ProjectOut, responses={404: {}}, operation_id="getProject"
)
async def get_project(project_id: uuid.UUID, db: DB, user: CurrentUser) -> ProjectOut:
    return ProjectOut.model_validate(await owned_project(db, project_id, user))


@router.get(
    "/{project_id}/runs", response_model=list[RunOut], responses={404: {}}, operation_id="listRuns"
)
async def list_runs(project_id: uuid.UUID, db: DB, user: CurrentUser) -> list[RunOut]:
    project = await owned_project(db, project_id, user)
    runs = (
        await db.scalars(
            select(Run)
            .where(Run.project_id == project.id)
            .order_by(Run.created_at.desc())
            .limit(100)
        )
    ).all()
    return [await run_out(db, r) for r in runs]


@router.post(
    "/{project_id}/runs",
    response_model=RunOut,
    status_code=201,
    dependencies=[CSRFProtected],
    responses={404: {}, 409: {}, 422: {}, 429: {}},
    operation_id="startRun",
)
async def start_run(
    project_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
    settings: AppSettings,
    body: RunCreate | None = None,
) -> RunOut:
    project = await owned_project(db, project_id, user)
    since = datetime.now(UTC) - timedelta(hours=1)
    recent = await db.scalar(
        select(func.count())
        .select_from(Run)
        .join(Project, Project.id == Run.project_id)
        .where(Project.owner_id == user.id, Run.created_at > since)
    )
    if (recent or 0) >= settings.runs_per_user_per_hour:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"At most {settings.runs_per_user_per_hour} runs per hour.",
            headers={"Retry-After": "600"},
        )
    body = body or RunCreate()
    cap = body.cost_cap_usd or Decimal(str(settings.run_cost_cap_usd))
    choice = await _model_choice(db, user, settings, body)
    run = await service.create_run(db, project, cap)
    if choice is not None:
        run.credential_id, run.provider, run.model, price_in, price_out = choice
        run.price_input_per_mtok, run.price_output_per_mtok = price_in, price_out
        await db.flush()
    try:
        await intake.add_text(db, run, project.idea_text)
    except InputRefusedError as exc:
        raise HTTPException(422, str(exc)) from exc
    if body.start:
        await service.start_run(db, run.id)
    return await run_out(db, run)

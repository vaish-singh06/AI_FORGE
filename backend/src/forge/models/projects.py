"""Projects, runs, run events and jobs."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Identity,
    Index,
    Integer,
    String,
    Text,
    false,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from forge.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from forge.models._types import ZERO, Money, fk, nullable_fk, one_of
from forge.pipeline.states import RunState

RUN_STATES = [s.value for s in RunState]
WORK_STAGE_VALUES = [
    "Clarifying",
    "Briefing",
    "Researching",
    "Synthesising",
    "Designing",
    "Documenting",
    "Planning",
    "Provisioning",
    "Exporting",
]
JOB_STATUSES = ["queued", "running", "succeeded", "failed", "cancelled"]
EVENT_TYPES = [
    "run_created",
    "stage_started",
    "progress",
    "stage_completed",
    "gate_waiting",
    "gate_decided",
    "cost_update",
    "paused",
    "resumed",
    "cancelled",
    "failed",
    "retrying",
    "error",
    "delivered",
    "input_added",
    "questions_ready",
    "answers_saved",
    "brief_ready",
    "brief_edited",
    "brief_confirmed",
    "size_changed",
    "source_added",
    "fetch_refused",
    "budget_exhausted",
    "research_planned",
    "scout_started",
    "scout_progress",
    "scout_done",
    "budget_reached",
    "claims_checked",
    "contradictions_found",
]


class Project(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "projects"

    owner_id: Mapped[uuid.UUID] = fk("users.id")
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    idea_text: Mapped[str] = mapped_column(Text, nullable=False)


class Run(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "runs"
    __table_args__ = (
        one_of("state", RUN_STATES),
        one_of("resume_state", RUN_STATES, name="resume_state_valid"),
        one_of("paused_reason", ["budget", "user", "error", "idle"], name="paused_reason_valid"),
        one_of("size_override", ["S", "M", "L"], name="size_override_valid"),
        CheckConstraint("fetch_budget BETWEEN 0 AND 1000", name="fetch_budget_range"),
        CheckConstraint("fetches_used >= 0", name="fetches_used_nonnegative"),
        Index("ix_runs_project_created", "project_id", "created_at"),
    )

    project_id: Mapped[uuid.UUID] = fk("projects.id")
    state: Mapped[str] = mapped_column(String(20), nullable=False, server_default="Draft")
    #: For Paused/Failed runs: the state to go back to on resume/retry.
    resume_state: Mapped[str | None] = mapped_column(String(20))
    paused_reason: Mapped[str | None] = mapped_column(String(20))
    failed_reason: Mapped[str | None] = mapped_column(Text)
    cost_usd: Mapped[Decimal] = mapped_column(
        Money, nullable=False, default=ZERO, server_default="0"
    )
    cost_cap_usd: Mapped[Decimal] = mapped_column(Money, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    #: Model snapshot taken when the run starts (ADR-012). NULL in stub mode.
    credential_id: Mapped[uuid.UUID | None] = nullable_fk("provider_credentials.id")
    provider: Mapped[str | None] = mapped_column(String(30))
    model: Mapped[str | None] = mapped_column(String(120))
    price_input_per_mtok: Mapped[Decimal | None] = mapped_column(Money)
    price_output_per_mtok: Mapped[Decimal | None] = mapped_column(Money)
    #: Last time the user acted on this run (answers, brief edits); drives the idle pause (M2).
    last_user_activity_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    #: The size the user chose over the model's (D10); the question step re-runs with it.
    size_override: Mapped[str | None] = mapped_column(String(1))
    #: "Skip all, use defaults": confirm the brief as soon as it is built (AC-M2.8).
    auto_confirm_brief: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=false()
    )
    #: Pages this run may fetch from the web (M3, ADR-014 D5); cache hits do not count.
    #: Mission letter → share of the run's remaining cap for research (D15). None = defaults.
    research_budget_shares: Mapped[dict[str, float] | None] = mapped_column(JSONB)
    fetch_budget: Mapped[int] = mapped_column(Integer, nullable=False, server_default="150")
    fetches_used: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    #: The owner allowed JavaScript-only pages to be sent to their third-party renderer (D6).
    js_renderer_opt_in: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=false()
    )
    #: Optimistic-lock counter, incremented on every state change.
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")


class RunEvent(Base):
    """Append-only event log for a run. The bigint id gives SSE a total order."""

    __tablename__ = "run_events"
    __table_args__ = (
        one_of("type", EVENT_TYPES, name="type_valid"),
        Index("ix_run_events_run_id_id", "run_id", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    run_id: Mapped[uuid.UUID] = fk("runs.id", index=False)
    type: Mapped[str] = mapped_column(String(30), nullable=False)
    stage: Mapped[str | None] = mapped_column(String(20))
    message: Mapped[str] = mapped_column(String(500), nullable=False, server_default="")
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class Job(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "jobs"
    __table_args__ = (
        one_of("status", JOB_STATUSES),
        one_of("stage", WORK_STAGE_VALUES, name="stage_valid"),
        # At most one queued/running job per run and stage: a stage can never run twice at once.
        Index(
            "uq_jobs_active_run_stage",
            "run_id",
            "stage",
            unique=True,
            postgresql_where=text("status IN ('queued', 'running')"),
        ),
        Index(
            "ix_jobs_runnable",
            "run_after",
            postgresql_where=text("status = 'queued'"),
        ),
    )

    run_id: Mapped[uuid.UUID] = fk("runs.id")
    stage: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="queued")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="3")
    run_after: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    locked_by: Mapped[str | None] = mapped_column(String(100))
    error: Mapped[str | None] = mapped_column(Text)

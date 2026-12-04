"""Implementation plan structure, service requirements and exports (filled from M8)."""

from __future__ import annotations

import uuid

from sqlalchemy import Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from forge.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from forge.models._types import fk, nullable_fk, one_of


class Plan(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "plans"

    run_id: Mapped[uuid.UUID] = fk("runs.id")
    artifact_version_id: Mapped[uuid.UUID | None] = nullable_fk("artifact_versions.id")
    title: Mapped[str] = mapped_column(String(200), nullable=False)


class Phase(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "phases"
    __table_args__ = (UniqueConstraint("plan_id", "position", name="uq_phases_plan_position"),)

    plan_id: Mapped[uuid.UUID] = fk("plans.id")
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    goal: Mapped[str] = mapped_column(Text, nullable=False, server_default="")


class AcceptanceCriterion(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "acceptance_criteria"
    __table_args__ = (
        UniqueConstraint("phase_id", "code", name="uq_acceptance_criteria_phase_code"),
    )

    phase_id: Mapped[uuid.UUID] = fk("phases.id")
    code: Mapped[str] = mapped_column(String(30), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    requirement_ref: Mapped[str | None] = mapped_column(String(30))


class ServiceRequirement(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "service_requirements"
    __table_args__ = (one_of("status", ["proposed", "approved", "rejected"]),)

    run_id: Mapped[uuid.UUID] = fk("runs.id")
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    purpose: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="proposed")


class Export(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "exports"
    __table_args__ = (one_of("status", ["pending", "ready", "failed"]),)

    run_id: Mapped[uuid.UUID] = fk("runs.id")
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="pending")
    sha256: Mapped[str | None] = mapped_column(String(64))
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    storage_key: Mapped[str | None] = mapped_column(String(500))

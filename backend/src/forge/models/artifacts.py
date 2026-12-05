"""Artifacts (one per run and kind) and their immutable versions."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Integer, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from forge.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from forge.models._types import fk, one_of

ARTIFACT_KINDS = [
    "intake_brief",  # M1 placeholder; kept so older runs stay valid
    "clarification_set",
    "idea_brief",
    "research_findings",
    "research_dossier",
    "design_options",
    "document_suite",
    "implementation_plan",
    "service_runbook",
    "export_manifest",
]


class Artifact(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "artifacts"
    __table_args__ = (
        UniqueConstraint("run_id", "kind", name="uq_artifacts_run_kind"),
        one_of("kind", ARTIFACT_KINDS),
    )

    run_id: Mapped[uuid.UUID] = fk("runs.id")
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    latest_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")


class ArtifactVersion(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "artifact_versions"
    __table_args__ = (
        UniqueConstraint("artifact_id", "version", name="uq_artifact_versions_artifact_version"),
    )

    artifact_id: Mapped[uuid.UUID] = fk("artifacts.id")
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    schema_version: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

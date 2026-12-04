"""Human gate decisions."""

from __future__ import annotations

import uuid

from sqlalchemy import Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from forge.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from forge.models._types import fk, nullable_fk, one_of


class GateDecision(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "gate_decisions"
    __table_args__ = (
        one_of("gate", ["A", "B", "C"]),
        one_of("decision", ["approve", "reject"], name="decision_valid"),
        Index("ix_gate_decisions_run_gate", "run_id", "gate"),
    )

    run_id: Mapped[uuid.UUID] = fk("runs.id", index=False)
    gate: Mapped[str] = mapped_column(String(1), nullable=False)
    decision: Mapped[str] = mapped_column(String(10), nullable=False)
    comment: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    decided_by: Mapped[uuid.UUID | None] = nullable_fk("users.id")

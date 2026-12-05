"""The raw material a user gives for an idea: text, links and files (M2, ADR-013).

Only extracted text is kept; raw files are discarded after extraction (data minimisation).
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from forge.db.base import Base, UUIDPrimaryKeyMixin
from forge.models._types import fk, one_of

INPUT_KINDS = ["text", "link", "file"]
INPUT_STATUSES = ["ready", "refused"]


class RunInput(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "run_inputs"
    __table_args__ = (
        one_of("kind", INPUT_KINDS),
        one_of("status", INPUT_STATUSES),
        Index("ix_run_inputs_run_created", "run_id", "created_at"),
    )

    run_id: Mapped[uuid.UUID] = fk("runs.id", index=False)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    #: File name or page title, for display only (never used as a path).
    name: Mapped[str] = mapped_column(String(200), nullable=False, server_default="")
    url: Mapped[str | None] = mapped_column(String(2000))
    media_type: Mapped[str | None] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    sha256: Mapped[str | None] = mapped_column(String(64))
    text: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="ready")
    error: Mapped[str | None] = mapped_column(String(500))
    #: True when the token cap cut this input's text.
    truncated: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

"""Every LLM call made through the gateway (cost, tokens, latency, outcome)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from forge.db.base import Base, UUIDPrimaryKeyMixin
from forge.models._types import ZERO, Money, nullable_fk, one_of


class LLMCall(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "llm_calls"
    __table_args__ = (
        one_of("mode", ["live", "record", "replay", "stub"]),
        one_of("outcome", ["ok", "error", "refused", "truncated", "budget"], name="outcome_valid"),
        Index("ix_llm_calls_run_created", "run_id", "created_at"),
    )

    run_id: Mapped[uuid.UUID | None] = nullable_fk("runs.id", ondelete="CASCADE")
    agent: Mapped[str] = mapped_column(String(60), nullable=False)
    provider: Mapped[str] = mapped_column(String(30), nullable=False, server_default="")
    model: Mapped[str] = mapped_column(String(120), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(20), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    mode: Mapped[str] = mapped_column(String(10), nullable=False)
    outcome: Mapped[str] = mapped_column(String(10), nullable=False)
    stop_reason: Mapped[str | None] = mapped_column(String(30))
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    cache_read_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    cache_write_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    cost_usd: Mapped[Decimal] = mapped_column(
        Money, nullable=False, default=ZERO, server_default="0"
    )
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

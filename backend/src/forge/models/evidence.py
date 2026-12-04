"""Research evidence: sources, stored snapshots, claims and contradictions (filled from M3/M4)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from forge.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from forge.models._types import fk, nullable_fk, one_of


class Source(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "sources"
    __table_args__ = (
        UniqueConstraint("run_id", "url", name="uq_sources_run_url"),
        one_of("tier", ["primary", "secondary", "community", "unknown"], name="tier_valid"),
    )

    run_id: Mapped[uuid.UUID] = fk("runs.id")
    url: Mapped[str] = mapped_column(String(2048), nullable=False)
    title: Mapped[str | None] = mapped_column(String(500))
    tier: Mapped[str] = mapped_column(String(20), nullable=False, server_default="unknown")


class Snapshot(UUIDPrimaryKeyMixin, Base):
    """Text of a source as fetched at a point in time (what citations point into)."""

    __tablename__ = "snapshots"

    source_id: Mapped[uuid.UUID] = fk("sources.id")
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    http_status: Mapped[int | None] = mapped_column(Integer)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    text_content: Mapped[str] = mapped_column(Text, nullable=False)


class Claim(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "claims"
    __table_args__ = (
        one_of(
            "verification",
            ["unverified", "supported", "partly_supported", "not_supported", "unavailable"],
            name="verification_valid",
        ),
    )

    run_id: Mapped[uuid.UUID] = fk("runs.id")
    text: Mapped[str] = mapped_column(Text, nullable=False)
    topic: Mapped[str | None] = mapped_column(String(100))
    verification: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="unverified"
    )


class ClaimSource(UUIDPrimaryKeyMixin, Base):
    """Binds a claim to the exact quoted span in a snapshot."""

    __tablename__ = "claim_sources"

    claim_id: Mapped[uuid.UUID] = fk("claims.id")
    snapshot_id: Mapped[uuid.UUID] = fk("snapshots.id")
    cited_text: Mapped[str] = mapped_column(Text, nullable=False)
    start_char: Mapped[int | None] = mapped_column(Integer)
    end_char: Mapped[int | None] = mapped_column(Integer)


class Contradiction(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "contradictions"
    __table_args__ = (one_of("status", ["open", "resolved", "accepted"]),)

    run_id: Mapped[uuid.UUID] = fk("runs.id")
    claim_a_id: Mapped[uuid.UUID] = fk("claims.id")
    claim_b_id: Mapped[uuid.UUID | None] = nullable_fk("claims.id", ondelete="CASCADE")
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="open")

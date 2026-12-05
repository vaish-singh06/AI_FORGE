"""Research evidence: sources, stored snapshots, claims and contradictions (M3 retrieval, M4)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from forge.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from forge.models._types import ZERO, Money, fk, nullable_fk, one_of

#: Source tiers (ADR-014 D14). T4 is excluded from evidence by default.
TIERS = ["T1", "T2", "T3", "T4"]
SOURCE_STATUSES = ["ok", "unavailable"]
DATE_SOURCES = ["json_ld", "meta", "time_tag", "htmldate", "unknown"]


class Snapshot(Base):
    """Clean text of a page, addressed by the SHA-256 of that text (ADR-014 D7).

    Same text, same row: a snapshot can back several fetches and several runs. It is reachable
    through ``run_sources`` only, so a user sees it only via their own run.
    """

    __tablename__ = "snapshots"
    __table_args__ = (CheckConstraint("id ~ '^[0-9a-f]{64}$'", name="id_is_sha256"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # hex SHA-256 of ``text``
    text: Mapped[str] = mapped_column(Text, nullable=False)
    word_count: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class SnapshotParagraph(Base):
    """Numbered paragraph of a snapshot (p1, p2 …): what M4 citations point to (D11)."""

    __tablename__ = "snapshot_paragraphs"

    snapshot_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("snapshots.id", ondelete="CASCADE"), primary_key=True
    )
    n: Mapped[int] = mapped_column(Integer, primary_key=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    char_start: Mapped[int] = mapped_column(Integer, nullable=False)
    char_end: Mapped[int] = mapped_column(Integer, nullable=False)


class Source(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One fetch of a public web page: metadata, tier and the snapshot it produced.

    A shared cache (D9, D10): not owned by a run. Runs link to it through ``run_sources``. Only
    public, unauthenticated fetches are stored here; a user's uploads and M2 inputs never are.
    """

    __tablename__ = "sources"
    __table_args__ = (
        one_of("tier", TIERS, name="tier_valid"),
        one_of("status", SOURCE_STATUSES, name="status_valid"),
        one_of("date_source", DATE_SOURCES, name="date_source_valid"),
        Index("ix_sources_normalised_url_fetched_at", "normalised_url", "fetched_at"),
    )

    url: Mapped[str] = mapped_column(String(2048), nullable=False)
    normalised_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    final_url: Mapped[str | None] = mapped_column(String(2048))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    http_status: Mapped[int | None] = mapped_column(Integer)
    title: Mapped[str | None] = mapped_column(String(500))
    author: Mapped[str | None] = mapped_column(String(300))
    published_at: Mapped[date | None] = mapped_column(Date)
    date_source: Mapped[str] = mapped_column(String(10), nullable=False, server_default="unknown")
    extractor: Mapped[str | None] = mapped_column(String(30))
    tier: Mapped[str] = mapped_column(String(2), nullable=False, server_default="T4")
    tier_rule: Mapped[str] = mapped_column(String(200), nullable=False, server_default="")
    status: Mapped[str] = mapped_column(String(12), nullable=False)
    #: Why a page is unavailable: js_required, paywall, blocked, too_short, error, …
    reason: Mapped[str | None] = mapped_column(String(40))
    snapshot_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("snapshots.id", ondelete="SET NULL"), index=True
    )


class RunSource(UUIDPrimaryKeyMixin, Base):
    """A run uses a source. One row per normalised URL per run: never fetched twice (D9)."""

    __tablename__ = "run_sources"
    __table_args__ = (UniqueConstraint("run_id", "normalised_url", name="uq_run_sources_run_url"),)

    run_id: Mapped[uuid.UUID] = fk("runs.id")
    source_id: Mapped[uuid.UUID] = fk("sources.id")
    normalised_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    #: True when the source came from the cache instead of a new fetch.
    cached: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class SearchCall(UUIDPrimaryKeyMixin, Base):
    """One request to a search provider (cost ledger, D4). The query is stored as a hash only."""

    __tablename__ = "search_calls"

    user_id: Mapped[uuid.UUID] = fk("users.id")
    run_id: Mapped[uuid.UUID | None] = nullable_fk("runs.id", ondelete="CASCADE")
    provider: Mapped[str] = mapped_column(String(30), nullable=False)
    query_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    result_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    cost_usd: Mapped[Decimal] = mapped_column(
        Money, nullable=False, default=ZERO, server_default="0"
    )
    ok: Mapped[bool] = mapped_column(Boolean, nullable=False)
    #: Why this provider gave nothing usable and the next one was tried.
    fallback_reason: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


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
    snapshot_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("snapshots.id", ondelete="CASCADE"), nullable=False, index=True
    )
    #: Paragraph number in the snapshot (p1 = 1) the quote comes from.
    paragraph: Mapped[int | None] = mapped_column(Integer)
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

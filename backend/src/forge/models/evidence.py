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
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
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


#: M4 (ADR-015). Values are mirrored in ``forge.contracts.research``.
MISSION_LETTERS = ["A", "B", "C", "D", "E", "F"]
SCOUT_IDS = ["A", "A1", "A2", "B", "C", "C1", "C2", "D", "E", "F", "EF"]
CLAIM_KINDS = ["fact", "statistic", "pricing", "opinion", "comparison"]
CLAIM_STATUSES = ["verified", "unverified", "contradicted", "stale"]
CONFIDENCES = ["high", "medium", "low"]
MISSION_STATUSES = ["pending", "running", "done", "budget_reached", "failed"]
UNVERIFIED_REASONS = [
    "quote_not_found",
    "paragraph_missing",
    "snapshot_not_in_run",
    "quote_too_short",
    "quote_too_long",
]


class ResearchMission(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One scout of a run's research stage: its plan, budget, spend and checkpoint (D15, D16).

    A restarted research job skips scouts that are ``done`` or ``budget_reached`` and resumes
    ``running`` ones after their last committed round, so no claim is written twice."""

    __tablename__ = "research_missions"
    __table_args__ = (
        one_of("scout", SCOUT_IDS, name="scout_valid"),
        one_of("status", MISSION_STATUSES, name="status_valid"),
        CheckConstraint("round BETWEEN 0 AND 2", name="round_range"),
        CheckConstraint("half BETWEEN 0 AND 2", name="half_range"),
        UniqueConstraint("run_id", "scout", name="uq_research_missions_run_scout"),
    )

    run_id: Mapped[uuid.UUID] = fk("runs.id")
    scout: Mapped[str] = mapped_column(String(3), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    missions: Mapped[list[str]] = mapped_column(ARRAY(String(1)), nullable=False)
    half: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    status: Mapped[str] = mapped_column(String(15), nullable=False, server_default="pending")
    #: Last round whose claims are committed (0 = none yet).
    round: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    questions: Mapped[list[str]] = mapped_column(JSONB, nullable=False, server_default="[]")
    queries: Mapped[list[str]] = mapped_column(JSONB, nullable=False, server_default="[]")
    followups: Mapped[list[str]] = mapped_column(JSONB, nullable=False, server_default="[]")
    unanswered: Mapped[list[str]] = mapped_column(JSONB, nullable=False, server_default="[]")
    budget_usd: Mapped[Decimal] = mapped_column(
        Money, nullable=False, default=ZERO, server_default="0"
    )
    spent_usd: Mapped[Decimal] = mapped_column(
        Money, nullable=False, default=ZERO, server_default="0"
    )
    budget_pages: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    pages_used: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    sources_read: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    tokens_in: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    tokens_out: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    cache_read_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    dropped_claims: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    error: Mapped[str | None] = mapped_column(Text)


class Claim(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One claim from a scout, tied to quoted source text (roadmap Claim contract, D8)."""

    __tablename__ = "claims"
    __table_args__ = (
        one_of("mission", MISSION_LETTERS, name="mission_valid"),
        one_of("kind", CLAIM_KINDS, name="kind_valid"),
        one_of("status", CLAIM_STATUSES, name="status_valid"),
        one_of("confidence", CONFIDENCES, name="confidence_valid"),
        one_of("best_tier", TIERS, name="best_tier_valid"),
        CheckConstraint("char_length(statement) BETWEEN 1 AND 600", name="statement_length"),
        UniqueConstraint("run_id", "idem_key", name="uq_claims_run_idem_key"),
    )

    run_id: Mapped[uuid.UUID] = fk("runs.id")
    mission: Mapped[str] = mapped_column(String(1), nullable=False)
    scout: Mapped[str] = mapped_column(String(3), nullable=False)
    statement: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(String(12), nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, server_default="unverified")
    confidence: Mapped[str] = mapped_column(String(6), nullable=False, server_default="low")
    best_tier: Mapped[str] = mapped_column(String(2), nullable=False, server_default="T4")
    published_at: Mapped[date | None] = mapped_column(Date)
    stale: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    undated: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    contradicted: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    unverified_reason: Mapped[str | None] = mapped_column(String(30))
    #: Set when deduplication folded this claim into another (D11).
    merged_into: Mapped[uuid.UUID | None] = nullable_fk("claims.id")
    #: ``scout:round:call:index``: writing the same extraction twice is a no-op (D16).
    idem_key: Mapped[str] = mapped_column(String(80), nullable=False)


class ClaimSource(UUIDPrimaryKeyMixin, Base):
    """Binds a claim to the exact quoted span in a snapshot (D7)."""

    __tablename__ = "claim_sources"
    __table_args__ = (
        UniqueConstraint("claim_id", "snapshot_id", name="uq_claim_sources_claim_snapshot"),
        CheckConstraint("cardinality(paragraphs) BETWEEN 1 AND 5", name="paragraphs_count"),
        CheckConstraint("char_length(cited_text) BETWEEN 1 AND 400", name="cited_text_length"),
        CheckConstraint("match_score BETWEEN 0 AND 100", name="match_score_range"),
    )

    claim_id: Mapped[uuid.UUID] = fk("claims.id")
    snapshot_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("snapshots.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_id: Mapped[uuid.UUID | None] = nullable_fk("sources.id")
    #: Paragraph numbers in the snapshot (p1 = 1) the quote was cited from.
    paragraphs: Mapped[list[int]] = mapped_column(ARRAY(Integer), nullable=False)
    cited_text: Mapped[str] = mapped_column(Text, nullable=False)
    #: Where the checker found the quote in ``snapshots.text`` (for highlighting).
    start_char: Mapped[int | None] = mapped_column(Integer)
    end_char: Mapped[int | None] = mapped_column(Integer)
    match_score: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    verified: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")


class Contradiction(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Two claims that disagree. Both stay in the store (D12)."""

    __tablename__ = "contradictions"
    __table_args__ = (
        one_of("status", ["open", "resolved", "accepted"]),
        one_of("detected_by", ["rule", "model"], name="detected_by_valid"),
        CheckConstraint("claim_a_id < claim_b_id", name="ordered_pair"),
        UniqueConstraint("run_id", "claim_a_id", "claim_b_id", name="uq_contradictions_run_pair"),
    )

    run_id: Mapped[uuid.UUID] = fk("runs.id")
    claim_a_id: Mapped[uuid.UUID] = fk("claims.id")
    claim_b_id: Mapped[uuid.UUID] = fk("claims.id")
    mission: Mapped[str | None] = mapped_column(String(1))
    reason: Mapped[str] = mapped_column(String(300), nullable=False)
    detected_by: Mapped[str] = mapped_column(String(5), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="open")

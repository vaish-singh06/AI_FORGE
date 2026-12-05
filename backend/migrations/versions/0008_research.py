"""research agents: claim store, scout checkpoints, contradictions (M4 P0, ADR-015)

Rebuilds the M1 placeholders ``claims``, ``claim_sources`` and ``contradictions`` (never written
outside tests before M4) into the ADR-015 shape, adds ``research_missions`` (one row per scout:
plan, budget, spend, checkpoint), ``runs.research_budget_shares`` and seven event types. Placeholder ``research_findings`` 0.1
artifacts become v1.0 with a note, so old runs still validate.

Revision ID: 0008_research
Revises: 0007_retrieval
Create Date: 2026-12-06 09:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "0008_research"
down_revision: str | None = "0007_retrieval"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_EVENTS = (
    "'run_created', 'stage_started', 'progress', 'stage_completed', 'gate_waiting', "
    "'gate_decided', 'cost_update', 'paused', 'resumed', 'cancelled', 'failed', 'retrying', "
    "'error', 'delivered', 'input_added', 'questions_ready', 'answers_saved', 'brief_ready', "
    "'brief_edited', 'brief_confirmed', 'size_changed', 'source_added', 'fetch_refused', "
    "'budget_exhausted'"
)
_NEW = (
    "research_planned",
    "scout_started",
    "scout_progress",
    "scout_done",
    "budget_reached",
    "claims_checked",
    "contradictions_found",
)
_EVENT_CHECK = "ck_run_events_type_valid"
_LEGACY_FINDINGS = (
    '{"schema_version": "1.0", "size": "S", "scouts": [], "totals": {}, "claim_ids": [], '
    '"note": "Created before M4: no research was run for this run."}'
)


def _events(extra: str) -> None:
    op.drop_constraint(op.f(_EVENT_CHECK), "run_events", type_="check")
    op.create_check_constraint(op.f(_EVENT_CHECK), "run_events", f"type IN ({_EVENTS}{extra})")


def _in(values: Sequence[str]) -> str:
    return ", ".join(f"'{v}'" for v in values)


def _uuid_pk() -> sa.Column[sa.UUID]:
    return sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False)


def _stamps() -> list[sa.Column[sa.DateTime]]:
    return [
        sa.Column(name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False)
        for name in ("created_at", "updated_at")
    ]


def _run_fk(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["run_id"], ["runs.id"], name=op.f(f"fk_{table}_run_id_runs"), ondelete="CASCADE"
    )


def _claim_fk(table: str, column: str, ondelete: str = "CASCADE") -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [column], ["claims.id"], name=op.f(f"fk_{table}_{column}_claims"), ondelete=ondelete
    )


def upgrade() -> None:
    op.drop_table("claim_sources")
    op.drop_table("contradictions")
    op.drop_table("claims")

    op.create_table(
        "research_missions",
        sa.Column("run_id", sa.UUID(), nullable=False),
        sa.Column("scout", sa.String(3), nullable=False),
        sa.Column("position", sa.Integer(), server_default="0", nullable=False),
        sa.Column("missions", pg.ARRAY(sa.String(1)), nullable=False),
        sa.Column("half", sa.Integer(), server_default="0", nullable=False),
        sa.Column("status", sa.String(15), server_default="pending", nullable=False),
        sa.Column("round", sa.Integer(), server_default="0", nullable=False),
        sa.Column("questions", pg.JSONB(), server_default="[]", nullable=False),
        sa.Column("queries", pg.JSONB(), server_default="[]", nullable=False),
        sa.Column("followups", pg.JSONB(), server_default="[]", nullable=False),
        sa.Column("unanswered", pg.JSONB(), server_default="[]", nullable=False),
        sa.Column("budget_usd", sa.Numeric(12, 6), server_default="0", nullable=False),
        sa.Column("spent_usd", sa.Numeric(12, 6), server_default="0", nullable=False),
        sa.Column("budget_pages", sa.Integer(), server_default="0", nullable=False),
        sa.Column("pages_used", sa.Integer(), server_default="0", nullable=False),
        sa.Column("sources_read", sa.Integer(), server_default="0", nullable=False),
        sa.Column("tokens_in", sa.Integer(), server_default="0", nullable=False),
        sa.Column("tokens_out", sa.Integer(), server_default="0", nullable=False),
        sa.Column("cache_read_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("dropped_claims", sa.Integer(), server_default="0", nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        _uuid_pk(),
        *_stamps(),
        sa.CheckConstraint(
            "scout IN ('A', 'A1', 'A2', 'B', 'C', 'C1', 'C2', 'D', 'E', 'F', 'EF')",
            name=op.f("ck_research_missions_scout_valid"),
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'done', 'budget_reached', 'failed')",
            name=op.f("ck_research_missions_status_valid"),
        ),
        sa.CheckConstraint("round BETWEEN 0 AND 2", name=op.f("ck_research_missions_round_range")),
        sa.CheckConstraint("half BETWEEN 0 AND 2", name=op.f("ck_research_missions_half_range")),
        _run_fk("research_missions"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_research_missions")),
        sa.UniqueConstraint("run_id", "scout", name="uq_research_missions_run_scout"),
    )
    op.create_index(op.f("ix_research_missions_run_id"), "research_missions", ["run_id"])

    op.create_table(
        "claims",
        sa.Column("run_id", sa.UUID(), nullable=False),
        sa.Column("mission", sa.String(1), nullable=False),
        sa.Column("scout", sa.String(3), nullable=False),
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("status", sa.String(12), server_default="unverified", nullable=False),
        sa.Column("confidence", sa.String(6), server_default="low", nullable=False),
        sa.Column("best_tier", sa.String(2), server_default="T4", nullable=False),
        sa.Column("published_at", sa.Date(), nullable=True),
        sa.Column("stale", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("undated", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("contradicted", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("unverified_reason", sa.String(30), nullable=True),
        sa.Column("merged_into", sa.UUID(), nullable=True),
        sa.Column("idem_key", sa.String(80), nullable=False),
        _uuid_pk(),
        *_stamps(),
        sa.CheckConstraint(
            "mission IN ('A', 'B', 'C', 'D', 'E', 'F')", name=op.f("ck_claims_mission_valid")
        ),
        sa.CheckConstraint(
            "kind IN ('fact', 'statistic', 'pricing', 'opinion', 'comparison')",
            name=op.f("ck_claims_kind_valid"),
        ),
        sa.CheckConstraint(
            "status IN ('verified', 'unverified', 'contradicted', 'stale')",
            name=op.f("ck_claims_status_valid"),
        ),
        sa.CheckConstraint(
            "confidence IN ('high', 'medium', 'low')", name=op.f("ck_claims_confidence_valid")
        ),
        sa.CheckConstraint(
            "best_tier IN ('T1', 'T2', 'T3', 'T4')", name=op.f("ck_claims_best_tier_valid")
        ),
        sa.CheckConstraint(
            "char_length(statement) BETWEEN 1 AND 600", name=op.f("ck_claims_statement_length")
        ),
        _run_fk("claims"),
        _claim_fk("claims", "merged_into", "SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_claims")),
        sa.UniqueConstraint("run_id", "idem_key", name="uq_claims_run_idem_key"),
    )
    op.create_index(op.f("ix_claims_run_id"), "claims", ["run_id"])
    op.create_index(op.f("ix_claims_merged_into"), "claims", ["merged_into"])

    op.create_table(
        "claim_sources",
        sa.Column("claim_id", sa.UUID(), nullable=False),
        sa.Column("snapshot_id", sa.String(64), nullable=False),
        sa.Column("source_id", sa.UUID(), nullable=True),
        sa.Column("paragraphs", pg.ARRAY(sa.Integer()), nullable=False),
        sa.Column("cited_text", sa.Text(), nullable=False),
        sa.Column("start_char", sa.Integer(), nullable=True),
        sa.Column("end_char", sa.Integer(), nullable=True),
        sa.Column("match_score", sa.Integer(), server_default="0", nullable=False),
        sa.Column("verified", sa.Boolean(), server_default="false", nullable=False),
        _uuid_pk(),
        sa.CheckConstraint(
            "cardinality(paragraphs) BETWEEN 1 AND 5",
            name=op.f("ck_claim_sources_paragraphs_count"),
        ),
        sa.CheckConstraint(
            "char_length(cited_text) BETWEEN 1 AND 400",
            name=op.f("ck_claim_sources_cited_text_length"),
        ),
        sa.CheckConstraint(
            "match_score BETWEEN 0 AND 100", name=op.f("ck_claim_sources_match_score_range")
        ),
        _claim_fk("claim_sources", "claim_id"),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["snapshots.id"],
            name=op.f("fk_claim_sources_snapshot_id_snapshots"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["sources.id"],
            name=op.f("fk_claim_sources_source_id_sources"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_claim_sources")),
        sa.UniqueConstraint("claim_id", "snapshot_id", name="uq_claim_sources_claim_snapshot"),
    )
    op.create_index(op.f("ix_claim_sources_claim_id"), "claim_sources", ["claim_id"])
    op.create_index(op.f("ix_claim_sources_snapshot_id"), "claim_sources", ["snapshot_id"])
    op.create_index(op.f("ix_claim_sources_source_id"), "claim_sources", ["source_id"])

    op.create_table(
        "contradictions",
        sa.Column("run_id", sa.UUID(), nullable=False),
        sa.Column("claim_a_id", sa.UUID(), nullable=False),
        sa.Column("claim_b_id", sa.UUID(), nullable=False),
        sa.Column("mission", sa.String(1), nullable=True),
        sa.Column("reason", sa.String(300), nullable=False),
        sa.Column("detected_by", sa.String(5), nullable=False),
        sa.Column("status", sa.String(20), server_default="open", nullable=False),
        _uuid_pk(),
        *_stamps(),
        sa.CheckConstraint(
            "status IN ('open', 'resolved', 'accepted')",
            name=op.f("ck_contradictions_status_valid"),
        ),
        sa.CheckConstraint(
            "detected_by IN ('rule', 'model')", name=op.f("ck_contradictions_detected_by_valid")
        ),
        sa.CheckConstraint("claim_a_id < claim_b_id", name=op.f("ck_contradictions_ordered_pair")),
        _run_fk("contradictions"),
        _claim_fk("contradictions", "claim_a_id"),
        _claim_fk("contradictions", "claim_b_id"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_contradictions")),
        sa.UniqueConstraint(
            "run_id", "claim_a_id", "claim_b_id", name="uq_contradictions_run_pair"
        ),
    )
    op.create_index(op.f("ix_contradictions_run_id"), "contradictions", ["run_id"])
    op.create_index(op.f("ix_contradictions_claim_a_id"), "contradictions", ["claim_a_id"])
    op.create_index(op.f("ix_contradictions_claim_b_id"), "contradictions", ["claim_b_id"])

    #: Per-scout budget shares chosen by the user before research starts (D15, TC-M4.6).
    op.add_column("runs", sa.Column("research_budget_shares", pg.JSONB(), nullable=True))
    _events(", " + _in(_NEW))
    op.execute(
        sa.text(
            "UPDATE artifact_versions v SET content = CAST(:c AS jsonb), schema_version = '1.0' "
            "FROM artifacts a WHERE a.id = v.artifact_id AND a.kind = 'research_findings' "
            "AND v.schema_version = '0.1'"
        ).bindparams(c=_LEGACY_FINDINGS)
    )


def downgrade() -> None:
    op.execute(f"DELETE FROM run_events WHERE type IN ({_in(_NEW)})")  # noqa: S608 - constants
    _events("")
    op.execute(
        sa.text(
            "UPDATE artifact_versions v SET content = CAST(:c AS jsonb), schema_version = '0.1' "
            "FROM artifacts a WHERE a.id = v.artifact_id AND a.kind = 'research_findings'"
        ).bindparams(c='{"schema_version": "0.1", "findings": []}')
    )
    op.drop_column("runs", "research_budget_shares")
    op.drop_table("contradictions")
    op.drop_table("claim_sources")
    op.drop_table("claims")
    op.drop_table("research_missions")

    # The M1/M3 placeholder shapes, as 0002 and 0007 left them.
    op.create_table(
        "claims",
        sa.Column("run_id", sa.UUID(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("topic", sa.String(100), nullable=True),
        sa.Column("verification", sa.String(20), server_default="unverified", nullable=False),
        _uuid_pk(),
        *_stamps(),
        sa.CheckConstraint(
            "verification IN ('unverified', 'supported', 'partly_supported', 'not_supported', "
            "'unavailable')",
            name=op.f("ck_claims_verification_valid"),
        ),
        _run_fk("claims"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_claims")),
    )
    op.create_index(op.f("ix_claims_run_id"), "claims", ["run_id"])
    op.create_table(
        "contradictions",
        sa.Column("run_id", sa.UUID(), nullable=False),
        sa.Column("claim_a_id", sa.UUID(), nullable=False),
        sa.Column("claim_b_id", sa.UUID(), nullable=True),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), server_default="open", nullable=False),
        _uuid_pk(),
        *_stamps(),
        sa.CheckConstraint(
            "status IN ('open', 'resolved', 'accepted')",
            name=op.f("ck_contradictions_status_valid"),
        ),
        _claim_fk("contradictions", "claim_a_id"),
        _claim_fk("contradictions", "claim_b_id"),
        _run_fk("contradictions"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_contradictions")),
    )
    op.create_index(op.f("ix_contradictions_claim_a_id"), "contradictions", ["claim_a_id"])
    op.create_index(op.f("ix_contradictions_claim_b_id"), "contradictions", ["claim_b_id"])
    op.create_index(op.f("ix_contradictions_run_id"), "contradictions", ["run_id"])
    op.create_table(
        "claim_sources",
        sa.Column("claim_id", sa.UUID(), nullable=False),
        sa.Column("snapshot_id", sa.String(64), nullable=False),
        sa.Column("paragraph", sa.Integer(), nullable=True),
        sa.Column("cited_text", sa.Text(), nullable=False),
        sa.Column("start_char", sa.Integer(), nullable=True),
        sa.Column("end_char", sa.Integer(), nullable=True),
        _uuid_pk(),
        _claim_fk("claim_sources", "claim_id"),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["snapshots.id"],
            name=op.f("fk_claim_sources_snapshot_id_snapshots"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_claim_sources")),
    )
    op.create_index(op.f("ix_claim_sources_claim_id"), "claim_sources", ["claim_id"])
    op.create_index(op.f("ix_claim_sources_snapshot_id"), "claim_sources", ["snapshot_id"])

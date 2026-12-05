"""retrieval layer: content-addressed snapshots, shared source cache, search ledger (M3 P0)

Reshapes the M1 placeholder tables ``sources``, ``snapshots`` and ``claim_sources`` (never written
before M3) into the ADR-014 design, adds ``snapshot_paragraphs``, ``run_sources`` and
``search_calls``, a per-run fetch budget, credential kinds and three event types.

Revision ID: 0007_retrieval
Revises: 0006_auto_confirm_brief
Create Date: 2026-12-05 20:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_retrieval"
down_revision: str | None = "0006_auto_confirm_brief"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_EVENTS = (
    "'run_created', 'stage_started', 'progress', 'stage_completed', 'gate_waiting', "
    "'gate_decided', 'cost_update', 'paused', 'resumed', 'cancelled', 'failed', 'retrying', "
    "'error', 'delivered', 'input_added', 'questions_ready', 'answers_saved', 'brief_ready', "
    "'brief_edited', 'brief_confirmed', 'size_changed'"
)
_NEW_EVENTS = ", 'source_added', 'fetch_refused', 'budget_exhausted'"
_EVENT_CHECK = "ck_run_events_type_valid"


def _events(extra: str) -> None:
    op.drop_constraint(op.f(_EVENT_CHECK), "run_events", type_="check")
    op.create_check_constraint(op.f(_EVENT_CHECK), "run_events", f"type IN ({_EVENTS}{extra})")


def _now() -> sa.Column[sa.DateTime]:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def _uuid_pk() -> sa.Column[sa.UUID]:
    return sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False)


def upgrade() -> None:
    # The placeholders hold no data before M3; drop and rebuild them.
    op.drop_table("claim_sources")
    op.drop_table("snapshots")
    op.drop_table("sources")

    op.create_table(
        "snapshots",
        sa.Column("id", sa.String(64), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("word_count", sa.Integer(), nullable=False),
        _now(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_snapshots")),
        sa.CheckConstraint("id ~ '^[0-9a-f]{64}$'", name=op.f("ck_snapshots_id_is_sha256")),
    )
    op.create_table(
        "snapshot_paragraphs",
        sa.Column("snapshot_id", sa.String(64), nullable=False),
        sa.Column("n", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("char_start", sa.Integer(), nullable=False),
        sa.Column("char_end", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["snapshots.id"],
            name=op.f("fk_snapshot_paragraphs_snapshot_id_snapshots"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("snapshot_id", "n", name=op.f("pk_snapshot_paragraphs")),
    )
    op.create_table(
        "sources",
        sa.Column("url", sa.String(2048), nullable=False),
        sa.Column("normalised_url", sa.String(2048), nullable=False),
        sa.Column("final_url", sa.String(2048), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(500), nullable=True),
        sa.Column("author", sa.String(300), nullable=True),
        sa.Column("published_at", sa.Date(), nullable=True),
        sa.Column("date_source", sa.String(10), server_default="unknown", nullable=False),
        sa.Column("extractor", sa.String(30), nullable=True),
        sa.Column("tier", sa.String(2), server_default="T4", nullable=False),
        sa.Column("tier_rule", sa.String(200), server_default="", nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("reason", sa.String(40), nullable=True),
        sa.Column("snapshot_id", sa.String(64), nullable=True),
        _uuid_pk(),
        _now(),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("tier IN ('T1', 'T2', 'T3', 'T4')", name=op.f("ck_sources_tier_valid")),
        sa.CheckConstraint("status IN ('ok', 'unavailable')", name=op.f("ck_sources_status_valid")),
        sa.CheckConstraint(
            "date_source IN ('json_ld', 'meta', 'time_tag', 'htmldate', 'unknown')",
            name=op.f("ck_sources_date_source_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["snapshots.id"],
            name=op.f("fk_sources_snapshot_id_snapshots"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sources")),
    )
    op.create_index(op.f("ix_sources_snapshot_id"), "sources", ["snapshot_id"])
    op.create_index(
        "ix_sources_normalised_url_fetched_at", "sources", ["normalised_url", "fetched_at"]
    )
    op.create_table(
        "run_sources",
        sa.Column("run_id", sa.UUID(), nullable=False),
        sa.Column("source_id", sa.UUID(), nullable=False),
        sa.Column("normalised_url", sa.String(2048), nullable=False),
        sa.Column("cached", sa.Boolean(), server_default="false", nullable=False),
        _uuid_pk(),
        _now(),
        sa.ForeignKeyConstraint(
            ["run_id"], ["runs.id"], name=op.f("fk_run_sources_run_id_runs"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["sources.id"],
            name=op.f("fk_run_sources_source_id_sources"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_run_sources")),
        sa.UniqueConstraint("run_id", "normalised_url", name="uq_run_sources_run_url"),
    )
    op.create_index(op.f("ix_run_sources_run_id"), "run_sources", ["run_id"])
    op.create_index(op.f("ix_run_sources_source_id"), "run_sources", ["source_id"])
    op.create_table(
        "claim_sources",
        sa.Column("claim_id", sa.UUID(), nullable=False),
        sa.Column("snapshot_id", sa.String(64), nullable=False),
        sa.Column("paragraph", sa.Integer(), nullable=True),
        sa.Column("cited_text", sa.Text(), nullable=False),
        sa.Column("start_char", sa.Integer(), nullable=True),
        sa.Column("end_char", sa.Integer(), nullable=True),
        _uuid_pk(),
        sa.ForeignKeyConstraint(
            ["claim_id"],
            ["claims.id"],
            name=op.f("fk_claim_sources_claim_id_claims"),
            ondelete="CASCADE",
        ),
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
    op.create_table(
        "search_calls",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("run_id", sa.UUID(), nullable=True),
        sa.Column("provider", sa.String(30), nullable=False),
        sa.Column("query_sha256", sa.String(64), nullable=False),
        sa.Column("result_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("latency_ms", sa.Integer(), server_default="0", nullable=False),
        sa.Column("cost_usd", sa.Numeric(12, 6), server_default="0", nullable=False),
        sa.Column("ok", sa.Boolean(), nullable=False),
        sa.Column("fallback_reason", sa.String(60), nullable=True),
        _uuid_pk(),
        _now(),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_search_calls_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["runs.id"], name=op.f("fk_search_calls_run_id_runs"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_search_calls")),
    )
    op.create_index(op.f("ix_search_calls_user_id"), "search_calls", ["user_id"])
    op.create_index(op.f("ix_search_calls_run_id"), "search_calls", ["run_id"])

    op.add_column(
        "runs", sa.Column("fetch_budget", sa.Integer(), server_default="150", nullable=False)
    )
    op.add_column(
        "runs", sa.Column("fetches_used", sa.Integer(), server_default="0", nullable=False)
    )
    op.add_column(
        "runs",
        sa.Column("js_renderer_opt_in", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_runs_fetch_budget_range"), "runs", "fetch_budget BETWEEN 0 AND 1000"
    )
    op.create_check_constraint(
        op.f("ck_runs_fetches_used_nonnegative"), "runs", "fetches_used >= 0"
    )
    op.add_column(
        "provider_credentials",
        sa.Column("kind", sa.String(10), server_default="model", nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_provider_credentials_kind_valid"),
        "provider_credentials",
        "kind IN ('model', 'search', 'extract')",
    )
    _events(_NEW_EVENTS)


def downgrade() -> None:
    op.execute(
        "DELETE FROM run_events WHERE type IN ('source_added', 'fetch_refused', 'budget_exhausted')"
    )
    _events("")
    op.execute("DELETE FROM provider_credentials WHERE kind <> 'model'")
    op.drop_constraint(
        op.f("ck_provider_credentials_kind_valid"), "provider_credentials", type_="check"
    )
    op.drop_column("provider_credentials", "kind")
    op.drop_constraint(op.f("ck_runs_fetches_used_nonnegative"), "runs", type_="check")
    op.drop_constraint(op.f("ck_runs_fetch_budget_range"), "runs", type_="check")
    op.drop_column("runs", "js_renderer_opt_in")
    op.drop_column("runs", "fetches_used")
    op.drop_column("runs", "fetch_budget")
    op.drop_table("search_calls")
    op.drop_table("claim_sources")
    op.drop_table("run_sources")
    op.drop_table("sources")
    op.drop_table("snapshot_paragraphs")
    op.drop_table("snapshots")

    # The M1 placeholders, as 0002 created them (retrieved data is not kept on downgrade).
    op.create_table(
        "sources",
        sa.Column("run_id", sa.UUID(), nullable=False),
        sa.Column("url", sa.String(length=2048), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=True),
        sa.Column("tier", sa.String(length=20), server_default="unknown", nullable=False),
        _uuid_pk(),
        _now(),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "tier IN ('primary', 'secondary', 'community', 'unknown')",
            name=op.f("ck_sources_tier_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["runs.id"], name=op.f("fk_sources_run_id_runs"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sources")),
        sa.UniqueConstraint("run_id", "url", name="uq_sources_run_url"),
    )
    op.create_index(op.f("ix_sources_run_id"), "sources", ["run_id"])
    op.create_table(
        "snapshots",
        sa.Column("source_id", sa.UUID(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("content_sha256", sa.String(length=64), nullable=False),
        sa.Column("text_content", sa.Text(), nullable=False),
        _uuid_pk(),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["sources.id"],
            name=op.f("fk_snapshots_source_id_sources"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_snapshots")),
    )
    op.create_index(op.f("ix_snapshots_source_id"), "snapshots", ["source_id"])
    op.create_table(
        "claim_sources",
        sa.Column("claim_id", sa.UUID(), nullable=False),
        sa.Column("snapshot_id", sa.UUID(), nullable=False),
        sa.Column("cited_text", sa.Text(), nullable=False),
        sa.Column("start_char", sa.Integer(), nullable=True),
        sa.Column("end_char", sa.Integer(), nullable=True),
        _uuid_pk(),
        sa.ForeignKeyConstraint(
            ["claim_id"],
            ["claims.id"],
            name=op.f("fk_claim_sources_claim_id_claims"),
            ondelete="CASCADE",
        ),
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

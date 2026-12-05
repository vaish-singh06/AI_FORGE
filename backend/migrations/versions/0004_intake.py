"""intake: run inputs, user-input states, brief artifacts (M2 P0, ADR-013)

Revision ID: 0004_intake
Revises: 0003_provider_credentials
Create Date: 2026-12-05 12:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_intake"
down_revision: str | None = "0003_provider_credentials"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# (table, constraint, new condition, old condition). Literal copies: migrations stay frozen.
CHECKS = [
    (
        "runs",
        "ck_runs_state_valid",
        "state IN ('Draft', 'Clarifying', 'AwaitingAnswers', 'Briefing', 'AwaitingBrief', 'Researching', 'Synthesising', 'AwaitingGateA', 'Designing', 'AwaitingGateB', 'Documenting', 'Planning', 'Provisioning', 'AwaitingGateC', 'Exporting', 'Delivered', 'Paused', 'Failed', 'Cancelled')",
        "state IN ('Draft', 'Clarifying', 'Researching', 'Synthesising', 'AwaitingGateA', 'Designing', 'AwaitingGateB', 'Documenting', 'Planning', 'Provisioning', 'AwaitingGateC', 'Exporting', 'Delivered', 'Paused', 'Failed', 'Cancelled')",
    ),
    (
        "runs",
        "ck_runs_resume_state_valid",
        "resume_state IN ('Draft', 'Clarifying', 'AwaitingAnswers', 'Briefing', 'AwaitingBrief', 'Researching', 'Synthesising', 'AwaitingGateA', 'Designing', 'AwaitingGateB', 'Documenting', 'Planning', 'Provisioning', 'AwaitingGateC', 'Exporting', 'Delivered', 'Paused', 'Failed', 'Cancelled')",
        "resume_state IN ('Draft', 'Clarifying', 'Researching', 'Synthesising', 'AwaitingGateA', 'Designing', 'AwaitingGateB', 'Documenting', 'Planning', 'Provisioning', 'AwaitingGateC', 'Exporting', 'Delivered', 'Paused', 'Failed', 'Cancelled')",
    ),
    (
        "runs",
        "ck_runs_paused_reason_valid",
        "paused_reason IN ('budget', 'user', 'error', 'idle')",
        "paused_reason IN ('budget', 'user', 'error')",
    ),
    (
        "artifacts",
        "ck_artifacts_kind_valid",
        "kind IN ('intake_brief', 'clarification_set', 'idea_brief', 'research_findings', 'research_dossier', 'design_options', 'document_suite', 'implementation_plan', 'service_runbook', 'export_manifest')",
        "kind IN ('intake_brief', 'research_findings', 'research_dossier', 'design_options', 'document_suite', 'implementation_plan', 'service_runbook', 'export_manifest')",
    ),
    (
        "jobs",
        "ck_jobs_stage_valid",
        "stage IN ('Clarifying', 'Briefing', 'Researching', 'Synthesising', 'Designing', 'Documenting', 'Planning', 'Provisioning', 'Exporting')",
        "stage IN ('Clarifying', 'Researching', 'Synthesising', 'Designing', 'Documenting', 'Planning', 'Provisioning', 'Exporting')",
    ),
    (
        "run_events",
        "ck_run_events_type_valid",
        "type IN ('run_created', 'stage_started', 'progress', 'stage_completed', 'gate_waiting', 'gate_decided', 'cost_update', 'paused', 'resumed', 'cancelled', 'failed', 'retrying', 'error', 'delivered', 'input_added', 'questions_ready', 'answers_saved', 'brief_ready', 'brief_edited', 'brief_confirmed')",
        "type IN ('run_created', 'stage_started', 'progress', 'stage_completed', 'gate_waiting', 'gate_decided', 'cost_update', 'paused', 'resumed', 'cancelled', 'failed', 'retrying', 'error', 'delivered')",
    ),
]


def _swap(use_new: bool) -> None:
    for table, name, new, old in CHECKS:
        # op.f(): the name is final; the naming convention must not prefix it again.
        op.drop_constraint(op.f(name), table, type_="check")
        op.create_check_constraint(op.f(name), table, new if use_new else old)


def upgrade() -> None:
    op.create_table(
        "run_inputs",
        sa.Column("run_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("name", sa.String(length=200), server_default="", nullable=False),
        sa.Column("url", sa.String(length=2000), nullable=True),
        sa.Column("media_type", sa.String(length=100), nullable=True),
        sa.Column("size_bytes", sa.Integer(), server_default="0", nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=True),
        sa.Column("text", sa.Text(), server_default="", nullable=False),
        sa.Column("status", sa.String(length=10), server_default="ready", nullable=False),
        sa.Column("error", sa.String(length=500), nullable=True),
        sa.Column("truncated", sa.Boolean(), server_default="false", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "kind IN ('text', 'link', 'file')", name=op.f("ck_run_inputs_kind_valid")
        ),
        sa.CheckConstraint(
            "status IN ('ready', 'refused')", name=op.f("ck_run_inputs_status_valid")
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["runs.id"], name=op.f("fk_run_inputs_run_id_runs"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_run_inputs")),
    )
    op.create_index("ix_run_inputs_run_created", "run_inputs", ["run_id", "created_at"])
    op.add_column(
        "runs", sa.Column("last_user_activity_at", sa.DateTime(timezone=True), nullable=True)
    )
    _swap(use_new=True)


def downgrade() -> None:
    # Rows using the new values must go first, or the old constraints cannot be restored.
    op.execute(
        "DELETE FROM runs WHERE state IN ('AwaitingAnswers', 'Briefing', 'AwaitingBrief')"
        " OR resume_state IN ('AwaitingAnswers', 'Briefing', 'AwaitingBrief')"
    )
    op.execute("UPDATE runs SET paused_reason = 'user' WHERE paused_reason = 'idle'")
    op.execute("DELETE FROM jobs WHERE stage = 'Briefing'")
    op.execute(
        "DELETE FROM run_events WHERE type IN ('input_added', 'questions_ready', 'answers_saved',"
        " 'brief_ready', 'brief_edited', 'brief_confirmed')"
    )
    op.execute("DELETE FROM artifacts WHERE kind IN ('clarification_set', 'idea_brief')")
    _swap(use_new=False)
    op.drop_column("runs", "last_user_activity_at")
    op.drop_index("ix_run_inputs_run_created", table_name="run_inputs")
    op.drop_table("run_inputs")

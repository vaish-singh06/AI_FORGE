"""size override: the user's chosen idea size for a run (M2 P3, D10)

Revision ID: 0005_size_override
Revises: 0004_intake
Create Date: 2026-12-05 14:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_size_override"
down_revision: str | None = "0004_intake"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_EVENTS = (
    "'run_created', 'stage_started', 'progress', 'stage_completed', 'gate_waiting', "
    "'gate_decided', 'cost_update', 'paused', 'resumed', 'cancelled', 'failed', 'retrying', "
    "'error', 'delivered', 'input_added', 'questions_ready', 'answers_saved', 'brief_ready', "
    "'brief_edited', 'brief_confirmed'"
)
_EVENT_CHECK = "ck_run_events_type_valid"


def _events(extra: str) -> None:
    op.drop_constraint(op.f(_EVENT_CHECK), "run_events", type_="check")
    op.create_check_constraint(op.f(_EVENT_CHECK), "run_events", f"type IN ({_EVENTS}{extra})")


def upgrade() -> None:
    op.add_column("runs", sa.Column("size_override", sa.String(1), nullable=True))
    op.create_check_constraint(
        op.f("ck_runs_size_override_valid"), "runs", "size_override IN ('S', 'M', 'L')"
    )
    _events(", 'size_changed'")


def downgrade() -> None:
    op.execute("DELETE FROM run_events WHERE type = 'size_changed'")
    _events("")
    op.drop_constraint(op.f("ck_runs_size_override_valid"), "runs", type_="check")
    op.drop_column("runs", "size_override")

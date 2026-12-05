"""auto-confirm brief: "Skip all, use defaults" confirms the brief in one click (M2, AC-M2.8)

Revision ID: 0006_auto_confirm_brief
Revises: 0005_size_override
Create Date: 2026-12-05 18:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_auto_confirm_brief"
down_revision: str | None = "0005_size_override"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "runs",
        sa.Column("auto_confirm_brief", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("runs", "auto_confirm_brief")

"""US-38: monthly AI budget top-ups and the 80% warning marker.

Revision ID: 0021_ai_budget_topups
Revises: 0020_department_hod
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0021_ai_budget_topups"
down_revision = "0020_department_hod"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "ai_monthly_spend",
        sa.Column("topup_inr", sa.Numeric(14, 2), nullable=False, server_default="0"),
    )
    op.add_column(
        "ai_monthly_spend", sa.Column("warned_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("ai_monthly_spend", "warned_at")
    op.drop_column("ai_monthly_spend", "topup_inr")

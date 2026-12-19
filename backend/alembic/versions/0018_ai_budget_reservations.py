"""US-37: reserve estimated AI cost before calling the provider.

Revision ID: 0018_ai_budget_reservations
Revises: 0017_ai_budgets
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0018_ai_budget_reservations"
down_revision = "0017_ai_budgets"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "ai_monthly_spend",
        sa.Column("reserved_inr", sa.Numeric(14, 4), nullable=False, server_default="0"),
    )
    op.add_column("generation_jobs", sa.Column("reserved_inr", sa.Numeric(12, 4), nullable=True))
    # The stale-reservation sweep looks for running jobs by age.
    op.create_index("ix_generation_jobs_status_created", "generation_jobs", ["status", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_generation_jobs_status_created", table_name="generation_jobs")
    op.drop_column("generation_jobs", "reserved_inr")
    op.drop_column("ai_monthly_spend", "reserved_inr")

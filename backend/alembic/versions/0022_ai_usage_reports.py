"""US-39: AI usage reports (job course, platform budget for the global library).

Revision ID: 0022_ai_usage_reports
Revises: 0021_ai_budget_topups
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0022_ai_usage_reports"
down_revision = "0021_ai_budget_topups"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("generation_jobs", sa.Column("course_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_generation_jobs_course_id", "generation_jobs", "courses", ["course_id"], ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_generation_jobs_inst_month", "generation_jobs", ["institution_id", "spend_month"])
    op.add_column(
        "ai_platform_settings", sa.Column("global_monthly_budget_inr", sa.Numeric(12, 2), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("ai_platform_settings", "global_monthly_budget_inr")
    op.drop_index("ix_generation_jobs_inst_month", table_name="generation_jobs")
    op.drop_constraint("fk_generation_jobs_course_id", "generation_jobs", type_="foreignkey")
    op.drop_column("generation_jobs", "course_id")

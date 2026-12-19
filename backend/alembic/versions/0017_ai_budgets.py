"""US-36: monthly AI budget per college, model prices and monthly spend.

Revision ID: 0017_ai_budgets
Revises: 0016_offering_registration_mode
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0017_ai_budgets"
down_revision = "0016_offering_registration_mode"
branch_labels = None
depends_on = None

# Platform default for new colleges until the Super Admin changes it.
INITIAL_DEFAULT_BUDGET = "1000.00"


def upgrade() -> None:
    op.create_table(
        "ai_platform_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("default_college_budget_inr", sa.Numeric(12, 2), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_by_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.execute(
        "INSERT INTO ai_platform_settings (id, default_college_budget_inr) "
        f"VALUES (1, {INITIAL_DEFAULT_BUDGET})"
    )

    op.create_table(
        "ai_model_prices",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("model", sa.String(128), nullable=False),
        sa.Column("input_inr_per_million", sa.Numeric(12, 4), nullable=False),
        sa.Column("output_inr_per_million", sa.Numeric(12, 4), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "updated_by_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.UniqueConstraint("provider", "model", name="uq_ai_model_price"),
    )

    op.create_table(
        "ai_monthly_spend",
        sa.Column(
            "institution_id",
            sa.Integer(),
            sa.ForeignKey("institutions.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("month", sa.Date(), primary_key=True),
        sa.Column("spent_inr", sa.Numeric(14, 4), nullable=False, server_default="0"),
        sa.Column("job_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.add_column(
        "institutions", sa.Column("ai_monthly_budget_inr", sa.Numeric(12, 2), nullable=True)
    )
    op.execute(f"UPDATE institutions SET ai_monthly_budget_inr = {INITIAL_DEFAULT_BUDGET}")

    op.add_column("generation_jobs", sa.Column("input_tokens", sa.Integer(), nullable=True))
    op.add_column("generation_jobs", sa.Column("output_tokens", sa.Integer(), nullable=True))
    op.add_column("generation_jobs", sa.Column("cost_inr", sa.Numeric(12, 4), nullable=True))
    op.add_column("generation_jobs", sa.Column("spend_month", sa.Date(), nullable=True))


def downgrade() -> None:
    op.drop_column("generation_jobs", "spend_month")
    op.drop_column("generation_jobs", "cost_inr")
    op.drop_column("generation_jobs", "output_tokens")
    op.drop_column("generation_jobs", "input_tokens")
    op.drop_column("institutions", "ai_monthly_budget_inr")
    op.drop_table("ai_monthly_spend")
    op.drop_table("ai_model_prices")
    op.drop_table("ai_platform_settings")

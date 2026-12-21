"""US-56: per-minute API request stats and sent ops alerts.

Revision ID: 0025_observability
Revises: 0024_last_college
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0025_observability"
down_revision = "0024_last_college"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "api_minute_stats",
        sa.Column("minute", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("requests", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("errors", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_table(
        "ops_alerts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("fired_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("detail", sa.JSON(), nullable=False),
        sa.Column("delivered", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_ops_alerts_kind_fired", "ops_alerts", ["kind", "fired_at"])


def downgrade() -> None:
    op.drop_index("ix_ops_alerts_kind_fired", table_name="ops_alerts")
    op.drop_table("ops_alerts")
    op.drop_table("api_minute_stats")

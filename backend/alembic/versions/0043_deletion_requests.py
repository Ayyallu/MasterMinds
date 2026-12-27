"""US-105 (2026-12-27): people ask their college to delete their account.

Revision ID: 0043_deletion_requests
Revises: 0042_college_reports
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0043_deletion_requests"
down_revision = "0042_college_reports"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "deletion_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("institution_id", sa.Integer(), sa.ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decided_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reason", sa.String(500), nullable=True),
    )
    op.create_index(
        "uq_deletion_request_open", "deletion_requests", ["user_id", "institution_id"],
        unique=True, postgresql_where=sa.text("status = 'open'"),
    )
    op.create_index("ix_deletion_requests_college", "deletion_requests", ["institution_id", "status", "created_at"])
    op.add_column("institutions", sa.Column("records_kept_years", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("institutions", "records_kept_years")
    op.drop_table("deletion_requests")

"""US-57 (2026-12-24): choose a new password after an administrator reset.

Revision ID: 0034_must_change_password
Revises: 0033_integrity_events
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0034_must_change_password"
down_revision = "0033_integrity_events"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("must_change_password", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("users", "must_change_password")

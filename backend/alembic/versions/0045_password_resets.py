"""US-58 (2026-12-27): reset the passwords of a whole college.

Revision ID: 0045_password_resets
Revises: 0044_push_messages
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0045_password_resets"
down_revision = "0044_push_messages"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "password_resets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("institution_id", sa.Integer(), sa.ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("actor_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("scope", sa.String(16), nullable=False),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("idempotency_key", sa.String(64), nullable=False),
        sa.Column("counts", sa.JSON(), nullable=False),
        sa.Column("link_user_ids", sa.JSON(), nullable=False),
        sa.Column("links_downloaded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("institution_id", "idempotency_key", name="uq_password_resets_key"),
    )


def downgrade() -> None:
    # The older code does not know this kind of email.
    op.execute("DELETE FROM notifications WHERE kind = 'password_reset_bulk'")
    op.drop_table("password_resets")

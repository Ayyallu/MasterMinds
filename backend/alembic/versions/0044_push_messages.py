"""US-104 (2026-12-27): messages on the phone, next to the emails.

Revision ID: 0044_push_messages
Revises: 0043_deletion_requests
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0044_push_messages"
down_revision = "0043_deletion_requests"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "push_devices",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("device_id", sa.String(255), nullable=False),
        sa.Column("kinds", sa.JSON(), nullable=False),
        sa.Column("language", sa.String(8), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("device_id", name="uq_push_device"),
    )
    op.create_index("ix_push_devices_user_id", "push_devices", ["user_id"])
    op.add_column("notifications", sa.Column("channel", sa.String(8), nullable=False, server_default="email"))


def downgrade() -> None:
    # The older code would send these as emails, a second time.
    op.execute("DELETE FROM notifications WHERE channel <> 'email'")
    op.drop_column("notifications", "channel")
    op.drop_table("push_devices")

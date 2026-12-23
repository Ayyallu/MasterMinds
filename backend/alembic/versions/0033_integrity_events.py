"""US-18 / gap #10 (2026-12-23): attempt integrity events.

Revision ID: 0033_integrity_events
Revises: 0032_accommodations
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0033_integrity_events"
down_revision = "0032_accommodations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "attempt_integrity_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("attempt_id", sa.Integer(), sa.ForeignKey("exam_attempts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("institution_id", sa.Integer(), sa.ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("duration_seconds", sa.Integer(), nullable=True),
        sa.Column("ip", sa.String(64), nullable=True),
        sa.Column("user_agent", sa.String(255), nullable=True),
        sa.Column("client_event_id", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_attempt_integrity_events_attempt_id", "attempt_integrity_events", ["attempt_id"])
    op.create_index("ix_attempt_integrity_events_institution_id", "attempt_integrity_events", ["institution_id"])
    op.create_index("uq_integrity_client_event", "attempt_integrity_events", ["attempt_id", "client_event_id"], unique=True)


def downgrade() -> None:
    op.drop_table("attempt_integrity_events")

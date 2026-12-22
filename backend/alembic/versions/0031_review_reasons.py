"""Gap #3 (2026-12-22): reasons when an exam or question is sent back.

Revision ID: 0031_review_reasons
Revises: 0030_notifications
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0031_review_reasons"
down_revision = "0030_notifications"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("exams", sa.Column("rejection_reason", sa.Text(), nullable=True))
    op.add_column("exams", sa.Column("rejected_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("question_versions", sa.Column("review_note", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("question_versions", "review_note")
    op.drop_column("exams", "rejected_at")
    op.drop_column("exams", "rejection_reason")

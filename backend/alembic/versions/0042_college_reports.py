"""US-81 (2026-12-27): students also report chatbot answers about the college.

A report without a course is about the college itself.

Revision ID: 0042_college_reports
Revises: 0041_chat_allowed
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0042_college_reports"
down_revision = "0041_chat_allowed"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("chat_reports", "course_id", existing_type=sa.Integer(), nullable=True)


def downgrade() -> None:
    if op.get_bind().scalar(sa.text("SELECT 1 FROM chat_reports WHERE course_id IS NULL LIMIT 1")):
        raise RuntimeError("chat_reports holds reports about the college; remove them before downgrading")
    op.alter_column("chat_reports", "course_id", existing_type=sa.Integer(), nullable=False)

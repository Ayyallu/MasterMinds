"""US-64 (2026-12-24): students report chatbot answers, faculty correct them.

Revision ID: 0039_chat_reports
Revises: 0038_chat_threads
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0039_chat_reports"
down_revision = "0038_chat_threads"
branch_labels = None
depends_on = None


def _ref(column: str, target: str, *, keep: bool = False) -> sa.Column:
    rule = "SET NULL" if keep else "CASCADE"
    return sa.Column(column, sa.Integer(), sa.ForeignKey(target, ondelete=rule), nullable=keep)


def upgrade() -> None:
    op.create_table(
        "chat_reports",
        sa.Column("id", sa.Integer(), primary_key=True),
        _ref("institution_id", "institutions.id"),
        _ref("course_id", "courses.id"),
        _ref("user_id", "users.id"),
        _ref("turn_id", "chat_turns.id", keep=True),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("sources", sa.JSON(), nullable=False),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("correction", sa.Text(), nullable=True),
        sa.Column("corrected_at", sa.DateTime(timezone=True), nullable=True),
        _ref("corrected_by_user_id", "users.id", keep=True),
        _ref("document_id", "documents.id", keep=True),
        sa.UniqueConstraint("turn_id", name="uq_chat_report_turn"),
    )
    op.create_index("ix_chat_reports_course", "chat_reports", ["institution_id", "course_id", "created_at"])
    op.create_index("ix_chat_reports_created", "chat_reports", ["created_at"])


def downgrade() -> None:
    op.drop_table("chat_reports")

"""US-60 (2026-12-24): students' chats with the course chatbot.

Revision ID: 0038_chat_threads
Revises: 0037_chat_limits
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0038_chat_threads"
down_revision = "0037_chat_limits"
branch_labels = None
depends_on = None


def _ref(column: str, target: str) -> sa.Column:
    return sa.Column(column, sa.Integer(), sa.ForeignKey(target, ondelete="CASCADE"), nullable=False)


def upgrade() -> None:
    op.create_table(
        "chat_threads",
        sa.Column("id", sa.Integer(), primary_key=True),
        _ref("institution_id", "institutions.id"),
        _ref("user_id", "users.id"),
        _ref("course_id", "courses.id"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_activity_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_chat_threads_owner", "chat_threads", ["user_id", "institution_id", "last_activity_at"])
    op.create_index("ix_chat_threads_activity", "chat_threads", ["last_activity_at"])
    op.create_table(
        "chat_turns",
        sa.Column("id", sa.Integer(), primary_key=True),
        _ref("thread_id", "chat_threads.id"),
        _ref("user_id", "users.id"),
        sa.Column("client_id", sa.String(64), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False, server_default=""),
        sa.Column("sources", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "client_id", name="uq_chat_turn_client"),
    )
    op.create_index("ix_chat_turns_thread", "chat_turns", ["thread_id", "id"])
    op.create_index("ix_chat_turns_status_created", "chat_turns", ["status", "created_at"])


def downgrade() -> None:
    op.drop_table("chat_turns")
    op.drop_table("chat_threads")

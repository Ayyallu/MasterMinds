"""US-124 and US-125 (2026-12-31): students practise by themselves, and try
their mistakes again.

Revision ID: 0052_self_practice
Revises: 0051_student_marks
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0052_self_practice"
down_revision = "0051_student_marks"
branch_labels = None
depends_on = None


def _ref(name: str, target: str, *, nullable: bool = False, ondelete: str = "CASCADE", **more) -> sa.Column:
    return sa.Column(name, sa.Integer(), sa.ForeignKey(f"{target}.id", ondelete=ondelete), nullable=nullable, **more)


def _time(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "practice_sessions",
        sa.Column("id", sa.Integer(), primary_key=True),
        _ref("institution_id", "institutions"),
        _ref("user_id", "users"),
        _ref("course_id", "courses"),
        sa.Column("client_id", sa.String(64), nullable=False),
        sa.Column("mistakes", sa.Boolean(), nullable=False),
        sa.Column("topic", sa.String(128), nullable=True),
        _ref("co_id", "course_outcomes", nullable=True, ondelete="SET NULL"),
        _time("created_at"),
        _time("finished_at", True),
        sa.UniqueConstraint("user_id", "client_id", name="uq_practice_session_client"),
    )
    op.create_index("ix_practice_sessions_owner", "practice_sessions", ["user_id", "institution_id", "id"])
    op.create_index("ix_practice_sessions_course", "practice_sessions", ["course_id"])
    op.create_table(
        "practice_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        _ref("session_id", "practice_sessions"),
        _ref("question_id", "questions"),
        _ref("question_version_id", "question_versions"),
        sa.Column("order_index", sa.Integer(), nullable=False),
        sa.Column("option_order", sa.JSON(), nullable=False),
        sa.Column("answer", sa.JSON(), nullable=True),
        sa.Column("correct", sa.Boolean(), nullable=True),
        _time("answered_at", True),
    )
    op.create_index("ix_practice_items_session", "practice_items", ["session_id", "order_index"])
    op.create_index("ix_practice_items_version", "practice_items", ["question_version_id"])
    op.create_table(
        "practice_mistakes",
        _ref("user_id", "users", primary_key=True, autoincrement=False),
        _ref("question_id", "questions", primary_key=True, autoincrement=False),
        _ref("institution_id", "institutions"),
        _ref("course_id", "courses"),
        _time("added_at"),
        sa.Column("right_on", sa.Date(), nullable=True),
    )
    op.create_index("ix_practice_mistakes_course", "practice_mistakes", ["user_id", "course_id"])


def downgrade() -> None:
    op.drop_table("practice_mistakes")
    op.drop_table("practice_items")
    op.drop_table("practice_sessions")

"""US-111 to US-113 (2026-12-30): paper import, live exam view, AI mark suggestions.

Revision ID: 0047_papers_live_marking
Revises: 0046_practice_tests
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0047_papers_live_marking"
down_revision = "0046_practice_tests"
branch_labels = None
depends_on = None


def _fk(target: str) -> sa.ForeignKey:
    return sa.ForeignKey(target, ondelete="CASCADE")


def upgrade() -> None:
    op.add_column("generation_jobs", sa.Column("kind", sa.String(16), nullable=False, server_default="questions"))
    op.add_column("institutions", sa.Column("ai_marking_enabled", sa.Boolean(), nullable=False,
                                            server_default=sa.false()))
    op.create_table(
        "paper_imports",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("institution_id", sa.Integer(), _fk("institutions.id"), nullable=False),
        sa.Column("course_id", sa.Integer(), _fk("courses.id"), nullable=False),
        sa.Column("user_id", sa.Integer(), _fk("users.id"), nullable=False),
        sa.Column("job_id", sa.Integer(), _fk("generation_jobs.id"), nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("questions", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_paper_imports_owner", "paper_imports", ["institution_id", "user_id"])
    op.create_index("ix_paper_imports_expires_at", "paper_imports", ["expires_at"])
    op.create_table(
        "attempt_signals",
        sa.Column("attempt_id", sa.Integer(), _fk("exam_attempts.id"), primary_key=True, autoincrement=False),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "mark_suggestions",
        sa.Column("answer_id", sa.Integer(), _fk("attempt_answers.id"), primary_key=True, autoincrement=False),
        sa.Column("marks", sa.Integer(), nullable=False),
        sa.Column("covered", sa.JSON(), nullable=False),
        sa.Column("missing", sa.JSON(), nullable=False),
        sa.Column("check_closely", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("mark_suggestions")
    op.drop_table("attempt_signals")
    op.drop_table("paper_imports")
    op.drop_column("institutions", "ai_marking_enabled")
    op.drop_column("generation_jobs", "kind")

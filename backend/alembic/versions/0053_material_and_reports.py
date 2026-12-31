"""US-126 and US-129 (2026-12-31): students read course files, and report
questions that look wrong.

Revision ID: 0053_material_and_reports
Revises: 0052_self_practice
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0053_material_and_reports"
down_revision = "0052_self_practice"
branch_labels = None
depends_on = None


def _ref(name: str, target: str, *, nullable: bool = False, ondelete: str = "CASCADE") -> sa.Column:
    return sa.Column(name, sa.Integer(), sa.ForeignKey(f"{target}.id", ondelete=ondelete), nullable=nullable)


def _time(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def upgrade() -> None:
    # Off for every file, also for those shared with the chatbot.
    with op.batch_alter_table("documents") as batch:
        batch.add_column(sa.Column("readable_by_students", sa.Boolean(), server_default=sa.false(), nullable=False))
        batch.add_column(_time("readable_at", True))
        batch.add_column(sa.Column("readable_by_user_id", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_documents_readable_by_user_id", "users", ["readable_by_user_id"], ["id"],
                                 ondelete="SET NULL")
    op.create_table(
        "question_reports",
        sa.Column("id", sa.Integer(), primary_key=True),
        _ref("institution_id", "institutions"),
        _ref("user_id", "users"),
        _ref("question_id", "questions"),
        _ref("question_version_id", "question_versions"),
        _ref("course_id", "courses", nullable=True),
        sa.Column("reason", sa.String(16), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        _time("created_at"),
        sa.Column("outcome", sa.String(16), nullable=True),
        sa.Column("reply", sa.Text(), nullable=True),
        _time("decided_at", True),
        _ref("decided_by_user_id", "users", nullable=True, ondelete="SET NULL"),
        sa.UniqueConstraint("user_id", "institution_id", "question_id", name="uq_question_report_student"),
    )
    op.create_index("ix_question_reports_list", "question_reports", ["institution_id", "decided_at", "question_id"])
    op.create_index("ix_question_reports_question", "question_reports", ["question_id"])


def downgrade() -> None:
    op.drop_table("question_reports")
    with op.batch_alter_table("documents") as batch:
        batch.drop_constraint("fk_documents_readable_by_user_id", type_="foreignkey")
        batch.drop_column("readable_by_user_id")
        batch.drop_column("readable_at")
        batch.drop_column("readable_by_students")

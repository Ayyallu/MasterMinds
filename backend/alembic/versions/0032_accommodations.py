"""US-17 / gap #7 (2026-12-22): per-student extra time.

Revision ID: 0032_accommodations
Revises: 0031_review_reasons
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0032_accommodations"
down_revision = "0031_review_reasons"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "student_accommodations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("institution_id", sa.Integer(), sa.ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("student_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("exam_id", sa.Integer(), sa.ForeignKey("exams.id", ondelete="CASCADE"), nullable=True),
        sa.Column("extra_percent", sa.Integer(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_student_accommodations_institution_id", "student_accommodations", ["institution_id"])
    op.create_index("ix_student_accommodations_student_user_id", "student_accommodations", ["student_user_id"])
    op.create_index("ix_student_accommodations_exam_id", "student_accommodations", ["exam_id"])
    op.create_index(
        "uq_student_accommodation",
        "student_accommodations",
        ["institution_id", "student_user_id", sa.text("coalesce(exam_id, 0)")],
        unique=True,
    )


def downgrade() -> None:
    op.drop_table("student_accommodations")

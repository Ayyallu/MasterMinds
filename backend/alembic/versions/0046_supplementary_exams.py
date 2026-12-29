"""US-108 (2026-12-29): supplementary exams linked to an original exam.

A supplementary exam names its original exam (same college and course
offering) and a pass mark in marks of the original. Removing the original
removes its supplementary exams, so none is left without an audience rule.

Revision ID: 0046_supplementary_exams
Revises: 0046_descriptive_questions
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0046_supplementary_exams"
down_revision = "0046_descriptive_questions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "exams",
        sa.Column("original_exam_id", sa.Integer(),
                  sa.ForeignKey("exams.id", ondelete="CASCADE", name="fk_exams_original_exam_id"),
                  nullable=True),
    )
    op.add_column("exams", sa.Column("pass_mark", sa.Numeric(7, 2), nullable=True))
    op.create_index("ix_exams_original_exam_id", "exams", ["original_exam_id"])


def downgrade() -> None:
    # Without the link the older code would show a supplementary exam to every
    # student of the offering, so it is called off (attempts and marks are kept).
    op.execute("UPDATE exams SET status = 'cancelled' WHERE original_exam_id IS NOT NULL")
    op.drop_index("ix_exams_original_exam_id", table_name="exams")
    op.drop_constraint("fk_exams_original_exam_id", "exams", type_="foreignkey")
    op.drop_column("exams", "pass_mark")
    op.drop_column("exams", "original_exam_id")

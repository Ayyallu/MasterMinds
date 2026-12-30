"""US-114 and US-115 (2026-12-30): exams use only their own course's questions,
and faculty can choose exact questions.

Revision ID: 0048_exam_question_choice
Revises: 0047_papers_live_marking
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0048_exam_question_choice"
down_revision = "0047_papers_live_marking"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("exams", sa.Column("chosen_question_ids", sa.JSON(), nullable=True))
    op.add_column("global_adoptions", sa.Column("course_id", sa.Integer(), nullable=True))
    op.create_foreign_key("fk_global_adoptions_course_id", "global_adoptions", "courses",
                          ["course_id"], ["id"], ondelete="SET NULL")
    # A shared question placed on a topic belongs to that topic's course.
    op.execute(
        "UPDATE global_adoptions SET course_id = "
        "(SELECT t.course_id FROM syllabus_topics t WHERE t.id = global_adoptions.topic_id) "
        "WHERE topic_id IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_constraint("fk_global_adoptions_course_id", "global_adoptions", type_="foreignkey")
    op.drop_column("global_adoptions", "course_id")
    op.drop_column("exams", "chosen_question_ids")

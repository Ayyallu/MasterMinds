"""US-132 and US-134 (2026-12-31): practice questions stay in practice, and
chapters of a course's textbook.

Revision ID: 0055_practice_and_chapters
Revises: 0054_certificates
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0055_practice_and_chapters"
down_revision = "0054_certificates"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("questions") as batch:
        batch.add_column(sa.Column("practice_shown", sa.Boolean(), server_default=sa.false(), nullable=False))
    # What students already had: in a practice of their own, or in a practice
    # test that somebody started.
    op.execute(
        """
        UPDATE questions SET practice_shown = true WHERE id IN (
            SELECT question_id FROM practice_items
            UNION
            SELECT v.question_id FROM question_versions v
            JOIN exam_questions eq ON eq.question_version_id = v.id
            JOIN exams e ON e.id = eq.exam_id
            WHERE e.exam_type = 'Practice'
              AND EXISTS (SELECT 1 FROM exam_attempts a WHERE a.exam_id = e.id)
        )
        """
    )
    with op.batch_alter_table("documents") as batch:
        batch.add_column(sa.Column("chapter_no", sa.Integer(), nullable=True))
        batch.create_unique_constraint("uq_document_chapter", ["course_id", "chapter_no"])


def downgrade() -> None:
    with op.batch_alter_table("documents") as batch:
        batch.drop_constraint("uq_document_chapter", type_="unique")
        batch.drop_column("chapter_no")
    with op.batch_alter_table("questions") as batch:
        batch.drop_column("practice_shown")

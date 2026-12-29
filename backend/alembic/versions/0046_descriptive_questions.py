"""US-11 (2026-12-29): short-answer and essay questions with manual marking.

Revision ID: 0046_descriptive_questions
Revises: 0045_password_resets
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0046_descriptive_questions"
down_revision = "0045_password_resets"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("question_versions", sa.Column("model_answer", sa.Text(), nullable=True))
    op.add_column("attempt_answers", sa.Column("marks_awarded", sa.Integer(), nullable=True))
    op.add_column("attempt_answers", sa.Column("mark_comment", sa.String(1000), nullable=True))
    op.add_column(
        "attempt_answers",
        sa.Column(
            "marked_by_user_id", sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL", name="fk_attempt_answers_marked_by"),
            nullable=True,
        ),
    )
    op.add_column("attempt_answers", sa.Column("marked_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("score_history", sa.Column("kind", sa.String(16), nullable=True))


def downgrade() -> None:
    # The older code cannot show or score answers written in words, so refuse
    # rather than delete questions, answers and marks.
    bind = op.get_bind()
    count = bind.execute(sa.text(
        "SELECT count(*) FROM question_versions WHERE type IN ('short_answer', 'essay')"
    )).scalar()
    if count:
        raise RuntimeError(
            f"{count} short-answer or essay question version(s) exist; remove them before downgrading"
        )
    op.drop_column("score_history", "kind")
    op.drop_column("attempt_answers", "marked_at")
    op.drop_constraint("fk_attempt_answers_marked_by", "attempt_answers", type_="foreignkey")
    op.drop_column("attempt_answers", "marked_by_user_id")
    op.drop_column("attempt_answers", "mark_comment")
    op.drop_column("attempt_answers", "marks_awarded")
    op.drop_column("question_versions", "model_answer")

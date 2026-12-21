"""US-42: Course Outcomes and Bloom's levels on question versions.

Revision ID: 0023_course_outcomes
Revises: 0022_ai_usage_reports
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0023_course_outcomes"
down_revision = "0022_ai_usage_reports"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "course_outcomes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "institution_id", sa.Integer(),
            sa.ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column(
            "course_id", sa.Integer(),
            sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("code", sa.String(16), nullable=False),
        sa.Column("description", sa.String(1000), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("course_id", "code", name="uq_course_outcome_code"),
    )
    op.create_index("ix_course_outcomes_institution_id", "course_outcomes", ["institution_id"])
    op.create_index("ix_course_outcomes_course_id", "course_outcomes", ["course_id"])
    op.add_column("question_versions", sa.Column("bloom_level", sa.String(16), nullable=True))
    op.add_column("question_versions", sa.Column("co_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_question_versions_co_id", "question_versions", "course_outcomes", ["co_id"], ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_question_versions_co_id", "question_versions", ["co_id"])


def downgrade() -> None:
    op.drop_index("ix_question_versions_co_id", table_name="question_versions")
    op.drop_constraint("fk_question_versions_co_id", "question_versions", type_="foreignkey")
    op.drop_column("question_versions", "co_id")
    op.drop_column("question_versions", "bloom_level")
    op.drop_index("ix_course_outcomes_course_id", table_name="course_outcomes")
    op.drop_index("ix_course_outcomes_institution_id", table_name="course_outcomes")
    op.drop_table("course_outcomes")

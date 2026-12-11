"""library reuse: cross-institution sharing + adoption of approved questions

Revision ID: 0010_library_reuse
Revises: 0009_institution_profile
Create Date: 2026-11-22

Additive migration:
- question_versions: subject / grade_label / topics_key — an
  institution-independent classification used to match the same subject
  across institutions in the global library.
- questions.shared_from_version_id — provenance of a global question that an
  institution contributed (never exposed to other institutions).
- global_adoptions — an institution's explicit choice to use an approved
  global question in its own exam pools.
No existing data is modified.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0010_library_reuse"
down_revision: Union[str, None] = "0009_institution_profile"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("question_versions", sa.Column("subject", sa.String(128), nullable=True))
    op.add_column("question_versions", sa.Column("grade_label", sa.String(64), nullable=True))
    op.add_column("question_versions", sa.Column("topics_key", sa.String(1000), nullable=True))
    op.create_index(
        "ix_question_versions_subject", "question_versions", ["subject"]
    )

    op.add_column(
        "questions",
        sa.Column("shared_from_version_id", sa.Integer(), nullable=True),
    )
    op.create_foreign_key(
        "fk_questions_shared_from_version",
        "questions",
        "question_versions",
        ["shared_from_version_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_questions_shared_from_version_id", "questions", ["shared_from_version_id"]
    )

    op.create_table(
        "global_adoptions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "institution_id",
            sa.Integer(),
            sa.ForeignKey("institutions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "question_version_id",
            sa.Integer(),
            sa.ForeignKey("question_versions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "topic_id",
            sa.Integer(),
            sa.ForeignKey("syllabus_topics.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "adopted_by_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "institution_id", "question_version_id", name="uq_global_adoption"
        ),
    )
    op.create_index(
        "ix_global_adoptions_institution_id", "global_adoptions", ["institution_id"]
    )
    op.create_index(
        "ix_global_adoptions_question_version_id",
        "global_adoptions",
        ["question_version_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_global_adoptions_question_version_id", table_name="global_adoptions")
    op.drop_index("ix_global_adoptions_institution_id", table_name="global_adoptions")
    op.drop_table("global_adoptions")
    op.drop_index("ix_questions_shared_from_version_id", table_name="questions")
    op.drop_constraint("fk_questions_shared_from_version", "questions", type_="foreignkey")
    op.drop_column("questions", "shared_from_version_id")
    op.drop_index("ix_question_versions_subject", table_name="question_versions")
    op.drop_column("question_versions", "topics_key")
    op.drop_column("question_versions", "grade_label")
    op.drop_column("question_versions", "subject")

"""US-12 (2026-12-29): images in questions and answer options.

Revision ID: 0046_question_images
Revises: 0046_descriptive_questions
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0046_question_images"
down_revision = "0046_descriptive_questions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "question_images",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("institution_id", sa.Integer(), sa.ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("storage_key", sa.String(255), nullable=False),
        sa.Column("content_type", sa.String(32), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("uploaded_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("storage_key", name="uq_question_images_storage_key"),
    )
    op.create_index("ix_question_images_institution_id", "question_images", ["institution_id"])
    for table in ("question_versions", "question_options"):
        op.add_column(table, sa.Column("image_id", sa.Integer(), nullable=True))
        op.add_column(table, sa.Column("image_alt", sa.String(300), nullable=True))
        op.create_foreign_key(
            f"fk_{table}_image_id", table, "question_images", ["image_id"], ["id"], ondelete="SET NULL"
        )
        op.create_index(f"ix_{table}_image_id", table, ["image_id"])


def downgrade() -> None:
    bind = op.get_bind()
    stored = bind.execute(sa.text("SELECT count(*) FROM question_images")).scalar()
    if stored:
        raise RuntimeError(
            f"{stored} question image(s) are stored; downgrading would lose them."
        )
    for table in ("question_options", "question_versions"):
        op.drop_index(f"ix_{table}_image_id", table_name=table)
        op.drop_constraint(f"fk_{table}_image_id", table, type_="foreignkey")
        op.drop_column(table, "image_alt")
        op.drop_column(table, "image_id")
    op.drop_index("ix_question_images_institution_id", table_name="question_images")
    op.drop_table("question_images")

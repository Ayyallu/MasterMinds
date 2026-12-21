"""US-43: course syllabi in object storage, extracted sections, question source.

Revision ID: 0026_syllabus
Revises: 0025_observability
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0026_syllabus"
down_revision = "0025_observability"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("documents", "storage_path", existing_type=sa.String(512), nullable=True)
    op.add_column("documents", sa.Column("storage_key", sa.String(255), nullable=True))
    op.add_column("documents", sa.Column("course_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_documents_course_id", "documents", "courses", ["course_id"], ["id"], ondelete="CASCADE"
    )
    op.create_index("ix_documents_course_id", "documents", ["course_id"])
    op.add_column("documents", sa.Column("title", sa.String(200), nullable=True))
    op.add_column("documents", sa.Column("sha256", sa.String(64), nullable=True))
    op.add_column(
        "documents", sa.Column("text_status", sa.String(16), nullable=False, server_default="none")
    )
    op.add_column("documents", sa.Column("page_count", sa.Integer(), nullable=True))

    op.create_table(
        "document_sections",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "document_id", sa.Integer(),
            sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(120), nullable=False),
        sa.Column("page_from", sa.Integer(), nullable=True),
        sa.Column("page_to", sa.Integer(), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("char_count", sa.Integer(), nullable=False),
        sa.UniqueConstraint("document_id", "position", name="uq_document_section_position"),
    )
    op.create_index("ix_document_sections_document_id", "document_sections", ["document_id"])

    op.add_column("question_versions", sa.Column("source_document_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_question_versions_source_document_id", "question_versions", "documents",
        ["source_document_id"], ["id"], ondelete="SET NULL",
    )
    op.add_column("question_versions", sa.Column("source_section", sa.String(120), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    stored = bind.execute(sa.text("SELECT count(*) FROM documents WHERE storage_path IS NULL")).scalar()
    if stored:
        raise RuntimeError(
            f"{stored} document(s) live only in object storage; downgrading would lose them."
        )
    op.drop_column("question_versions", "source_section")
    op.drop_constraint("fk_question_versions_source_document_id", "question_versions", type_="foreignkey")
    op.drop_column("question_versions", "source_document_id")
    op.drop_index("ix_document_sections_document_id", table_name="document_sections")
    op.drop_table("document_sections")
    op.drop_column("documents", "page_count")
    op.drop_column("documents", "text_status")
    op.drop_column("documents", "sha256")
    op.drop_column("documents", "title")
    op.drop_index("ix_documents_course_id", table_name="documents")
    op.drop_constraint("fk_documents_course_id", "documents", type_="foreignkey")
    op.drop_column("documents", "course_id")
    op.drop_column("documents", "storage_key")
    op.alter_column("documents", "storage_path", existing_type=sa.String(512), nullable=False)

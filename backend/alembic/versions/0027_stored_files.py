"""Database file storage for deployments without object storage (STORAGE_BACKEND=db).

Revision ID: 0027_stored_files
Revises: 0026_syllabus
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0027_stored_files"
down_revision = "0026_syllabus"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "stored_files",
        sa.Column("key", sa.String(255), primary_key=True),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("content_type", sa.String(100), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    conn = op.get_bind()
    count = conn.execute(sa.text("select count(*) from stored_files")).scalar() or 0
    if count:
        raise RuntimeError(
            f"stored_files holds {count} uploaded file(s); move them to object storage "
            "before downgrading, or they would be lost."
        )
    op.drop_table("stored_files")

"""US-135 (2026-12-31): read the scanned pages of a course's files.

Revision ID: 0056_read_scans
Revises: 0055_practice_and_chapters
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0056_read_scans"
down_revision = "0055_practice_and_chapters"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("documents") as batch:
        batch.add_column(sa.Column("scan_pages", sa.JSON(), nullable=True))
        batch.add_column(sa.Column("scan_job_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_documents_scan_job", "generation_jobs", ["scan_job_id"], ["id"], ondelete="SET NULL"
        )
    op.add_column("ai_provider_keys", sa.Column("scan_model", sa.String(128), nullable=True))


def downgrade() -> None:
    op.drop_column("ai_provider_keys", "scan_model")
    with op.batch_alter_table("documents") as batch:
        batch.drop_constraint("fk_documents_scan_job", type_="foreignkey")
        batch.drop_column("scan_job_id")
        batch.drop_column("scan_pages")

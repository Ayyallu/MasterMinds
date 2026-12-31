"""US-122 (2026-12-31): students see their own internal marks; the college can
turn it off.

Revision ID: 0051_student_marks
Revises: 0050_suggestions
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0051_student_marks"
down_revision = "0050_suggestions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "institutions",
        sa.Column("internal_marks_to_students", sa.Boolean(), nullable=False, server_default=sa.true()),
    )


def downgrade() -> None:
    op.drop_column("institutions", "internal_marks_to_students")

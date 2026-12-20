"""US-33: Head of Department on departments.

Revision ID: 0020_department_hod
Revises: 0019_member_department
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0020_department_hod"
down_revision = "0019_member_department"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "departments",
        sa.Column(
            "hod_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL", name="fk_department_hod_user"),
            nullable=True,
        ),
    )
    op.create_index("ix_departments_hod_user_id", "departments", ["hod_user_id"])


def downgrade() -> None:
    op.drop_index("ix_departments_hod_user_id", table_name="departments")
    op.drop_constraint("fk_department_hod_user", "departments", type_="foreignkey")
    op.drop_column("departments", "hod_user_id")

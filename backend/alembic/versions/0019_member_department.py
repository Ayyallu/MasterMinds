"""US-44: optional department on a college membership (faculty department).

Revision ID: 0019_member_department
Revises: 0018_ai_budget_reservations
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0019_member_department"
down_revision = "0018_ai_budget_reservations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "institution_memberships",
        sa.Column(
            "department_id",
            sa.Integer(),
            sa.ForeignKey("departments.id", ondelete="SET NULL", name="fk_membership_department"),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_institution_memberships_department_id", "institution_memberships", ["department_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_institution_memberships_department_id", table_name="institution_memberships")
    op.drop_constraint("fk_membership_department", "institution_memberships", type_="foreignkey")
    op.drop_column("institution_memberships", "department_id")

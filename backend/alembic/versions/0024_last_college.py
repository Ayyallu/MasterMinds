"""US-49: remember the college a user last worked in.

Revision ID: 0024_last_college
Revises: 0023_course_outcomes
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0024_last_college"
down_revision = "0023_course_outcomes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("last_institution_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_users_last_institution_id", "users", "institutions",
        ["last_institution_id"], ["id"], ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_users_last_institution_id", "users", type_="foreignkey")
    op.drop_column("users", "last_institution_id")

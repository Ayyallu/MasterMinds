"""US-138 (2027-01-01): a college's own mail server.

Revision ID: 0059_college_email
Revises: 0058_remove_sso
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0059_college_email"
down_revision = "0058_remove_sso"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "institution_email",
        sa.Column("institution_id", sa.Integer(), sa.ForeignKey("institutions.id", ondelete="CASCADE"),
                  primary_key=True, autoincrement=False),
        sa.Column("sender_name", sa.String(100), nullable=False),
        sa.Column("sender_email", sa.String(254), nullable=False),
        sa.Column("host", sa.String(253), nullable=False),
        sa.Column("port", sa.Integer(), nullable=False),
        sa.Column("username", sa.String(254), nullable=False),
        sa.Column("encrypted_password", sa.Text(), nullable=False),
        sa.Column("in_use", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("problem", sa.String(16), nullable=True),
        sa.Column("problem_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"),
                  nullable=True),
    )


def downgrade() -> None:
    op.drop_table("institution_email")

"""Signing in with Google or Microsoft is removed (owner decision 2027-01-01).

Drops what 0057 added: the colleges' settings and the connected accounts.

Revision ID: 0058_remove_sso
Revises: 0057_sso
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0058_remove_sso"
down_revision = "0057_sso"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_table("external_identities")
    op.drop_table("institution_sso")


def downgrade() -> None:
    op.create_table(
        "institution_sso",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("institution_id", sa.Integer(), sa.ForeignKey("institutions.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("provider", sa.String(16), nullable=False),
        sa.Column("domains", sa.JSON(), nullable=False),
        sa.Column("tenant_id", sa.String(36), nullable=True),
        sa.UniqueConstraint("institution_id", "provider", name="uq_institution_sso"),
    )
    op.create_table(
        "external_identities",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider", sa.String(16), nullable=False),
        sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "provider", name="uq_external_identity"),
    )

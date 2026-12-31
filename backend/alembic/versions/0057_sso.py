"""US-53 (2026-12-31): sign in with the college's Google or Microsoft account.

Revision ID: 0057_sso
Revises: 0056_read_scans
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0057_sso"
down_revision = "0056_read_scans"
branch_labels = None
depends_on = None


def upgrade() -> None:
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


def downgrade() -> None:
    op.drop_table("external_identities")
    op.drop_table("institution_sso")

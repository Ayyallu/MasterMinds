"""US-59 (2026-12-24): AI provider keys saved in the portal, encrypted.

Revision ID: 0035_ai_provider_keys
Revises: 0034_must_change_password
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0035_ai_provider_keys"
down_revision = "0034_must_change_password"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_provider_keys",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("institution_id", sa.Integer(),
                  sa.ForeignKey("institutions.id", ondelete="CASCADE"), nullable=True),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("encrypted_key", sa.Text(), nullable=False),
        sa.Column("last4", sa.String(4), nullable=False),
        sa.Column("model", sa.String(128), nullable=False),
        sa.Column("in_use", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("tested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("test_ok", sa.Boolean(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by_user_id", sa.Integer(),
                  sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    )
    owner = sa.text("coalesce(institution_id, 0)")
    op.create_index("uq_ai_provider_key_owner", "ai_provider_keys", [owner, "provider"], unique=True)
    op.create_index("uq_ai_provider_key_in_use", "ai_provider_keys", [owner], unique=True,
                    postgresql_where=sa.text("in_use"))
    op.add_column("institutions", sa.Column(
        "ai_own_key_allowed", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("generation_jobs", sa.Column(
        "own_key", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("generation_jobs", "own_key")
    op.drop_column("institutions", "ai_own_key_allowed")
    op.drop_table("ai_provider_keys")

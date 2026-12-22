"""Owner decision 2026-12-22: college languages and each user's language.

Revision ID: 0029_languages
Revises: 0028_idempotency_per_user
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0029_languages"
down_revision = "0028_idempotency_per_user"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("institutions", sa.Column(
        "enabled_languages", sa.JSON(), nullable=False, server_default='["en"]'))
    op.add_column("institutions", sa.Column(
        "default_language", sa.String(8), nullable=False, server_default="en"))
    op.add_column("users", sa.Column("language", sa.String(8), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "language")
    op.drop_column("institutions", "default_language")
    op.drop_column("institutions", "enabled_languages")

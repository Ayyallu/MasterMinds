"""shared rate-limit store: login and AI limits counted in the database (US-07)

Revision ID: 0012_rate_limit_store
Revises: 0011_mfa_recovery
Create Date: 2026-12-13

Additive migration: a new rate_limit_hits table so every API instance shares
the same counters and they survive restarts. Keys are stored only as SHA-256
hashes. No existing data is modified.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0012_rate_limit_store"
down_revision: Union[str, None] = "0011_mfa_recovery"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "rate_limit_hits",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("key_hash", sa.String(64), nullable=False),
        sa.Column("hit_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_rate_limit_hits_key_time", "rate_limit_hits", ["key_hash", "hit_at"])
    op.create_index("ix_rate_limit_hits_hit_at", "rate_limit_hits", ["hit_at"])


def downgrade() -> None:
    op.drop_index("ix_rate_limit_hits_hit_at", table_name="rate_limit_hits")
    op.drop_index("ix_rate_limit_hits_key_time", table_name="rate_limit_hits")
    op.drop_table("rate_limit_hits")

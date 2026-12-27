"""The Super Admin turns the chatbot on or off for each college (2026-12-27).

Off for every college until the Super Admin turns it on.

Revision ID: 0041_chat_allowed
Revises: 0040_college_documents
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0041_chat_allowed"
down_revision = "0040_college_documents"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("institutions", sa.Column("chat_allowed", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("institutions", "chat_allowed")

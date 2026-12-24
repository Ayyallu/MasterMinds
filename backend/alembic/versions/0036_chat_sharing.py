"""US-61 (2026-12-24): college chatbot switch, documents shared with students,
and a stored search column on document sections (ADR-0005).

Adding the search column rewrites document_sections once.

Revision ID: 0036_chat_sharing
Revises: 0035_ai_provider_keys
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0036_chat_sharing"
down_revision = "0035_ai_provider_keys"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "chat_settings",
        sa.Column("institution_id", sa.Integer(),
                  sa.ForeignKey("institutions.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by_user_id", sa.Integer(),
                  sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    )
    op.add_column("documents", sa.Column(
        "shared_with_students", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("documents", sa.Column("shared_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("documents", sa.Column(
        "shared_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    # Same definition as app.services.chat_search.SEARCH_COLUMN.
    op.execute(
        "ALTER TABLE document_sections ADD COLUMN search tsvector GENERATED ALWAYS AS "
        "(to_tsvector('english'::regconfig, label || ' ' || text)) STORED"
    )


def downgrade() -> None:
    op.drop_column("document_sections", "search")
    op.drop_column("documents", "shared_by_user_id")
    op.drop_column("documents", "shared_at")
    op.drop_column("documents", "shared_with_students")
    op.drop_table("chat_settings")

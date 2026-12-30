"""US-116 to US-118 and US-121 (2026-12-30): suggestions from colleges, and
votes on those that the Super Admin shares.

Revision ID: 0050_suggestions
Revises: 0049_generation_queue
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0050_suggestions"
down_revision = "0049_generation_queue"
branch_labels = None
depends_on = None


def _time(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "suggestions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("institution_id", sa.Integer(), sa.ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("author_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("client_id", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("area", sa.String(16), nullable=True),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        _time("answered_at", True),
        sa.Column("shared_title", sa.String(120), nullable=True),
        sa.Column("shared_text", sa.Text(), nullable=True),
        sa.Column("shared_answer", sa.Text(), nullable=True),
        _time("shared_at", True),
        _time("created_at"),
        sa.UniqueConstraint("author_id", "client_id", name="uq_suggestions_client"),
    )
    op.create_index("ix_suggestions_institution_id", "suggestions", ["institution_id"])
    op.create_index("ix_suggestions_status", "suggestions", ["status"])
    op.create_table(
        "suggestion_votes",
        sa.Column("suggestion_id", sa.Integer(), sa.ForeignKey("suggestions.id", ondelete="CASCADE"),
                  primary_key=True, autoincrement=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"),
                  primary_key=True, autoincrement=False),
        sa.Column("institution_id", sa.Integer(), sa.ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False),
        _time("created_at"),
    )


def downgrade() -> None:
    op.drop_table("suggestion_votes")
    op.drop_table("suggestions")

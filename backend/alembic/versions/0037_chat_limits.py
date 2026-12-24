"""US-63 (2026-12-24): chatbot cost limits, usage per course, a chat model per
AI key, and a short-lived record of each question for the daily limit (ADR-0007).

Revision ID: 0037_chat_limits
Revises: 0036_chat_sharing
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0037_chat_limits"
down_revision = "0036_chat_sharing"
branch_labels = None
depends_on = None


def _ref(column: str, target: str, **kw) -> sa.Column:
    return sa.Column(column, sa.Integer(), sa.ForeignKey(target, ondelete="CASCADE"), nullable=False, **kw)


def upgrade() -> None:
    for name, default in (("daily_limit", "20"), ("budget_percent", "30"), ("monthly_questions", "2000")):
        op.add_column("chat_settings", sa.Column(name, sa.Integer(), nullable=False, server_default=default))
    for name in ("chat_spent_inr", "chat_reserved_inr"):
        op.add_column("ai_monthly_spend", sa.Column(name, sa.Numeric(14, 4), nullable=False, server_default="0"))
    op.add_column("ai_provider_keys", sa.Column("chat_model", sa.String(128), nullable=True))
    op.create_table(
        "chat_usage",
        _ref("institution_id", "institutions.id", primary_key=True),
        sa.Column("month", sa.Date(), primary_key=True),
        _ref("course_id", "courses.id", primary_key=True),
        sa.Column("questions", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cost_inr", sa.Numeric(14, 4), nullable=False, server_default="0"),
    )
    op.create_table(
        "chat_charges",
        sa.Column("id", sa.Integer(), primary_key=True),
        _ref("institution_id", "institutions.id"),
        _ref("user_id", "users.id"),
        _ref("course_id", "courses.id"),
        sa.Column("trial", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("model", sa.String(128), nullable=True),
        sa.Column("own_key", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("reserved_inr", sa.Numeric(12, 4), nullable=False, server_default="0"),
        sa.Column("cost_inr", sa.Numeric(12, 4), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_chat_charges_user_day", "chat_charges", ["institution_id", "user_id", "day"])
    op.create_index("ix_chat_charges_status_created", "chat_charges", ["status", "created_at"])


def downgrade() -> None:
    op.drop_table("chat_charges")
    op.drop_table("chat_usage")
    op.drop_column("ai_provider_keys", "chat_model")
    for name in ("chat_reserved_inr", "chat_spent_inr"):
        op.drop_column("ai_monthly_spend", name)
    for name in ("monthly_questions", "budget_percent", "daily_limit"):
        op.drop_column("chat_settings", name)

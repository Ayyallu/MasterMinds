"""US-65 (2026-12-24): the chatbot answers from the college's own documents.

A chat, charge or month's use without a course is about the college itself.

Revision ID: 0040_college_documents
Revises: 0039_chat_reports
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0040_college_documents"
down_revision = "0039_chat_reports"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("for_college", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.alter_column("chat_threads", "course_id", existing_type=sa.Integer(), nullable=True)
    op.alter_column("chat_charges", "course_id", existing_type=sa.Integer(), nullable=True)
    op.drop_constraint("chat_usage_pkey", "chat_usage", type_="primary")
    op.alter_column("chat_usage", "course_id", existing_type=sa.Integer(), nullable=True)
    op.execute("ALTER TABLE chat_usage ADD COLUMN id SERIAL PRIMARY KEY")
    op.create_index("uq_chat_usage_course", "chat_usage",
                    ["institution_id", "month", sa.text("coalesce(course_id, 0)")], unique=True)


def downgrade() -> None:
    conn = op.get_bind()
    for table, rows in (("documents", "for_college"), ("chat_threads", "course_id IS NULL"),
                        ("chat_charges", "course_id IS NULL"), ("chat_usage", "course_id IS NULL")):
        if conn.scalar(sa.text(f"SELECT 1 FROM {table} WHERE {rows} LIMIT 1")):
            raise RuntimeError(f"{table} holds college information for the chatbot; remove it before downgrading")
    op.drop_index("uq_chat_usage_course", "chat_usage")
    op.drop_column("chat_usage", "id")
    op.create_primary_key("chat_usage_pkey", "chat_usage", ["institution_id", "month", "course_id"])
    op.alter_column("chat_charges", "course_id", existing_type=sa.Integer(), nullable=False)
    op.alter_column("chat_threads", "course_id", existing_type=sa.Integer(), nullable=False)
    op.drop_column("documents", "for_college")

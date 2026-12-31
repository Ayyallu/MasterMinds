"""US-130 and US-131 (2026-12-31): skill tests and their certificates.

Revision ID: 0054_certificates
Revises: 0053_material_and_reports
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0054_certificates"
down_revision = "0053_material_and_reports"
branch_labels = None
depends_on = None


def _ref(name: str, target: str) -> sa.Column:
    return sa.Column(name, sa.Integer(), sa.ForeignKey(f"{target}.id", ondelete="CASCADE"), nullable=False)


def upgrade() -> None:
    with op.batch_alter_table("exams") as batch:
        batch.add_column(sa.Column("skill_name", sa.String(120), nullable=True))
        batch.add_column(sa.Column("pass_percent", sa.Integer(), nullable=True))
    op.create_table(
        "certificates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("number", sa.String(16), nullable=False, unique=True),
        _ref("institution_id", "institutions"),
        _ref("user_id", "users"),
        _ref("exam_id", "exams"),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_reason", sa.String(16), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_note", sa.String(500), nullable=True),
        sa.UniqueConstraint("exam_id", "user_id", name="uq_certificate_exam_student"),
    )
    op.create_index("ix_certificates_student", "certificates", ["user_id", "institution_id"])


def downgrade() -> None:
    # Employers may hold these numbers, and nobody could check them any more.
    if op.get_bind().execute(sa.text("SELECT 1 FROM certificates LIMIT 1")).first():
        raise RuntimeError("Certificates have been issued; their numbers would be lost.")
    op.drop_table("certificates")
    with op.batch_alter_table("exams") as batch:
        batch.drop_column("pass_percent")
        batch.drop_column("skill_name")

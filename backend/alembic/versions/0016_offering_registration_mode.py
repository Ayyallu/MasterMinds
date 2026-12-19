"""US-31: registration mode on course offerings.

Revision ID: 0016_offering_registration_mode
Revises: 0015_course_catalogue
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0016_offering_registration_mode"
down_revision = "0015_course_catalogue"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "course_offerings",
        sa.Column("registration_mode", sa.String(16), nullable=False, server_default="section"),
    )
    op.create_index(
        "ix_course_registrations_student_status", "course_registrations", ["student_user_id", "status"]
    )


def downgrade() -> None:
    op.drop_index("ix_course_registrations_student_status", table_name="course_registrations")
    op.drop_column("course_offerings", "registration_mode")

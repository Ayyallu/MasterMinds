"""US-29: course codes unique per regulation.

Revision ID: 0015_course_catalogue
Revises: 0014_college_model
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0015_course_catalogue"
down_revision = "0014_college_model"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Existing codes are unique per college, so they are also unique per regulation.
    op.drop_constraint("uq_course_code", "courses", type_="unique")
    op.create_index(
        "uq_course_code_regulation",
        "courses",
        ["institution_id", "code", sa.text("coalesce(regulation, '')")],
        unique=True,
    )
    op.create_index("ix_programme_courses_semester", "programme_courses", ["programme_id", "semester"])


def downgrade() -> None:
    op.drop_index("ix_programme_courses_semester", table_name="programme_courses")
    op.drop_index("uq_course_code_regulation", table_name="courses")
    # Fails if the same code now exists under two regulations; resolve those first.
    op.create_unique_constraint("uq_course_code", "courses", ["institution_id", "code"])

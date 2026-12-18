"""college academic model + backfill from the school-style tables (US-34, ADR-0001)

Revision ID: 0014_college_model
Revises: 0013_audit_log_indexes
Create Date: 2026-12-18

Additive. Creates programmes, programme_courses, batches, sections,
course_offerings, offering_sections, offering_faculty, course_registrations and
student_profiles; adds credits/course_type/regulation to courses and
course_offering_id/exam_type/weightage to exams. Then copies the existing class
groups, enrolments, teacher assignments and exam targets across with
``app.college_backfill.sync`` (idempotent; old tables are only read).

The app keeps reading the old tables until US-31/US-32 switch over; that
release runs the same sync again so nothing entered in between is lost.
Downgrade drops only the new tables and columns; old data is untouched.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0014_college_model"
down_revision: Union[str, None] = "0013_audit_log_indexes"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _inst() -> sa.Column:
    return sa.Column(
        "institution_id", sa.Integer,
        sa.ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True,
    )


def upgrade() -> None:
    op.create_table(
        "programmes",
        sa.Column("id", sa.Integer, primary_key=True),
        _inst(),
        sa.Column("department_id", sa.Integer,
                  sa.ForeignKey("departments.id", ondelete="SET NULL"), nullable=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("level", sa.String(16), nullable=False, server_default="ug"),
        sa.Column("semesters", sa.Integer, nullable=False, server_default="8"),
        sa.Column("regulation", sa.String(32), nullable=True),
        sa.Column("is_legacy", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.UniqueConstraint("institution_id", "code", name="uq_programme_code"),
    )
    op.create_table(
        "programme_courses",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("programme_id", sa.Integer,
                  sa.ForeignKey("programmes.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("course_id", sa.Integer,
                  sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("semester", sa.Integer, nullable=False),
        sa.UniqueConstraint("programme_id", "course_id", name="uq_programme_course"),
    )
    op.create_table(
        "batches",
        sa.Column("id", sa.Integer, primary_key=True),
        _inst(),
        sa.Column("programme_id", sa.Integer,
                  sa.ForeignKey("programmes.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("start_year", sa.Integer, nullable=True),
        sa.Column("end_year", sa.Integer, nullable=True),
        sa.Column("current_semester", sa.Integer, nullable=True),
        sa.Column("legacy_grade_level_id", sa.Integer, nullable=True),
        sa.UniqueConstraint("programme_id", "name", name="uq_batch_name"),
    )
    op.create_table(
        "sections",
        sa.Column("id", sa.Integer, primary_key=True),
        _inst(),
        sa.Column("batch_id", sa.Integer,
                  sa.ForeignKey("batches.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("legacy_class_group_id", sa.Integer, nullable=True, unique=True),
        sa.UniqueConstraint("batch_id", "name", name="uq_section_name"),
    )
    op.create_table(
        "course_offerings",
        sa.Column("id", sa.Integer, primary_key=True),
        _inst(),
        sa.Column("course_id", sa.Integer,
                  sa.ForeignKey("courses.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("term_id", sa.Integer,
                  sa.ForeignKey("terms.id", ondelete="SET NULL"), nullable=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("legacy_class_group_id", sa.Integer, nullable=True, unique=True),
    )
    op.create_table(
        "offering_sections",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("offering_id", sa.Integer,
                  sa.ForeignKey("course_offerings.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("section_id", sa.Integer,
                  sa.ForeignKey("sections.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.UniqueConstraint("offering_id", "section_id", name="uq_offering_section"),
    )
    op.create_table(
        "offering_faculty",
        sa.Column("id", sa.Integer, primary_key=True),
        _inst(),
        sa.Column("offering_id", sa.Integer,
                  sa.ForeignKey("course_offerings.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("user_id", sa.Integer,
                  sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("legacy_assignment_id", sa.Integer, nullable=True, unique=True),
        sa.UniqueConstraint("offering_id", "user_id", name="uq_offering_faculty"),
    )
    op.create_table(
        "course_registrations",
        sa.Column("id", sa.Integer, primary_key=True),
        _inst(),
        sa.Column("offering_id", sa.Integer,
                  sa.ForeignKey("course_offerings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("student_user_id", sa.Integer,
                  sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("legacy_enrollment_id", sa.Integer, nullable=True, unique=True),
    )
    op.create_index(
        "ix_course_registrations_offering_status", "course_registrations",
        ["offering_id", "status"],
    )
    op.create_table(
        "student_profiles",
        sa.Column("id", sa.Integer, primary_key=True),
        _inst(),
        sa.Column("user_id", sa.Integer,
                  sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("programme_id", sa.Integer,
                  sa.ForeignKey("programmes.id", ondelete="SET NULL"), nullable=True),
        sa.Column("batch_id", sa.Integer,
                  sa.ForeignKey("batches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("section_id", sa.Integer,
                  sa.ForeignKey("sections.id", ondelete="SET NULL"), nullable=True),
        sa.Column("current_semester", sa.Integer, nullable=True),
        sa.Column("legacy_derived", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.UniqueConstraint("institution_id", "user_id", name="uq_student_profile"),
    )

    op.add_column("courses", sa.Column("credits", sa.Numeric(4, 1), nullable=True))
    op.add_column("courses", sa.Column("course_type", sa.String(16), nullable=True))
    op.add_column("courses", sa.Column("regulation", sa.String(32), nullable=True))
    op.add_column("exams", sa.Column(
        "course_offering_id", sa.Integer,
        sa.ForeignKey("course_offerings.id", ondelete="SET NULL",
                      name="fk_exams_course_offering_id"),
        nullable=True,
    ))
    op.create_index("ix_exams_course_offering_id", "exams", ["course_offering_id"])
    op.add_column("exams", sa.Column("exam_type", sa.String(24), nullable=True))
    op.add_column("exams", sa.Column("weightage", sa.Numeric(5, 2), nullable=True))

    from app.college_backfill import sync

    sync(op.get_bind())


def downgrade() -> None:
    op.drop_column("exams", "weightage")
    op.drop_column("exams", "exam_type")
    op.drop_index("ix_exams_course_offering_id", table_name="exams")
    op.drop_constraint("fk_exams_course_offering_id", "exams", type_="foreignkey")
    op.drop_column("exams", "course_offering_id")
    op.drop_column("courses", "regulation")
    op.drop_column("courses", "course_type")
    op.drop_column("courses", "credits")
    op.drop_table("student_profiles")
    op.drop_index("ix_course_registrations_offering_status", table_name="course_registrations")
    op.drop_table("course_registrations")
    op.drop_table("offering_faculty")
    op.drop_table("offering_sections")
    op.drop_table("course_offerings")
    op.drop_table("sections")
    op.drop_table("batches")
    op.drop_table("programme_courses")
    op.drop_table("programmes")

"""SQLAlchemy ORM models for Phase 2: identity, roles, sessions, audit."""
from __future__ import annotations

import enum
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    String,
    Text,
    text,
    UniqueConstraint,
    false,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class RoleName(str, enum.Enum):
    super_admin = "super_admin"
    institution_admin = "institution_admin"
    teacher = "teacher"
    student = "student"
    central_academic_reviewer = "central_academic_reviewer"


# Platform-level roles are not scoped to an institution.
PLATFORM_ROLES = {RoleName.super_admin, RoleName.central_academic_reviewer}


class InstitutionStatus(str, enum.Enum):
    pending = "pending"
    active = "active"
    disabled = "disabled"


class UserStatus(str, enum.Enum):
    pending = "pending"
    active = "active"
    disabled = "disabled"


class Institution(Base):
    __tablename__ = "institutions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), default=InstitutionStatus.pending.value, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    # --- Profile (migration 0009). Nullable so older rows stay valid. ---
    institution_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    affiliation: Mapped[str | None] = mapped_column(String(255), nullable=True)
    established_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    head_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    website: Mapped[str | None] = mapped_column(String(255), nullable=True)
    address_line1: Mapped[str | None] = mapped_column(String(255), nullable=True)
    address_line2: Mapped[str | None] = mapped_column(String(255), nullable=True)
    city: Mapped[str | None] = mapped_column(String(128), nullable=True)
    state: Mapped[str | None] = mapped_column(String(128), nullable=True)
    postal_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    country: Mapped[str | None] = mapped_column(String(128), nullable=True)
    time_zone: Mapped[str] = mapped_column(String(64), default="UTC", nullable=False)
    # Owner decision 2026-12-22: languages the college turns on, and its default.
    # US-113: AI may suggest marks for written answers (College Admin's choice).
    ai_marking_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, server_default=text("false")
    )
    # US-122: students see their own internal marks (the college can hide them).
    internal_marks_to_students: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False, server_default=text("true")
    )
    enabled_languages: Mapped[list] = mapped_column(
        JSON, default=lambda: ["en"], server_default='["en"]', nullable=False
    )
    default_language: Mapped[str] = mapped_column(
        String(8), default="en", server_default="en", nullable=False
    )
    # Small raster logo kept in the DB (no filesystem dependency); served only
    # to members of the institution and Super Admins.
    logo_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    logo_content_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # US-36: monthly AI budget in INR. Set from the platform default when the
    # college is created; NULL (older rows only) falls back to that default.
    ai_monthly_budget_inr: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2), nullable=True
    )
    # US-59: whether this college may use its own AI provider key.
    ai_own_key_allowed: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False, server_default=text("true")
    )
    # Whether the Super Admin has made the chatbot available to this college.
    chat_allowed: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, server_default=text("false")
    )
    # US-105: how long the college says it keeps results; shown to a person who
    # asks for deletion. Nothing is deleted by it. NULL = not said.
    records_kept_years: Mapped[int | None] = mapped_column(Integer, nullable=True)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Email is globally unique when present; students may instead authenticate
    # with an institution-scoped register number (see InstitutionMembership).
    email: Mapped[str | None] = mapped_column(
        String(320), unique=True, nullable=True
    )
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), default=UserStatus.active.value, nullable=False
    )
    is_super_admin: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    totp_secret: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # US-57: an administrator reset the password; only choosing a new one (or
    # using the emailed link) gives access again.
    must_change_password: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    # The user's own screen language; None follows the college default.
    language: Mapped[str | None] = mapped_column(String(8), nullable=True)
    # US-49: the college the user last worked in (opened on sign-in).
    last_institution_id: Mapped[int | None] = mapped_column(
        ForeignKey("institutions.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    roles: Mapped[list["UserRole"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    memberships: Mapped[list["InstitutionMembership"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class Role(Base):
    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)


class UserRole(Base):
    __tablename__ = "user_roles"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "role_id", "institution_id", name="uq_user_role_scope"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role_id: Mapped[int] = mapped_column(
        ForeignKey("roles.id", ondelete="RESTRICT"), nullable=False
    )
    # Null for platform-level roles (super admin, central reviewer).
    institution_id: Mapped[int | None] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=True, index=True
    )

    user: Mapped["User"] = relationship(back_populates="roles")
    role: Mapped["Role"] = relationship()


class InstitutionMembership(Base):
    __tablename__ = "institution_memberships"
    __table_args__ = (
        UniqueConstraint("user_id", "institution_id", name="uq_membership_user_inst"),
        UniqueConstraint(
            "institution_id", "register_number", name="uq_membership_register"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    register_number: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(
        String(16), default=UserStatus.active.value, nullable=False
    )
    # US-44: the department a faculty member belongs to (optional).
    department_id: Mapped[int | None] = mapped_column(
        ForeignKey("departments.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    user: Mapped["User"] = relationship(back_populates="memberships")


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(
        String(64), unique=True, nullable=False, index=True
    )
    # Tokens issued from one login share a family; replay of a rotated token
    # revokes the whole family.
    family_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    issued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class RateLimitHit(Base):
    """One counted attempt for a rate-limited action (US-07).

    Shared by every API instance and kept across restarts. The key (which
    contains emails and IPs) is stored only as a SHA-256 hash.
    """

    __tablename__ = "rate_limit_hits"
    __table_args__ = (
        Index("ix_rate_limit_hits_key_time", "key_hash", "hit_at"),
        Index("ix_rate_limit_hits_hit_at", "hit_at"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    hit_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class StoredFile(Base):
    """Uploaded file bytes when STORAGE_BACKEND=db (no object storage).
    Keyed like object-store keys (``<college id>/<random hex>``)."""

    __tablename__ = "stored_files"

    key: Mapped[str] = mapped_column(String(255), primary_key=True)
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class ApiMinuteStat(Base):
    """Requests and server errors per UTC minute, summed over all API
    instances (US-56). Feeds the exam-time error-rate alert; kept 2 days."""

    __tablename__ = "api_minute_stats"

    minute: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    requests: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    errors: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class OpsAlert(Base):
    """An operational alert that was sent (US-56); also the cooldown record."""

    __tablename__ = "ops_alerts"
    __table_args__ = (Index("ix_ops_alerts_kind_fired", "kind", "fired_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    fired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    delivered: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class MfaRecoveryCode(Base):
    """Single-use recovery code for signing in without the authenticator (US-05).

    Only a keyed hash is stored; the plain codes are shown to the user once.
    """

    __tablename__ = "mfa_recovery_codes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(
        String(64), unique=True, nullable=False, index=True
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class RequestStatus(str, enum.Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"


class GradeKind(str, enum.Enum):
    school_grade = "school_grade"
    college_year = "college_year"


class EnrollmentStatus(str, enum.Enum):
    active = "active"
    transferred = "transferred"
    inactive = "inactive"
    completed = "completed"


class InvitationStatus(str, enum.Enum):
    pending = "pending"
    accepted = "accepted"
    revoked = "revoked"
    expired = "expired"


class ImportStatus(str, enum.Enum):
    validated = "validated"
    committed = "committed"
    failed = "failed"


class InstitutionRegistrationRequest(Base):
    __tablename__ = "institution_registration_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_name: Mapped[str] = mapped_column(String(255), nullable=False)
    requested_code: Mapped[str] = mapped_column(String(64), nullable=False)
    contact_name: Mapped[str] = mapped_column(String(255), nullable=False)
    contact_email: Mapped[str] = mapped_column(String(320), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), default=RequestStatus.pending.value, nullable=False, index=True
    )
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    decided_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_institution_id: Mapped[int | None] = mapped_column(
        ForeignKey("institutions.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    decided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class AcademicYear(Base):
    __tablename__ = "academic_years"
    __table_args__ = (
        UniqueConstraint("institution_id", "name", name="uq_academic_year_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_current: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class Term(Base):
    __tablename__ = "terms"
    __table_args__ = (
        UniqueConstraint("academic_year_id", "name", name="uq_term_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    academic_year_id: Mapped[int] = mapped_column(
        ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)


class GradeLevel(Base):
    __tablename__ = "grade_levels"
    __table_args__ = (
        UniqueConstraint("institution_id", "name", name="uq_grade_level_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[str] = mapped_column(
        String(16), default=GradeKind.school_grade.value, nullable=False
    )
    sequence: Mapped[int] = mapped_column(Integer, default=1, nullable=False)


class Department(Base):
    __tablename__ = "departments"
    __table_args__ = (
        UniqueConstraint("institution_id", "name", name="uq_department_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # US-33: Head of Department (a faculty member of this college).
    hod_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )


class Course(Base):
    __tablename__ = "courses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    department_id: Mapped[int | None] = mapped_column(
        ForeignKey("departments.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    credits: Mapped[Decimal | None] = mapped_column(Numeric(4, 1), nullable=True)
    course_type: Mapped[str | None] = mapped_column(String(16), nullable=True)
    regulation: Mapped[str | None] = mapped_column(String(32), nullable=True)


class CourseOutcome(Base):
    """US-42: a Course Outcome (CO1, CO2, ...) of a catalogue course."""

    __tablename__ = "course_outcomes"
    __table_args__ = (UniqueConstraint("course_id", "code", name="uq_course_outcome_code"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    course_id: Mapped[int] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Stored upper-case without spaces ("CO1"), so codes match ignoring case.
    code: Mapped[str] = mapped_column(String(16), nullable=False)
    description: Mapped[str] = mapped_column(String(1000), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


# US-29: a course code is unique per regulation within a college (a course with
# no regulation counts as its own regulation). Migration 0015.
Index(
    "uq_course_code_regulation",
    Course.institution_id,
    Course.code,
    func.coalesce(Course.regulation, ""),
    unique=True,
)


class ClassGroup(Base):
    """A class, section or batch that students enroll into."""

    __tablename__ = "class_groups"
    __table_args__ = (
        UniqueConstraint("institution_id", "name", name="uq_class_group_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), default="class", nullable=False)
    grade_level_id: Mapped[int | None] = mapped_column(
        ForeignKey("grade_levels.id", ondelete="SET NULL"), nullable=True
    )
    term_id: Mapped[int | None] = mapped_column(
        ForeignKey("terms.id", ondelete="SET NULL"), nullable=True
    )
    course_id: Mapped[int | None] = mapped_column(
        ForeignKey("courses.id", ondelete="SET NULL"), nullable=True
    )


class TeacherAssignment(Base):
    __tablename__ = "teacher_assignments"
    __table_args__ = (
        UniqueConstraint(
            "teacher_user_id", "class_group_id", name="uq_teacher_assignment"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    teacher_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    class_group_id: Mapped[int] = mapped_column(
        ForeignKey("class_groups.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class Enrollment(Base):
    __tablename__ = "enrollments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    class_group_id: Mapped[int] = mapped_column(
        ForeignKey("class_groups.id", ondelete="CASCADE"), nullable=False, index=True
    )
    term_id: Mapped[int | None] = mapped_column(
        ForeignKey("terms.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(16), default=EnrollmentStatus.active.value, nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    ended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class ProgrammeLevel(str, enum.Enum):
    ug = "ug"
    pg = "pg"
    diploma = "diploma"
    phd = "phd"
    legacy = "legacy"  # created by the US-34 backfill; to be re-filed by an admin


class Programme(Base):
    """A degree programme, e.g. B.Tech CSE (ADR-0001)."""

    __tablename__ = "programmes"
    __table_args__ = (
        UniqueConstraint("institution_id", "code", name="uq_programme_code"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    department_id: Mapped[int | None] = mapped_column(
        ForeignKey("departments.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    level: Mapped[str] = mapped_column(
        String(16), default=ProgrammeLevel.ug.value, nullable=False
    )
    semesters: Mapped[int] = mapped_column(Integer, default=8, nullable=False)
    regulation: Mapped[str | None] = mapped_column(String(32), nullable=True)
    is_legacy: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class ProgrammeCourse(Base):
    """A course placed in one semester of a programme (shared courses allowed)."""

    __tablename__ = "programme_courses"
    __table_args__ = (
        UniqueConstraint("programme_id", "course_id", name="uq_programme_course"),
        Index("ix_programme_courses_semester", "programme_id", "semester"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    programme_id: Mapped[int] = mapped_column(
        ForeignKey("programmes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    course_id: Mapped[int] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    semester: Mapped[int] = mapped_column(Integer, nullable=False)


class Batch(Base):
    """An intake of a programme, e.g. 2023-27."""

    __tablename__ = "batches"
    __table_args__ = (
        UniqueConstraint("programme_id", "name", name="uq_batch_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    programme_id: Mapped[int] = mapped_column(
        ForeignKey("programmes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    start_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    end_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    current_semester: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Backfill source (US-34): the old grade level this batch stands for.
    legacy_grade_level_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class Section(Base):
    __tablename__ = "sections"
    __table_args__ = (
        UniqueConstraint("batch_id", "name", name="uq_section_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    batch_id: Mapped[int] = mapped_column(
        ForeignKey("batches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    legacy_class_group_id: Mapped[int | None] = mapped_column(
        Integer, nullable=True, unique=True
    )


class CourseOffering(Base):
    """A course taught in a term to one or more sections (ADR-0001)."""

    __tablename__ = "course_offerings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Required for new offerings; legacy ones may have no course.
    course_id: Mapped[int | None] = mapped_column(
        ForeignKey("courses.id", ondelete="SET NULL"), nullable=True, index=True
    )
    term_id: Mapped[int | None] = mapped_column(
        ForeignKey("terms.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    # US-31: "section" registers every student of the linked sections (core
    # courses); "selected" registers only chosen students from them (electives).
    registration_mode: Mapped[str] = mapped_column(
        String(16), default="section", server_default="section", nullable=False
    )
    legacy_class_group_id: Mapped[int | None] = mapped_column(
        Integer, nullable=True, unique=True
    )


class OfferingSection(Base):
    __tablename__ = "offering_sections"
    __table_args__ = (
        UniqueConstraint("offering_id", "section_id", name="uq_offering_section"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    offering_id: Mapped[int] = mapped_column(
        ForeignKey("course_offerings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    section_id: Mapped[int] = mapped_column(
        ForeignKey("sections.id", ondelete="CASCADE"), nullable=False, index=True
    )


class OfferingFaculty(Base):
    __tablename__ = "offering_faculty"
    __table_args__ = (
        UniqueConstraint("offering_id", "user_id", name="uq_offering_faculty"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    offering_id: Mapped[int] = mapped_column(
        ForeignKey("course_offerings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    legacy_assignment_id: Mapped[int | None] = mapped_column(
        Integer, nullable=True, unique=True
    )


class CourseRegistration(Base):
    """A student registered for a course offering (replaces enrolments)."""

    __tablename__ = "course_registrations"
    __table_args__ = (
        Index("ix_course_registrations_offering_status", "offering_id", "status"),
        Index("ix_course_registrations_student_status", "student_user_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    offering_id: Mapped[int] = mapped_column(
        ForeignKey("course_offerings.id", ondelete="CASCADE"), nullable=False
    )
    student_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(
        String(16), default=EnrollmentStatus.active.value, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    ended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    legacy_enrollment_id: Mapped[int | None] = mapped_column(
        Integer, nullable=True, unique=True
    )


class StudentProfile(Base):
    """A student's programme, batch, section and current semester in one college."""

    __tablename__ = "student_profiles"
    __table_args__ = (
        UniqueConstraint("institution_id", "user_id", name="uq_student_profile"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    programme_id: Mapped[int | None] = mapped_column(
        ForeignKey("programmes.id", ondelete="SET NULL"), nullable=True
    )
    batch_id: Mapped[int | None] = mapped_column(
        ForeignKey("batches.id", ondelete="SET NULL"), nullable=True
    )
    section_id: Mapped[int | None] = mapped_column(
        ForeignKey("sections.id", ondelete="SET NULL"), nullable=True
    )
    current_semester: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # True while the profile only mirrors a backfilled enrolment (US-34); an
    # admin edit sets it False and the backfill then leaves it alone.
    legacy_derived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class Invitation(Base):
    __tablename__ = "invitations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    role: Mapped[str] = mapped_column(String(64), nullable=False)
    register_number: Mapped[str | None] = mapped_column(String(64), nullable=True)
    token_hash: Mapped[str] = mapped_column(
        String(64), unique=True, nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(
        String(16), default=InvitationStatus.pending.value, nullable=False, index=True
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    created_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    accepted_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class RosterImport(Base):
    __tablename__ = "roster_imports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    total_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    valid_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    errors: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class QuestionType(str, enum.Enum):
    single_mcq = "single_mcq"
    multi_mcq = "multi_mcq"
    true_false = "true_false"
    numerical = "numerical"
    # US-11: answered in words and marked by staff (no options, no key).
    short_answer = "short_answer"
    essay = "essay"


# US-11: types a student answers in words, marked by hand.
DESCRIPTIVE_TYPES = (QuestionType.short_answer.value, QuestionType.essay.value)
# Longest answer a student may write, in characters.
ANSWER_TEXT_LIMITS = {QuestionType.short_answer.value: 1000, QuestionType.essay.value: 10000}


class QuestionStatus(str, enum.Enum):
    draft = "draft"
    in_review = "in_review"
    approved = "approved"
    rejected = "rejected"


class Difficulty(str, enum.Enum):
    easy = "easy"
    medium = "medium"
    hard = "hard"


class BloomLevel(str, enum.Enum):
    """US-42: revised Bloom's taxonomy, lowest to highest."""

    remember = "remember"
    understand = "understand"
    apply = "apply"
    analyze = "analyze"
    evaluate = "evaluate"
    create = "create"


class SyllabusTopic(Base):
    """A unit/topic in an institution's syllabus (optionally hierarchical)."""

    __tablename__ = "syllabus_topics"
    __table_args__ = (
        UniqueConstraint("institution_id", "name", "parent_id", name="uq_topic_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    course_id: Mapped[int | None] = mapped_column(
        ForeignKey("courses.id", ondelete="SET NULL"), nullable=True
    )
    grade_level_id: Mapped[int | None] = mapped_column(
        ForeignKey("grade_levels.id", ondelete="SET NULL"), nullable=True
    )
    term_id: Mapped[int | None] = mapped_column(
        ForeignKey("terms.id", ondelete="SET NULL"), nullable=True
    )
    parent_id: Mapped[int | None] = mapped_column(
        ForeignKey("syllabus_topics.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)


class LearningObjective(Base):
    __tablename__ = "learning_objectives"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    topic_id: Mapped[int] = mapped_column(
        ForeignKey("syllabus_topics.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    description: Mapped[str] = mapped_column(String(1000), nullable=False)


class Document(Base):
    """A privately-stored syllabus/material upload. Content is never executed."""

    __tablename__ = "documents"
    __table_args__ = (UniqueConstraint("course_id", "chapter_no", name="uq_document_chapter"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    uploaded_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(128), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    # Old uploads: a path on the server's disk. New uploads (US-43): a key in
    # the configured storage backend (object storage when deployed).
    storage_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    storage_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # US-43: a course syllabus or unit notes, with extracted text sections.
    course_id: Mapped[int | None] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), nullable=True, index=True
    )
    # US-65: about the college itself (exam rules, dates, contacts), not a course.
    for_college: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false(), nullable=False)
    title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # US-134: a chapter of the course's textbook; one file per number.
    chapter_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # none (not a syllabus) | ready | no_text (e.g. a scan that nobody has read yet)
    text_status: Mapped[str] = mapped_column(String(16), default="none", nullable=False)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # US-135: scanned pages the AI has not read (yet); NULL in files from before.
    # While scan_job runs, the file is "reading".
    scan_pages: Mapped[list | None] = mapped_column(JSON, nullable=True)
    scan_job_id: Mapped[int | None] = mapped_column(
        ForeignKey("generation_jobs.id", ondelete="SET NULL", name="fk_documents_scan_job"),
        nullable=True,
    )
    # US-61: the chatbot may answer students of this course from this document.
    shared_with_students: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    shared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    shared_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # US-126: students of the course may open the file itself. A decision of its
    # own: sharing with the chatbot never makes a file readable.
    readable_by_students: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    readable_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    readable_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class ChatSettings(Base):
    """US-61: a college's chatbot switch, and its limits (US-63). No row = off."""

    __tablename__ = "chat_settings"

    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), primary_key=True
    )
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # US-63: questions per student per day; the chatbot's share of the monthly AI
    # budget; and, with the college's own AI key, questions per month instead.
    daily_limit: Mapped[int] = mapped_column(Integer, default=20, nullable=False)
    budget_percent: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    monthly_questions: Mapped[int] = mapped_column(Integer, default=2000, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class ChatThread(Base):
    """US-60: one student's chat about one course. Only they can read it;
    deleted after 90 days without activity."""

    __tablename__ = "chat_threads"
    __table_args__ = (
        Index("ix_chat_threads_owner", "user_id", "institution_id", "last_activity_at"),
        Index("ix_chat_threads_activity", "last_activity_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    course_id: Mapped[int | None] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), nullable=True)  # NULL: the college itself (US-65)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    last_activity_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class ChatTurn(Base):
    """US-60: one question and its answer. The browser's ``client_id`` makes
    sending the same question twice harmless."""

    __tablename__ = "chat_turns"
    __table_args__ = (
        UniqueConstraint("user_id", "client_id", name="uq_chat_turn_client"),
        Index("ix_chat_turns_thread", "thread_id", "id"),
        Index("ix_chat_turns_status_created", "status", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    thread_id: Mapped[int] = mapped_column(ForeignKey("chat_threads.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    client_id: Mapped[str] = mapped_column(String(64), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    # pending, answered, not_found, distress, declined, failed
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    answer: Mapped[str] = mapped_column(Text, default="", nullable=False)
    sources: Mapped[list] = mapped_column(JSON, default=list, nullable=False)  # [{title, label}]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class ChatReport(Base):
    """US-64: a copy of one answer a student doubts. Staff see it without who
    sent it. It stays when the chat is deleted, and goes after 180 days."""

    __tablename__ = "chat_reports"
    __table_args__ = (
        UniqueConstraint("turn_id", name="uq_chat_report_turn"),
        Index("ix_chat_reports_course", "institution_id", "course_id", "created_at"),
        Index("ix_chat_reports_created", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False)
    # NULL: about the college itself (US-81)
    course_id: Mapped[int | None] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), nullable=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    turn_id: Mapped[int | None] = mapped_column(ForeignKey("chat_turns.id", ondelete="SET NULL"), nullable=True)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    sources: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    correction: Mapped[str | None] = mapped_column(Text, nullable=True)
    corrected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    corrected_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # Set while the correction is one of the course's shared documents.
    document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"), nullable=True)


class ChatUsage(Base):
    """US-63: chatbot questions and cost per course and month. Never says who
    asked, and stays when chats are deleted."""

    __tablename__ = "chat_usage"
    __table_args__ = (
        Index("uq_chat_usage_course", "institution_id", "month", text("coalesce(course_id, 0)"), unique=True),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False)
    month: Mapped[date] = mapped_column(Date, nullable=False)
    course_id: Mapped[int | None] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), nullable=True)  # NULL: the college itself (US-65)
    questions: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cost_inr: Mapped[Decimal] = mapped_column(Numeric(14, 4), default=Decimal("0"), nullable=False)


class ChatCharge(Base):
    """US-63: one question's place in the limits: the daily count and the money
    held while the AI answers. No question text, and deleted after a week."""

    __tablename__ = "chat_charges"
    __table_args__ = (
        Index("ix_chat_charges_user_day", "institution_id", "user_id", "day"),
        Index("ix_chat_charges_status_created", "status", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    course_id: Mapped[int | None] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), nullable=True)  # NULL: the college itself (US-65)
    # Staff trying the chatbot: no daily limit, but it uses the budget.
    trial: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    day: Mapped[date] = mapped_column(Date, nullable=False)  # both in the college's time zone
    month: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="pending", nullable=False)  # pending, done, failed
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    own_key: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    reserved_inr: Mapped[Decimal] = mapped_column(Numeric(12, 4), default=Decimal("0"), nullable=False)
    cost_inr: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class DocumentSection(Base):
    """US-43: one page or heading-delimited section of a syllabus's text.

    On PostgreSQL the table also has a generated ``search`` column (migration
    0036, see chat_search.SEARCH_COLUMN), which the ORM does not know about."""

    __tablename__ = "document_sections"
    __table_args__ = (UniqueConstraint("document_id", "position", name="uq_document_section_position"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    page_from: Mapped[int | None] = mapped_column(Integer, nullable=True)
    page_to: Mapped[int | None] = mapped_column(Integer, nullable=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    char_count: Mapped[int] = mapped_column(Integer, nullable=False)


class Question(Base):
    """Logical question. Content lives in immutable QuestionVersion rows."""

    __tablename__ = "questions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Null institution_id marks a platform-global question (managed in Phase 5).
    institution_id: Mapped[int | None] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=True, index=True
    )
    is_global: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    withdrawn: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # US-106: staff allow this question in practice tests (whose answers
    # students see after submitting). Practice pools use only these.
    allowed_in_practice: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    # US-132: a student has been given it in practice, so it stays there.
    practice_shown: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    # Provenance for a global question contributed by an institution: the
    # private version it was copied from. Never exposed to other institutions.
    shared_from_version_id: Mapped[int | None] = mapped_column(
        ForeignKey(
            "question_versions.id",
            ondelete="SET NULL",
            use_alter=True,
            name="fk_questions_shared_from_version",
        ),
        nullable=True,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    versions: Mapped[list["QuestionVersion"]] = relationship(
        back_populates="question",
        cascade="all, delete-orphan",
        foreign_keys="QuestionVersion.question_id",
    )


class QuestionVersion(Base):
    __tablename__ = "question_versions"
    __table_args__ = (
        UniqueConstraint("question_id", "version_no", name="uq_question_version_no"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    question_id: Mapped[int] = mapped_column(
        ForeignKey("questions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    type: Mapped[str] = mapped_column(String(16), nullable=False)
    text: Mapped[str] = mapped_column(String(4000), nullable=False)
    explanation: Mapped[str | None] = mapped_column(String(4000), nullable=True)

    course_id: Mapped[int | None] = mapped_column(
        ForeignKey("courses.id", ondelete="SET NULL"), nullable=True
    )
    topic_id: Mapped[int | None] = mapped_column(
        ForeignKey("syllabus_topics.id", ondelete="SET NULL"), nullable=True, index=True
    )
    objective_id: Mapped[int | None] = mapped_column(
        ForeignKey("learning_objectives.id", ondelete="SET NULL"), nullable=True
    )
    grade_level_id: Mapped[int | None] = mapped_column(
        ForeignKey("grade_levels.id", ondelete="SET NULL"), nullable=True
    )
    term_id: Mapped[int | None] = mapped_column(
        ForeignKey("terms.id", ondelete="SET NULL"), nullable=True
    )
    # Institution-independent classification (normalized lower-case) so the
    # same subject can be matched across institutions in the global library.
    # topics_key is ",topic-a,topic-b," to allow portable substring matching.
    subject: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    grade_label: Mapped[str | None] = mapped_column(String(64), nullable=True)
    topics_key: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    difficulty: Mapped[str] = mapped_column(
        String(16), default=Difficulty.medium.value, nullable=False
    )
    # US-42: Bloom's level and Course Outcome (of course_id).
    bloom_level: Mapped[str | None] = mapped_column(String(16), nullable=True)
    co_id: Mapped[int | None] = mapped_column(
        ForeignKey("course_outcomes.id", ondelete="SET NULL"), nullable=True, index=True
    )
    marks: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    # Numerical answer key (type == numerical). Stored as text to avoid float drift.
    numerical_answer: Mapped[str | None] = mapped_column(String(64), nullable=True)
    numerical_tolerance: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # US-11: a model answer for short-answer and essay questions (staff only).
    model_answer: Mapped[str | None] = mapped_column(Text, nullable=True)

    source: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # US-43: the syllabus and section an AI question was generated from.
    source_document_id: Mapped[int | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    source_section: Mapped[str | None] = mapped_column(String(120), nullable=True)
    # Gap #3: the reviewer's reason when this version was rejected (staff only).
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(16), default=QuestionStatus.draft.value, nullable=False, index=True
    )
    created_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # Provenance: set when this version originated from an AI generation job.
    generation_job_id: Mapped[int | None] = mapped_column(
        ForeignKey("generation_jobs.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # US-12: an image shown with the question (alt text is required with it).
    image_id: Mapped[int | None] = mapped_column(
        ForeignKey("question_images.id", ondelete="SET NULL"), nullable=True, index=True
    )
    image_alt: Mapped[str | None] = mapped_column(String(300), nullable=True)

    question: Mapped["Question"] = relationship(
        back_populates="versions", foreign_keys=[question_id]
    )
    options: Mapped[list["QuestionOption"]] = relationship(
        back_populates="version", cascade="all, delete-orphan"
    )


class GlobalAdoption(Base):
    """An institution's explicit choice to use an approved global question.

    Only adopted global questions are eligible for that institution's exam
    pools. topic_id optionally maps the question onto the adopter's own
    syllabus topic so topic-specific blueprint rules can select it.
    """

    __tablename__ = "global_adoptions"
    __table_args__ = (
        UniqueConstraint(
            "institution_id", "question_version_id", name="uq_global_adoption"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question_version_id: Mapped[int] = mapped_column(
        ForeignKey("question_versions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # US-114: the course whose exams may draw this question by rule. Without one
    # it can only be chosen by hand.
    course_id: Mapped[int | None] = mapped_column(
        ForeignKey("courses.id", ondelete="SET NULL", name="fk_global_adoptions_course_id"),
        nullable=True,
    )
    topic_id: Mapped[int | None] = mapped_column(
        ForeignKey("syllabus_topics.id", ondelete="SET NULL"), nullable=True
    )
    adopted_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class QuestionOption(Base):
    __tablename__ = "question_options"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    question_version_id: Mapped[int] = mapped_column(
        ForeignKey("question_versions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    text: Mapped[str] = mapped_column(String(2000), nullable=False)
    # Answer key — never serialized to students.
    is_correct: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    order_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # US-12: an optional image shown with the option.
    image_id: Mapped[int | None] = mapped_column(
        ForeignKey("question_images.id", ondelete="SET NULL"), nullable=True, index=True
    )
    image_alt: Mapped[str | None] = mapped_column(String(300), nullable=True)

    version: Mapped["QuestionVersion"] = relationship(back_populates="options")


class QuestionImage(Base):
    """US-12: an uploaded image for questions and options of one college. The
    bytes live in private storage (``app.storage``) under an app-made key;
    versions point at it, so an image never changes under a frozen exam."""

    __tablename__ = "question_images"
    __table_args__ = (
        UniqueConstraint("storage_key", name="uq_question_images_storage_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    storage_key: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(32), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    uploaded_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class ExamStatus(str, enum.Enum):
    draft = "draft"
    awaiting_approval = "awaiting_approval"
    approved = "approved"
    scheduled = "scheduled"
    live = "live"
    closed = "closed"
    results_pending = "results_pending"
    published = "published"
    archived = "archived"
    cancelled = "cancelled"


class ResultReleaseRule(str, enum.Enum):
    manual = "manual"
    after_close = "after_close"


class Exam(Base):
    __tablename__ = "exams"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    created_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(24), default=ExamStatus.draft.value, nullable=False, index=True
    )

    # Cohort / syllabus scope
    course_id: Mapped[int | None] = mapped_column(
        ForeignKey("courses.id", ondelete="SET NULL"), nullable=True
    )
    grade_level_id: Mapped[int | None] = mapped_column(
        ForeignKey("grade_levels.id", ondelete="SET NULL"), nullable=True
    )
    term_id: Mapped[int | None] = mapped_column(
        ForeignKey("terms.id", ondelete="SET NULL"), nullable=True
    )
    class_group_id: Mapped[int | None] = mapped_column(
        ForeignKey("class_groups.id", ondelete="SET NULL"), nullable=True
    )
    # College model (ADR-0001, US-34): the course offering this exam is for.
    # Backfilled from class_group_id; the app switches to it in US-32.
    course_offering_id: Mapped[int | None] = mapped_column(
        ForeignKey("course_offerings.id", ondelete="SET NULL"), nullable=True, index=True
    )
    exam_type: Mapped[str | None] = mapped_column(String(24), nullable=True)
    weightage: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    # US-108: a supplementary exam names its (held, regular) original exam and a
    # pass mark in marks of the original; see services/exam_audience.py.
    original_exam_id: Mapped[int | None] = mapped_column(
        ForeignKey("exams.id", ondelete="CASCADE", name="fk_exams_original_exam_id"),
        nullable=True, index=True,
    )
    pass_mark: Mapped[Decimal | None] = mapped_column(Numeric(7, 2), nullable=True)
    # US-130: only for a skill test.
    skill_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    pass_percent: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Blueprint
    num_questions: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, default=60, nullable=False)
    attempt_limit: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    # Distribution: list of {type, difficulty?, topic_id?, count}
    distribution: Mapped[list | None] = mapped_column(JSON, nullable=True)
    # US-115: ids of questions chosen by hand, in paper order; the rules above
    # fill the rest. Approval pins the latest approved version of each.
    chosen_question_ids: Mapped[list | None] = mapped_column(JSON, nullable=True)
    randomize: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    late_entry_minutes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Gap #3: why the exam was last sent back to draft; cleared on approval.
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    negative_marking: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    result_release_rule: Mapped[str] = mapped_column(
        String(16), default=ResultReleaseRule.manual.value, nullable=False
    )

    # Scheduling: timestamps stored in UTC; display zone kept separately.
    timezone: Mapped[str] = mapped_column(String(64), default="UTC", nullable=False)
    start_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    end_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Result release (Phase 8)
    results_published: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    results_published_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    results_published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Freeze on approval
    frozen: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    frozen_snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    approved_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    questions: Mapped[list["ExamQuestion"]] = relationship(
        back_populates="exam", cascade="all, delete-orphan"
    )


class ExamQuestion(Base):
    """A pinned approved question version selected into an exam's pool."""

    __tablename__ = "exam_questions"
    __table_args__ = (
        UniqueConstraint(
            "exam_id", "question_version_id", name="uq_exam_question_version"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    exam_id: Mapped[int] = mapped_column(
        ForeignKey("exams.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question_version_id: Mapped[int] = mapped_column(
        ForeignKey("question_versions.id", ondelete="RESTRICT"), nullable=False
    )
    order_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    exam: Mapped["Exam"] = relationship(back_populates="questions")


class AttemptStatus(str, enum.Enum):
    in_progress = "in_progress"
    submitted = "submitted"
    expired = "expired"


class ExamAttempt(Base):
    __tablename__ = "exam_attempts"
    __table_args__ = (
        UniqueConstraint(
            "exam_id", "student_user_id", "attempt_no", name="uq_attempt_no"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    exam_id: Mapped[int] = mapped_column(
        ForeignKey("exams.id", ondelete="CASCADE"), nullable=False, index=True
    )
    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    attempt_no: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), default=AttemptStatus.in_progress.value, nullable=False, index=True
    )
    # Immutable snapshot: ordered question version ids + per-attempt option order
    # + marks/blueprint/marking rules. Answer keys are NOT stored here.
    snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    deadline_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    submitted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    auto_submitted: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    answers: Mapped[list["AttemptAnswer"]] = relationship(
        back_populates="attempt", cascade="all, delete-orphan"
    )


class AttemptAnswer(Base):
    __tablename__ = "attempt_answers"
    __table_args__ = (
        UniqueConstraint(
            "attempt_id", "question_version_id", name="uq_attempt_answer"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    attempt_id: Mapped[int] = mapped_column(
        ForeignKey("exam_attempts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question_version_id: Mapped[int] = mapped_column(
        ForeignKey("question_versions.id", ondelete="RESTRICT"), nullable=False
    )
    # Answer payload: {"selected_option_ids": [...]} or {"numerical_value": "x"}.
    answer: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # Monotonic server-side counter for idempotent/concurrent autosave.
    answer_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    # US-11: staff marks for a short-answer or essay answer (null = not marked).
    marks_awarded: Mapped[int | None] = mapped_column(Integer, nullable=True)
    mark_comment: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    marked_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    marked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    attempt: Mapped["ExamAttempt"] = relationship(back_populates="answers")


class AttemptScore(Base):
    __tablename__ = "attempt_scores"
    __table_args__ = (
        UniqueConstraint("attempt_id", name="uq_attempt_score"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    attempt_id: Mapped[int] = mapped_column(
        ForeignKey("exam_attempts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    exam_id: Mapped[int] = mapped_column(
        ForeignKey("exams.id", ondelete="CASCADE"), nullable=False, index=True
    )
    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    total_marks: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    awarded_marks: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    score_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    breakdown: Mapped[list | None] = mapped_column(JSON, nullable=True)
    scored_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    scored_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class ScoreHistory(Base):
    """Append-only record of every scoring run and manual correction."""

    __tablename__ = "score_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    attempt_id: Mapped[int] = mapped_column(
        ForeignKey("exam_attempts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    score_version: Mapped[int] = mapped_column(Integer, nullable=False)
    total_marks: Mapped[int] = mapped_column(Integer, nullable=False)
    awarded_marks: Mapped[int] = mapped_column(Integer, nullable=False)
    breakdown: Mapped[list | None] = mapped_column(JSON, nullable=True)
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # US-11: "marking" when a staff mark changed the score; null for automatic
    # scoring and for corrections (which carry a reason).
    kind: Mapped[str | None] = mapped_column(String(16), nullable=True)
    scored_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class GenerationStatus(str, enum.Enum):
    pending = "pending"
    running = "running"
    completed = "completed"
    failed = "failed"
    cancelled = "cancelled"  # US-120


class GenerationJob(Base):
    __tablename__ = "generation_jobs"
    __table_args__ = (
        Index("ix_generation_jobs_status_created", "status", "created_at"),
        # US-39: usage reports group a college's jobs by month.
        Index("ix_generation_jobs_inst_month", "institution_id", "spend_month"),
        # An idempotency key is unique per requesting user, never across
        # colleges (a key reused elsewhere must not return someone else's job).
        UniqueConstraint(
            "requested_by_user_id", "idempotency_key", name="uq_generation_idempotency_user"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Null institution_id = a platform-global generation job.
    institution_id: Mapped[int | None] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=True, index=True
    )
    is_global: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    requested_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(
        String(16), default=GenerationStatus.pending.value, nullable=False, index=True
    )
    params: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # Idempotency key dedupes repeated submits of the same batch.
    idempotency_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    requested_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    stored_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rejected_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duplicate_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    usage: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # US-36: tokens and their cost in INR (NULL cost = no price for the model).
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost_inr: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), nullable=True)
    # First day of the college-time-zone month the cost was charged to.
    spend_month: Mapped[date | None] = mapped_column(Date, nullable=True)
    # US-37: estimate held against the budget while the job runs. It stays on
    # the job afterwards as a record; the job status says whether it is live.
    reserved_inr: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), nullable=True)
    # US-59: made with the college's own provider key, so it has no platform cost.
    own_key: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, server_default=text("false")
    )
    # What the AI was asked for: "questions", "paper" (US-111), "marking" (US-113) or "scan" (US-135).
    kind: Mapped[str] = mapped_column(
        String(16), default="questions", nullable=False, server_default="questions"
    )
    # US-39: the catalogue course the questions are for (optional), for usage by course.
    course_id: Mapped[int | None] = mapped_column(
        ForeignKey("courses.id", ondelete="SET NULL"), nullable=True
    )
    error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # US-119 (ADR-0008): the queue of question requests. `request` is what was
    # asked for (ids and choices, never prompts or keys), so any worker can do it.
    request: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    done_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False, server_default="0")
    restarts: Mapped[int] = mapped_column(Integer, default=0, nullable=False, server_default="0")
    # Which worker has the job, so one that was given up cannot finish it later.
    worker: Mapped[str | None] = mapped_column(String(32), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancel_requested: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, server_default=text("false")
    )
    # When the person who asked saw that it had finished.
    seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class AiPlatformSettings(Base):
    """Single-row platform AI settings (US-36). Row id is always 1."""

    __tablename__ = "ai_platform_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    default_college_budget_inr: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    # US-39: monthly platform budget for global-library generation (NULL = not set).
    # Shown against global spend; not enforced yet.
    global_monthly_budget_inr: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class InstitutionEmail(Base):
    """US-138: a college's own mail server. Used only while ``in_use``, which a
    successful test email turns on and any change of the settings turns off."""

    __tablename__ = "institution_email"

    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), primary_key=True
    )
    sender_name: Mapped[str] = mapped_column(String(100), nullable=False)
    sender_email: Mapped[str] = mapped_column(String(254), nullable=False)
    host: Mapped[str] = mapped_column(String(253), nullable=False)
    port: Mapped[int] = mapped_column(Integer, nullable=False)
    username: Mapped[str] = mapped_column(String(254), nullable=False)
    encrypted_password: Mapped[str] = mapped_column(Text, nullable=False)
    in_use: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, server_default=text("false"))
    problem: Mapped[str | None] = mapped_column(String(16), nullable=True)  # why the last email failed
    problem_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class AiProviderKey(Base):
    """An AI provider key saved in the portal (US-59). NULL institution = the
    platform's key. Only the encrypted key and its last 4 characters are kept."""

    __tablename__ = "ai_provider_keys"
    __table_args__ = (
        Index("uq_ai_provider_key_owner", text("coalesce(institution_id, 0)"), "provider", unique=True),
        # At most one key in use per owner.
        Index(
            "uq_ai_provider_key_in_use", text("coalesce(institution_id, 0)"), unique=True,
            postgresql_where=text("in_use"), sqlite_where=text("in_use"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int | None] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=True
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    encrypted_key: Mapped[str] = mapped_column(Text, nullable=False)
    last4: Mapped[str] = mapped_column(String(4), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    # US-63: the chatbot's model; NULL = the same model as question generation.
    chat_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    # US-135: the model that reads scanned pages (it must see pictures); NULL = the same.
    scan_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    in_use: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, server_default=text("false"))
    tested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    test_ok: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class AiModelPrice(Base):
    """INR price per million tokens for one provider model (US-36)."""

    __tablename__ = "ai_model_prices"
    __table_args__ = (UniqueConstraint("provider", "model", name="uq_ai_model_price"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    input_inr_per_million: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    output_inr_per_million: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class AiMonthlySpend(Base):
    """A college's AI spend for one month in its own time zone (US-36).

    US-37 locks this row to reserve budget, so there is exactly one row per
    college and month.
    """

    __tablename__ = "ai_monthly_spend"

    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), primary_key=True
    )
    month: Mapped[date] = mapped_column(Date, primary_key=True)
    spent_inr: Mapped[Decimal] = mapped_column(
        Numeric(14, 4), default=Decimal("0"), nullable=False
    )
    # Sum of estimates held by running jobs (US-37).
    reserved_inr: Mapped[Decimal] = mapped_column(
        Numeric(14, 4), default=Decimal("0"), nullable=False
    )
    # US-63: the chatbot's part of the two totals above.
    chat_spent_inr: Mapped[Decimal] = mapped_column(
        Numeric(14, 4), default=Decimal("0"), nullable=False, server_default="0"
    )
    chat_reserved_inr: Mapped[Decimal] = mapped_column(
        Numeric(14, 4), default=Decimal("0"), nullable=False, server_default="0"
    )
    job_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # US-38: one-off top-ups for this month (added to the college's budget).
    topup_inr: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("0"), nullable=False
    )
    # US-38: when the 80% warning went out for this month (once per month).
    warned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (
        Index("ix_audit_events_institution_created", "institution_id", "created_at"),
        Index("ix_audit_events_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    institution_id: Mapped[int | None] = mapped_column(
        ForeignKey("institutions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    target: Mapped[str | None] = mapped_column(String(255), nullable=True)
    detail: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class PushDevice(Base):
    """A phone that gets messages (US-104), for whoever is signed in on it."""

    __tablename__ = "push_devices"
    __table_args__ = (UniqueConstraint("device_id", name="uq_push_device"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # The Firebase installation id. It is only useful with our Firebase key.
    device_id: Mapped[str] = mapped_column(String(255), nullable=False)
    kinds: Mapped[list] = mapped_column(JSON, nullable=False)  # push_service.KINDS
    language: Mapped[str] = mapped_column(String(8), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Notification(Base):
    """Email outbox (gap #1, 2026-12-22): one row per person per event.

    Rows are written in the same transaction as the event (so a rolled-back
    change sends nothing) and delivered by the scheduler tick. The payload holds
    ids only; names and addresses are read when the email is built.
    """

    __tablename__ = "notifications"
    __table_args__ = (
        UniqueConstraint("dedupe_key", name="uq_notifications_dedupe"),
        Index("ix_notifications_due", "status", "not_before"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int | None] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=True, index=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    channel: Mapped[str] = mapped_column(String(8), nullable=False, default="email", server_default="email")  # or push
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    dedupe_key: Mapped[str] = mapped_column(String(200), nullable=False)
    # pending -> sending -> sent | skipped | failed (pending again after a retryable failure)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    not_before: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class PasswordReset(Base):
    """US-58: one reset of a whole college's passwords (students, staff or all).
    Holds counts and ids only. ``link_user_ids`` are the people without an
    email, until their links are downloaded."""

    __tablename__ = "password_resets"
    __table_args__ = (UniqueConstraint("institution_id", "idempotency_key", name="uq_password_resets_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False)
    actor_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    scope: Mapped[str] = mapped_column(String(16), nullable=False)  # all | students | staff
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False)
    counts: Mapped[dict] = mapped_column(JSON, nullable=False)
    link_user_ids: Mapped[list] = mapped_column(JSON, nullable=False)
    links_downloaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class DeletionStatus(str, enum.Enum):
    open = "open"
    withdrawn = "withdrawn"
    declined = "declined"
    done = "done"


class DeletionRequest(Base):
    """US-105: a person asked one of their colleges to delete their account."""

    __tablename__ = "deletion_requests"
    __table_args__ = (
        Index(
            "uq_deletion_request_open", "user_id", "institution_id", unique=True,
            postgresql_where=text("status = 'open'"), sqlite_where=text("status = 'open'"),
        ),
        Index("ix_deletion_requests_college", "institution_id", "status", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    institution_id: Mapped[int] = mapped_column(ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default=DeletionStatus.open.value, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # Why the college declined.
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)


class StudentAccommodation(Base):
    """Extra time for one student (US-17, gap #7): for one exam, or for every
    exam of the college when exam_id is NULL (an exam-specific row wins).
    Applied when an attempt starts. College Admins only; faculty never see it."""

    __tablename__ = "student_accommodations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    exam_id: Mapped[int | None] = mapped_column(
        ForeignKey("exams.id", ondelete="CASCADE"), nullable=True, index=True
    )
    extra_percent: Mapped[int] = mapped_column(Integer, nullable=False)
    created_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


# One row per student per exam, and one "all exams" row (exam_id NULL). Migration 0032.
Index(
    "uq_student_accommodation",
    StudentAccommodation.institution_id,
    StudentAccommodation.student_user_id,
    func.coalesce(StudentAccommodation.exam_id, 0),
    unique=True,
)


class AttemptIntegrityEvent(Base):
    """US-18 (gap #10): evidence for human review, never an automatic penalty.

    kind "device": the IP and browser an attempt was started or resumed from
    (server-recorded). kind "left_tab": the student left the exam tab for
    `duration_seconds` (browser-reported, deduplicated by client_event_id).
    """

    __tablename__ = "attempt_integrity_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    attempt_id: Mapped[int] = mapped_column(
        ForeignKey("exam_attempts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)
    client_event_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


Index(
    "uq_integrity_client_event",
    AttemptIntegrityEvent.attempt_id,
    AttemptIntegrityEvent.client_event_id,
    unique=True,
)


class PaperImport(Base):
    """US-111: a question paper that waits on the check screen for 10 days.
    Only its text is kept, never the file. Seen only by the person who
    uploaded it. The status is that of its job."""

    __tablename__ = "paper_imports"
    __table_args__ = (Index("ix_paper_imports_owner", "institution_id", "user_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    job_id: Mapped[int] = mapped_column(ForeignKey("generation_jobs.id", ondelete="CASCADE"), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    # The found questions with the person's changes (paper_import_service).
    questions: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)


class AttemptSignal(Base):
    """US-112: when the exam screen of an attempt last reported. A table of its
    own, so it never waits for the attempt's row lock."""

    __tablename__ = "attempt_signals"

    attempt_id: Mapped[int] = mapped_column(
        ForeignKey("exam_attempts.id", ondelete="CASCADE"), primary_key=True, autoincrement=False
    )
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class MarkSuggestion(Base):
    """US-113: the AI's suggestion for one written answer. For staff only, never
    counted, and deleted when results are published."""

    __tablename__ = "mark_suggestions"

    answer_id: Mapped[int] = mapped_column(
        ForeignKey("attempt_answers.id", ondelete="CASCADE"), primary_key=True, autoincrement=False
    )
    marks: Mapped[int] = mapped_column(Integer, nullable=False)
    covered: Mapped[list] = mapped_column(JSON, nullable=False)
    missing: Mapped[list] = mapped_column(JSON, nullable=False)
    check_closely: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class SuggestionStatus(str, enum.Enum):
    new = "new"
    under_review = "under_review"
    planned = "planned"
    done = "done"
    not_planned = "not_planned"


class Suggestion(Base):
    """US-116 to US-121: what a college's staff want from MasterMinds. The
    `shared_*` texts are copies that the Super Admin checked for other colleges."""

    __tablename__ = "suggestions"
    __table_args__ = (UniqueConstraint("author_id", "client_id", name="uq_suggestions_client"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(
        ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    author_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    client_id: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    area: Mapped[str | None] = mapped_column(String(16), nullable=True)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), default=SuggestionStatus.new.value, nullable=False, index=True
    )
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Super Admins only.
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    shared_title: Mapped[str | None] = mapped_column(String(120), nullable=True)
    shared_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    shared_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    shared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class SuggestionVote(Base):
    """One vote per person, whatever college they used. The college is only for
    counting how many colleges want an idea."""

    __tablename__ = "suggestion_votes"

    suggestion_id: Mapped[int] = mapped_column(
        ForeignKey("suggestions.id", ondelete="CASCADE"), primary_key=True, autoincrement=False
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, autoincrement=False
    )
    institution_id: Mapped[int] = mapped_column(ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class PracticeSession(Base):
    """US-124: one practice a student started by themselves. Never an exam:
    nothing here is in a report or counts for marks."""

    __tablename__ = "practice_sessions"
    __table_args__ = (
        UniqueConstraint("user_id", "client_id", name="uq_practice_session_client"),
        Index("ix_practice_sessions_owner", "user_id", "institution_id", "id"),
        Index("ix_practice_sessions_course", "course_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), nullable=False)
    client_id: Mapped[str] = mapped_column(String(64), nullable=False)
    mistakes: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)  # US-125
    topic: Mapped[str | None] = mapped_column(String(128), nullable=True)
    co_id: Mapped[int | None] = mapped_column(ForeignKey("course_outcomes.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PracticeItem(Base):
    """One question of a practice. ``answered_at`` set means checked: the
    student has seen the key and the answer is final."""

    __tablename__ = "practice_items"
    __table_args__ = (
        Index("ix_practice_items_session", "session_id", "order_index"),
        Index("ix_practice_items_version", "question_version_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("practice_sessions.id", ondelete="CASCADE"), nullable=False)
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"), nullable=False)
    question_version_id: Mapped[int] = mapped_column(
        ForeignKey("question_versions.id", ondelete="CASCADE"), nullable=False
    )
    order_index: Mapped[int] = mapped_column(Integer, nullable=False)
    option_order: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    answer: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    correct: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PracticeMistake(Base):
    """US-125: a practice question the student got wrong. It goes once they get
    it right on two different days. Never a question from a marked exam."""

    __tablename__ = "practice_mistakes"
    __table_args__ = (Index("ix_practice_mistakes_course", "user_id", "course_id"),)

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, autoincrement=False
    )
    question_id: Mapped[int] = mapped_column(
        ForeignKey("questions.id", ondelete="CASCADE"), primary_key=True, autoincrement=False
    )
    institution_id: Mapped[int] = mapped_column(ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), nullable=False)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    right_on: Mapped[date | None] = mapped_column(Date, nullable=True)


class Certificate(Base):
    """US-130: a student passed a skill test. ``ended_reason`` set means that
    it is not valid: score (corrected below the pass mark), withdrawn, account."""

    __tablename__ = "certificates"
    __table_args__ = (
        UniqueConstraint("exam_id", "user_id", name="uq_certificate_exam_student"),
        Index("ix_certificates_student", "user_id", "institution_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    number: Mapped[str] = mapped_column(String(16), unique=True, nullable=False)
    institution_id: Mapped[int] = mapped_column(ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id", ondelete="CASCADE"), nullable=False)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ended_reason: Mapped[str | None] = mapped_column(String(16), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_note: Mapped[str | None] = mapped_column(String(500), nullable=True)


class QuestionReport(Base):
    """US-129: a student says that a question looks wrong. Staff never learn
    who (no endpoint returns ``user_id``). ``decided_at`` set means answered."""

    __tablename__ = "question_reports"
    __table_args__ = (
        UniqueConstraint("user_id", "institution_id", "question_id", name="uq_question_report_student"),
        Index("ix_question_reports_list", "institution_id", "decided_at", "question_id"),
        Index("ix_question_reports_question", "question_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    institution_id: Mapped[int] = mapped_column(ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"), nullable=False)
    question_version_id: Mapped[int] = mapped_column(
        ForeignKey("question_versions.id", ondelete="CASCADE"), nullable=False
    )
    course_id: Mapped[int | None] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), nullable=True)
    reason: Mapped[str] = mapped_column(String(16), nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    outcome: Mapped[str | None] = mapped_column(String(16), nullable=True)
    reply: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

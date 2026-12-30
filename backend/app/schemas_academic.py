"""Pydantic schemas for Phase 3 institution & academic administration."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from app.schemas import NEW_PASSWORD_MAX


# --- Institution onboarding ---
class RegistrationCreate(BaseModel):
    institution_name: str = Field(min_length=1, max_length=255)
    requested_code: str = Field(min_length=2, max_length=64)
    contact_name: str = Field(min_length=1, max_length=255)
    contact_email: EmailStr


class RegistrationOut(BaseModel):
    id: int
    institution_name: str
    requested_code: str
    contact_name: str
    contact_email: str
    status: str


class RegistrationApprove(BaseModel):
    admin_email: EmailStr
    admin_full_name: str = Field(min_length=1, max_length=255)
    admin_password: str | None = Field(default=None, min_length=8, max_length=NEW_PASSWORD_MAX)


class RegistrationReject(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


class InstitutionOut(BaseModel):
    id: int
    name: str
    code: str
    status: str


# --- Academic structure ---
class AcademicYearCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    start_date: date | None = None
    end_date: date | None = None
    is_current: bool = False


class TermCreate(BaseModel):
    academic_year_id: int
    name: str = Field(min_length=1, max_length=64)
    sequence: int = 1
    start_date: date | None = None
    end_date: date | None = None


class GradeLevelCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    kind: str = "school_grade"
    sequence: int = 1


class DepartmentCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    code: str | None = Field(default=None, max_length=64)


class CourseCreate(BaseModel):
    """A catalogue course (US-29). The code is unique per regulation in a college."""

    name: str = Field(min_length=1, max_length=255)
    code: str = Field(min_length=1, max_length=64)
    department_id: int | None = None
    credits: Decimal | None = Field(default=None, ge=0, le=40)
    course_type: Literal["theory", "lab", "project", "elective"] | None = None
    regulation: str | None = Field(default=None, max_length=32)

    @field_validator("name", "code")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("This field is required")
        return v

    @field_validator("credits")
    @classmethod
    def _credits(cls, v: Decimal | None) -> Decimal | None:
        if v is not None and (v * 2) % 1 != 0:
            raise ValueError("Credits must be a whole or half number")
        return v

    @field_validator("regulation")
    @classmethod
    def _regulation(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip()
        return v or None


class ProgrammeCourseIn(BaseModel):
    """Place a course in a programme semester: an existing course, or a new one."""

    semester: int = Field(ge=1, le=12)
    course_id: int | None = None
    new_course: CourseCreate | None = None

    @model_validator(mode="after")
    def _one_source(self):
        if (self.course_id is None) == (self.new_course is None):
            raise ValueError("Give either course_id or new_course")
        return self


class ProgrammeCourseMove(BaseModel):
    semester: int = Field(ge=1, le=12)


class ClassGroupCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    kind: str = "class"
    grade_level_id: int | None = None
    term_id: int | None = None
    course_id: int | None = None


class IdNameOut(BaseModel):
    id: int
    name: str


# --- Provisioning ---
class InvitationCreate(BaseModel):
    role: str
    email: EmailStr | None = None
    register_number: str | None = Field(default=None, max_length=64)


class InvitationOut(BaseModel):
    id: int
    role: str
    email: str | None
    status: str


class InvitationAccept(BaseModel):
    token: str = Field(min_length=1)
    full_name: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=8, max_length=NEW_PASSWORD_MAX)


class InvitationJoin(BaseModel):
    token: str = Field(min_length=1, max_length=200)


class StudentSelfRegister(BaseModel):
    institution_code: str = Field(min_length=1)
    register_number: str = Field(min_length=1, max_length=64)
    full_name: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=8, max_length=NEW_PASSWORD_MAX)
    email: EmailStr | None = None


class MembershipApprove(BaseModel):
    user_id: int


class TeacherAssignmentCreate(BaseModel):
    teacher_user_id: int
    class_group_id: int


class EnrollmentCreate(BaseModel):
    student_user_id: int
    class_group_id: int
    term_id: int | None = None


class EnrollmentTransfer(BaseModel):
    enrollment_id: int
    new_class_group_id: int
    term_id: int | None = None


# --- Roster CSV import ---
class RosterRequest(BaseModel):
    csv_text: str = Field(min_length=1, max_length=2_000_000)
    class_group_code: str | None = None
    commit: bool = False


class RosterError(BaseModel):
    row: int
    message: str


class RosterResult(BaseModel):
    import_id: int
    status: str
    total_rows: int
    valid_rows: int
    error_rows: int
    errors: list[RosterError]
    committed: bool


# --- Programmes (US-28) ---
PROGRAMME_LEVELS = ("ug", "pg", "diploma", "phd")


class ProgrammeIn(BaseModel):
    """Create or edit a programme. The "legacy" level is reserved for migrated data."""

    department_id: int
    name: str = Field(min_length=1, max_length=255)
    code: str = Field(min_length=1, max_length=32)
    level: Literal["ug", "pg", "diploma", "phd"]
    semesters: int = Field(ge=1, le=12)
    regulation: str | None = Field(default=None, max_length=32)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("Name is required")
        return v

    @field_validator("code")
    @classmethod
    def _code(cls, v: str) -> str:
        v = v.strip().upper()
        if not v or not all(c.isalnum() or c in "-_." for c in v):
            raise ValueError("Use letters, digits, '-', '_' or '.' in the code")
        if v.startswith("_"):
            raise ValueError("Codes starting with '_' are reserved")
        return v

    @field_validator("regulation")
    @classmethod
    def _regulation(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip()
        return v or None


# --- Batches, sections and student details (US-30) ---
def _clean_name(v: str) -> str:
    v = " ".join(v.split())
    if not v:
        raise ValueError("Name is required")
    return v


class SectionIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)

    _name = field_validator("name")(classmethod(lambda cls, v: _clean_name(v)))


class BatchIn(BaseModel):
    programme_id: int
    name: str = Field(min_length=1, max_length=64)
    start_year: int | None = Field(default=None, ge=1950, le=2200)
    end_year: int | None = Field(default=None, ge=1950, le=2200)
    current_semester: int = Field(default=1, ge=1, le=12)
    sections: list[str] = Field(default_factory=list, max_length=26)

    _name = field_validator("name")(classmethod(lambda cls, v: _clean_name(v)))

    @field_validator("sections")
    @classmethod
    def _sections(cls, v: list[str]) -> list[str]:
        out: list[str] = []
        for s in v:
            s = " ".join(s.split())
            if not s:
                continue
            if len(s) > 128:
                raise ValueError("Section names are at most 128 characters")
            if s.upper() in {x.upper() for x in out}:
                raise ValueError(f"Section {s} is listed twice")
            out.append(s)
        return out

    @model_validator(mode="after")
    def _years(self):
        if self.start_year and self.end_year and self.end_year < self.start_year:
            raise ValueError("The end year cannot be before the start year")
        return self


class BatchUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    start_year: int | None = Field(default=None, ge=1950, le=2200)
    end_year: int | None = Field(default=None, ge=1950, le=2200)

    _name = field_validator("name")(classmethod(lambda cls, v: _clean_name(v)))

    @model_validator(mode="after")
    def _years(self):
        if self.start_year and self.end_year and self.end_year < self.start_year:
            raise ValueError("The end year cannot be before the start year")
        return self


class BatchPromote(BaseModel):
    """`from_semester` must match the batch's semester, so a repeated click is refused."""

    from_semester: int = Field(ge=1, le=12)


class StudentImportRequest(BaseModel):
    csv_text: str = Field(min_length=1, max_length=2_000_000)
    commit: bool = False


class StudentIn(BaseModel):
    """Gap #2: a College Admin adds one student or corrects one student's record."""

    full_name: str = Field(min_length=1, max_length=255)
    email: EmailStr | None = None
    roll_number: str = Field(min_length=1, max_length=64)
    programme_id: int
    batch_id: int
    section_id: int
    current_semester: int | None = Field(default=None, ge=1, le=12)

    @field_validator("full_name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("Enter the student's name")
        return v

    @field_validator("roll_number")
    @classmethod
    def _roll(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Enter a roll number")
        return v

    @field_validator("email", mode="before")
    @classmethod
    def _email(cls, v):
        if isinstance(v, str):
            v = v.strip().lower()
            return v or None
        return v


# --- Course offerings and registrations (US-31) ---
class OfferingIn(BaseModel):
    course_id: int
    term_id: int
    name: str | None = Field(default=None, max_length=255)
    registration_mode: Literal["section", "selected"] = "section"
    section_ids: list[int] = Field(min_length=1, max_length=50)
    faculty_user_ids: list[int] = Field(default_factory=list, max_length=20)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = " ".join(v.split())
        return v or None


class OfferingUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    section_ids: list[int] = Field(min_length=1, max_length=50)
    faculty_user_ids: list[int] = Field(default_factory=list, max_length=20)

    _name = field_validator("name")(classmethod(lambda cls, v: _clean_name(v)))


class RegistrationAdd(BaseModel):
    student_user_ids: list[int] = Field(min_length=1, max_length=1000)

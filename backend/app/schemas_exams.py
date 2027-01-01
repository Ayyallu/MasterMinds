"""Schemas for Phase 6 exam authoring, blueprint and approval."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models import DESCRIPTIVE_TYPES, BloomLevel, Difficulty, QuestionType, ResultReleaseRule


def _check_zone(value: str | None) -> str | None:
    if value is None or not value.strip():
        return None
    try:
        ZoneInfo(value.strip())
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError(f"Unknown time zone: {value}")
    return value.strip()


EXAM_TYPES = ("CIA-1", "CIA-2", "Mid-semester", "End-semester", "Quiz", "Practical", "Practice",
              "Supplementary", "Skill test")
ExamType = Literal["CIA-1", "CIA-2", "Mid-semester", "End-semester", "Quiz", "Practical", "Practice",
                   "Supplementary", "Skill test"]
WEIGHTAGE_MSG = "Enter a weightage between 0 and 100"
# US-106: practice tests never count, so their weightage is always 0.
PRACTICE = "Practice"
PRACTICE_WEIGHTAGE_MSG = "A practice test never counts in internal marks, so its weightage is 0"
# US-106 with US-11: a practice result is instant, so no answer may need marking.
PRACTICE_OBJECTIVE_MSG = (
    "Practice tests use only single-answer, multi-select, true/false and numerical "
    "questions, because short-answer and essay answers need marking"
)
# US-133
PRACTICE_LEVEL_MSG = "Practice uses only easy and medium questions"
# US-108: counts in its original exam's slot, so it has no weightage of its own.
SUPPLEMENTARY = "Supplementary"
PASS_MARK_MSG = "Enter a pass mark between 0 and the original exam's total marks"
# US-130: gives a certificate to who passes, and never counts either.
SKILL_TEST = "Skill test"
PASS_PERCENT_MSG = "Enter a pass mark between 1 and 100 percent"


# US-115: how many questions of one exam can be chosen by hand.
MAX_CHOSEN = 200


class DistributionRule(BaseModel):
    count: int = Field(ge=1)
    type: QuestionType | None = None
    difficulty: Difficulty | None = None
    topic_id: int | None = None
    # US-15: a topic as it is written on the questions; capitals do not matter.
    topic: str | None = Field(default=None, max_length=120)
    # US-42: build papers by Bloom's level and Course Outcome.
    bloom_level: BloomLevel | None = None
    co_id: int | None = None

    @field_validator("topic")
    @classmethod
    def _topic(cls, value: str | None) -> str | None:
        # A comma separates topics, so one name never holds any.
        return " ".join((value or "").replace(",", " ").split()) or None


class ExamCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    course_id: int | None = None
    grade_level_id: int | None = None
    term_id: int | None = None
    class_group_id: int | None = None  # pre-US-32 target; prefer course_offering_id
    course_offering_id: int | None = None
    exam_type: ExamType | None = None
    weightage: Decimal | None = None
    # US-108: only for a Supplementary exam. Pass mark is in marks of the original.
    original_exam_id: int | None = None
    pass_mark: Decimal | None = None
    # US-130: only for a Skill test.
    skill_name: str | None = None
    pass_percent: int | None = None
    duration_minutes: int = Field(default=60, ge=1)
    attempt_limit: int = Field(default=1, ge=1)
    distribution: list[DistributionRule] = Field(default_factory=list, max_length=100)
    # US-115: questions chosen by hand. A client that leaves the key out (older
    # app builds) keeps the exam's choice.
    chosen_question_ids: list[int] = Field(default_factory=list, max_length=MAX_CHOSEN)
    randomize: bool = True
    # Minutes after the start a student may still begin; 0 = any time in the window.
    late_entry_minutes: int = Field(default=0, ge=0, le=1440)
    negative_marking: bool = False
    result_release_rule: ResultReleaseRule = ResultReleaseRule.manual
    # None means "use the institution's configured time zone".
    timezone: str | None = None
    start_at: datetime | None = None
    end_at: datetime | None = None

    @field_validator("timezone")
    @classmethod
    def _valid_zone(cls, value: str | None) -> str | None:
        return _check_zone(value)

    @field_validator("skill_name")
    @classmethod
    def _skill(cls, value: str | None) -> str | None:
        value = " ".join((value or "").split())
        if len(value) > 120:
            raise ValueError("The skill can be up to 120 characters")
        return value or None

    @field_validator("weightage", mode="before")
    @classmethod
    def _weightage(cls, value):
        if value is None or value == "":
            return None
        try:
            num = Decimal(str(value))
        except Exception:
            raise ValueError(WEIGHTAGE_MSG)
        if not num.is_finite() or num < 0 or num > 100 or num != num.quantize(Decimal("0.01")):
            raise ValueError(WEIGHTAGE_MSG)
        return num.quantize(Decimal("0.01"))

    @field_validator("pass_mark", mode="before")
    @classmethod
    def _pass_mark(cls, value):
        if value is None or value == "":
            return None
        try:
            num = Decimal(str(value))
        except Exception:
            raise ValueError(PASS_MARK_MSG)
        if not num.is_finite() or num < 0 or num > 99999 or num != num.quantize(Decimal("0.01")):
            raise ValueError(PASS_MARK_MSG)
        return num.quantize(Decimal("0.01"))

    @model_validator(mode="after")
    def _check_schedule(self) -> "ExamCreate":
        if self.course_offering_id is not None and self.exam_type is None:
            raise ValueError("Choose an exam type")
        if self.exam_type == PRACTICE:
            if self.weightage not in (None, Decimal(0)):
                raise ValueError(PRACTICE_WEIGHTAGE_MSG)
            self.weightage = Decimal("0.00")
            if any(r.type is not None and r.type.value in DESCRIPTIVE_TYPES for r in self.distribution):
                raise ValueError(PRACTICE_OBJECTIVE_MSG)
            if any(r.difficulty == Difficulty.hard for r in self.distribution):
                raise ValueError(PRACTICE_LEVEL_MSG)
        if self.exam_type == SKILL_TEST:
            if self.weightage not in (None, Decimal(0)):
                raise ValueError("A skill test never counts in internal marks, so its weightage is 0")
            self.weightage = Decimal("0.00")
            if self.skill_name is None:
                raise ValueError("Name the skill")
            if self.pass_percent is None or not 1 <= self.pass_percent <= 100:
                raise ValueError(PASS_PERCENT_MSG)
        else:
            self.skill_name = self.pass_percent = None
        if self.exam_type == SUPPLEMENTARY:
            if self.original_exam_id is None:
                raise ValueError("Choose the original exam")
            if self.pass_mark is None:
                raise ValueError(PASS_MARK_MSG)
        elif self.exam_type is not None and self.weightage is None:
            raise ValueError(WEIGHTAGE_MSG)
        if self.start_at and self.end_at and self.end_at <= self.start_at:
            raise ValueError("The end time must be after the start time")
        return self


class ChoiceSearch(BaseModel):
    """US-115: approved questions that can be chosen for an exam of this offering."""

    course_offering_id: int
    exam_id: int | None = None  # the exam being edited, left out of "used in"
    practice: bool = False
    type: QuestionType | None = None
    difficulty: Difficulty | None = None
    bloom_level: BloomLevel | None = None
    co_id: int | None = None
    text: str | None = Field(default=None, max_length=200)
    # Only questions that no exam has used yet.
    unused: bool = False
    page: int = Field(default=1, ge=1, le=1000)


class RejectIn(BaseModel):
    """Gap #3: why an exam or question is sent back; shown to its author."""

    reason: str = Field(max_length=500)

    @field_validator("reason")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 3:
            raise ValueError("A reason is required")
        return value


class AccommodationIn(BaseModel):
    """US-17: extra time for one student, for one exam or (exam_id null) all exams."""

    student_user_id: int
    exam_id: int | None = None
    extra_percent: int

    @field_validator("extra_percent")
    @classmethod
    def _range(cls, value: int) -> int:
        if not 1 <= value <= 200:
            raise ValueError("Enter extra time between 1 and 200 percent")
        return value


class ReviewIn(BaseModel):
    """Optional body of a question review; a reason is required to reject."""

    reason: str | None = Field(default=None, max_length=500)

    @field_validator("reason")
    @classmethod
    def _strip(cls, value: str | None) -> str | None:
        value = " ".join((value or "").split())
        return value or None


class CancelIn(BaseModel):
    """Why an exam is being called off; kept in the audit log."""

    reason: str = Field(min_length=3, max_length=500)

    @field_validator("reason")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 3:
            raise ValueError("Give a reason of at least 3 characters")
        return value


class ScheduleIn(BaseModel):
    start_at: datetime
    end_at: datetime
    timezone: str | None = None

    @field_validator("timezone")
    @classmethod
    def _valid_zone(cls, value: str | None) -> str | None:
        return _check_zone(value)

    @model_validator(mode="after")
    def _check(self) -> "ScheduleIn":
        if self.end_at <= self.start_at:
            raise ValueError("The end time must be after the start time")
        return self


class ExamOut(BaseModel):
    id: int
    # US-33: the department of the exam's course (decides which HoD may approve).
    department_id: int | None = None
    title: str
    status: str
    num_questions: int
    duration_minutes: int
    attempt_limit: int
    late_entry_minutes: int = 0
    rejection_reason: str | None = None
    rejected_at: datetime | None = None
    randomize: bool
    result_release_rule: str
    frozen: bool
    start_at: datetime | None
    end_at: datetime | None
    timezone: str
    class_group_id: int | None = None
    class_group_name: str | None = None
    course_offering_id: int | None = None
    offering_name: str | None = None
    exam_type: str | None = None
    weightage: float | None = None
    # US-108: the exam a supplementary exam is for, its pass mark, and (on the
    # single-exam read) how many students it reaches now.
    original_exam_id: int | None = None
    original_exam_title: str | None = None
    pass_mark: float | None = None
    # US-130: only for a skill test.
    skill_name: str | None = None
    pass_percent: int | None = None
    audience_count: int | None = None
    # Total marks fixed on approval (frozen paper); None before approval.
    total_marks: int | None = None
    results_published: bool = False
    negative_marking: bool = False
    distribution: list[dict] = Field(default_factory=list)
    chosen_question_ids: list[int] = Field(default_factory=list)


class ExamPage(BaseModel):
    """US-24"""

    items: list[ExamOut]
    total: int
    page: int
    page_size: int
    next_page: int | None

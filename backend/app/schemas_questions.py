"""Schemas for Phase 4 syllabus & question bank, incl. validation rules."""
from __future__ import annotations

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models import DESCRIPTIVE_TYPES, BloomLevel, Difficulty, QuestionType
from app.schemas_exams import PRACTICE_LEVEL_MSG, PRACTICE_OBJECTIVE_MSG

MODEL_ANSWER_MAX = 10000


# --- Syllabus ---
class TopicCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    course_id: int | None = None
    grade_level_id: int | None = None
    term_id: int | None = None
    parent_id: int | None = None


class ObjectiveCreate(BaseModel):
    topic_id: int
    description: str = Field(min_length=1, max_length=1000)
    code: str | None = Field(default=None, max_length=64)


# --- Questions ---
class ImageRef(BaseModel):
    """US-12: an uploaded image (POST /institutions/{id}/question-images) and
    its alt text. The alt text is checked by the service so the refusal reads
    "Describe the image for screen-reader users"."""

    id: int
    alt: str = Field(default="", max_length=2000)


class OptionIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    is_correct: bool = False
    # US-12: left out on an edit, the image of the previous version's option
    # with the same text is kept; null removes it.
    image: ImageRef | None = None


class QuestionCreate(BaseModel):
    type: QuestionType
    text: str = Field(min_length=1, max_length=4000)
    explanation: str | None = Field(default=None, max_length=4000)
    difficulty: Difficulty = Difficulty.medium
    marks: int = Field(default=1, ge=1)
    # US-42: Bloom's level and a Course Outcome of course_id.
    bloom_level: BloomLevel | None = None
    co_id: int | None = None
    course_id: int | None = None
    topic_id: int | None = None
    objective_id: int | None = None
    grade_level_id: int | None = None
    term_id: int | None = None
    source: str | None = Field(default=None, max_length=255)
    # Institution-independent classification used for cross-institution reuse.
    subject: str | None = Field(default=None, max_length=128)
    grade: str | None = Field(default=None, max_length=64)
    topics: list[str] = Field(default_factory=list, max_length=20)

    # US-12: left out on an edit, the previous version's image is kept;
    # null removes it.
    image: ImageRef | None = None

    options: list[OptionIn] = Field(default_factory=list, max_length=26)
    numerical_answer: str | None = None
    numerical_tolerance: str | None = None
    # US-11: staff-only model answer of a short-answer or essay question.
    model_answer: str | None = Field(default=None, max_length=MODEL_ANSWER_MAX)
    # US-132: only for a new question; later PUT .../practice changes it.
    for_practice: bool = False

    @model_validator(mode="after")
    def _practice(self) -> "QuestionCreate":
        if self.for_practice and self.type.value in DESCRIPTIVE_TYPES:
            raise ValueError(PRACTICE_OBJECTIVE_MSG)
        if self.for_practice and self.difficulty == Difficulty.hard:
            raise ValueError(PRACTICE_LEVEL_MSG)
        return self

    @model_validator(mode="after")
    def _validate_by_type(self) -> "QuestionCreate":
        t = self.type
        if t.value in DESCRIPTIVE_TYPES:
            if self.options:
                raise ValueError("Short-answer and essay questions have no options")
            if self.numerical_answer is not None or self.numerical_tolerance is not None:
                raise ValueError("Only numerical questions use numerical_answer")
            self.model_answer = (self.model_answer or "").strip() or None
            return self
        if self.model_answer is not None and self.model_answer.strip():
            raise ValueError("Only short-answer and essay questions have a model answer")
        self.model_answer = None
        if t == QuestionType.numerical:
            if self.options:
                raise ValueError("Numerical questions must not have options")
            if self.numerical_answer is None:
                raise ValueError("Numerical questions require numerical_answer")
            _ensure_float(self.numerical_answer, "numerical_answer")
            if self.numerical_tolerance is not None:
                _ensure_float(self.numerical_tolerance, "numerical_tolerance")
            return self

        # Option-based types.
        if self.numerical_answer is not None:
            raise ValueError("Only numerical questions use numerical_answer")

        texts = [o.text.strip().lower() for o in self.options]
        if len(texts) != len(set(texts)):
            raise ValueError("Option texts must be unique")
        correct = [o for o in self.options if o.is_correct]

        if t == QuestionType.true_false:
            labels = {o.text.strip().lower() for o in self.options}
            if labels != {"true", "false"}:
                raise ValueError("True/False must have exactly 'True' and 'False' options")
            if len(correct) != 1:
                raise ValueError("True/False must have exactly one correct option")
        elif t == QuestionType.single_mcq:
            if len(self.options) < 2:
                raise ValueError("Single-answer MCQ needs at least two options")
            if len(correct) != 1:
                raise ValueError("Single-answer MCQ must have exactly one correct option")
        elif t == QuestionType.multi_mcq:
            if len(self.options) < 2:
                raise ValueError("Multi-select MCQ needs at least two options")
            if len(correct) < 1:
                raise ValueError("Multi-select MCQ needs at least one correct option")
        return self


def _ensure_float(value: str, field: str) -> None:
    from app.numbers import parse_bounded

    if parse_bounded(value) is None:
        raise ValueError(f"{field} must be a number")


class OptionOut(BaseModel):
    id: int
    text: str
    order_index: int
    is_correct: bool | None = None  # present for staff, stripped for students


class QuestionVersionOut(BaseModel):
    question_id: int
    version_id: int
    version_no: int
    type: str
    text: str
    explanation: str | None
    difficulty: str
    marks: int
    status: str
    bloom_level: str | None = None
    co_id: int | None = None
    co_code: str | None = None
    course_id: int | None = None
    options: list[OptionOut]
    numerical_answer: str | None = None
    numerical_tolerance: str | None = None
    model_answer: str | None = None


class QuestionSearch(BaseModel):
    course_id: int | None = None
    grade_level_id: int | None = None
    term_id: int | None = None
    topic_id: int | None = None
    objective_id: int | None = None
    type: QuestionType | None = None
    difficulty: Difficulty | None = None
    status: str | None = None
    subject: str | None = Field(default=None, max_length=128)
    grade: str | None = Field(default=None, max_length=64)
    topic: str | None = Field(default=None, max_length=128)
    # US-42
    co_id: int | None = None
    bloom_level: BloomLevel | None = None
    # US-13: true lists only retired questions; default lists only active ones.
    retired: bool = False
    # US-82: only versions this person wrote.
    mine: bool = False
    # US-106: true lists only questions allowed in practice, false only the others.
    practice: bool | None = None
    # US-114: only questions without a course (no course's exams draw them).
    no_course: bool = False
    # US-119: only the questions made by this AI request.
    job_id: int | None = None
    # US-129: only this question (from Reported questions).
    question_id: int | None = None


class PracticeUpdate(BaseModel):
    """US-106: allow a question in practice tests, or stop allowing it."""

    allowed: bool


class VersionIds(BaseModel):
    """US-110: questions to approve or submit together."""

    version_ids: list[int] = Field(min_length=1, max_length=50)


class SetCourse(VersionIds):
    """US-114: give questions without a course the course they belong to."""

    course_id: int


class TagsUpdate(BaseModel):
    """US-42: change a version's Bloom's level and Course Outcome in place."""

    bloom_level: BloomLevel | None = None
    co_id: int | None = None


class OutcomeIn(BaseModel):
    code: str = Field(min_length=1, max_length=32)
    description: str = Field(min_length=1, max_length=1000)

    @field_validator("description")
    @classmethod
    def _trim(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("Enter a description")
        return v


# --- Cross-institution library reuse ---
class ShareToGlobalRequest(BaseModel):
    """Optional classification overrides when contributing to the global library."""

    subject: str | None = Field(default=None, max_length=128)
    grade: str | None = Field(default=None, max_length=64)
    topics: list[str] | None = Field(default=None, max_length=20)


class LibraryMatchRequest(BaseModel):
    subject: str = Field(min_length=1, max_length=128)
    question_type: QuestionType | None = None
    difficulty: Difficulty | None = None
    grade: str | None = Field(default=None, max_length=64)
    topics: list[str] = Field(default_factory=list, max_length=20)
    count: int = Field(default=10, ge=1, le=200)


class AdoptRequest(BaseModel):
    version_ids: list[int] = Field(min_length=1, max_length=200)
    topic_id: int | None = None
    # US-114: the course whose exams may draw them; also sets or changes the
    # course of questions that are already in use.
    course_id: int | None = None

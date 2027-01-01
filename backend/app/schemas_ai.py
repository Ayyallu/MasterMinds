"""Schemas for Phase 5 AI generation."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models import DESCRIPTIVE_TYPES, Difficulty, QuestionType
from app.schemas_exams import PRACTICE_LEVEL_MSG


INSTRUCTIONS_MAX = 500
INSTRUCTIONS_MSG = "Instructions can be up to 500 characters"


MAX_REQUEST_QUESTIONS = 200
MIX_TOTAL_MSG = "A request can have up to 200 questions"
MIX_DUPLICATE_MSG = "Each question type can appear once in the mix"
TYPE_COUNT_MSG = "Choose a question type and how many questions"
SPLIT_MSG = "The difficulty split must add up to 100%"
MAX_CHAPTERS = 20
CHAPTERS_MSG = "Choose either whole chapters or pages of one document"
# US-11: AI makes only the objective types; short-answer and essay are written by staff.
OBJECTIVE_ONLY_MSG = "AI makes only single-answer, multi-select, true/false and numerical questions"
AI_TYPE_COUNT = len(QuestionType) - len(DESCRIPTIVE_TYPES)


def _objective(t: QuestionType | None) -> QuestionType | None:
    if t is not None and t.value in DESCRIPTIVE_TYPES:
        raise ValueError(OBJECTIVE_ONLY_MSG)
    return t


class MixPart(BaseModel):
    """US-41: one question type and how many of it."""

    question_type: QuestionType
    count: int = Field(ge=1, le=MAX_REQUEST_QUESTIONS)

    @field_validator("question_type")
    @classmethod
    def _objective_type(cls, v: QuestionType) -> QuestionType:
        return _objective(v)


class DifficultySplit(BaseModel):
    """US-41: percentages of easy/medium/hard questions (must add up to 100)."""

    easy: int = Field(ge=0, le=100)
    medium: int = Field(ge=0, le=100)
    hard: int = Field(ge=0, le=100)

    @model_validator(mode="after")
    def _sums_to_100(self):
        if self.easy + self.medium + self.hard != 100:
            raise ValueError(SPLIT_MSG)
        return self


class GenerationRequest(BaseModel):
    # A single type and count, or (US-41) a `mix` of types.
    question_type: QuestionType | None = None
    count: int | None = Field(default=None, ge=1, le=MAX_REQUEST_QUESTIONS)
    mix: list[MixPart] | None = Field(default=None, min_length=1, max_length=AI_TYPE_COUNT)
    difficulty_split: DifficultySplit | None = None
    difficulty: Difficulty = Difficulty.medium
    # Limited, because they are sent to the AI and the cost is held before that.
    subject: str | None = Field(default=None, max_length=128)
    topics: list[Annotated[str, Field(max_length=120)]] = Field(default_factory=list, max_length=20)
    grade: str | None = Field(default=None, max_length=64)
    idempotency_key: str | None = Field(default=None, max_length=64)
    # US-39: optional catalogue course, so spend can be reported per course.
    course_id: int | None = None
    # US-42: limit the request to some of the course's outcomes (default: all).
    co_ids: list[int] | None = Field(default=None, max_length=20)
    # US-40: free-text instructions for the AI (style, focus), max 500 characters.
    instructions: str | None = None
    # US-43: ground the questions in an uploaded syllabus of the course; pick
    # sections (pages/units) when its text is over the size limit.
    document_id: int | None = None
    section_ids: list[int] | None = Field(default=None, max_length=1000)
    # US-136: whole chapters (syllabus documents of the course), sent part by part.
    document_ids: list[int] | None = Field(default=None, min_length=1, max_length=MAX_CHAPTERS)
    # US-133: the questions are kept for practice: easy or medium, never hard.
    for_practice: bool = False

    @field_validator("question_type")
    @classmethod
    def _objective_type(cls, v: QuestionType | None) -> QuestionType | None:
        return _objective(v)

    @field_validator("instructions", mode="before")
    @classmethod
    def _check_instructions(cls, v):
        if v is None:
            return None
        # Drop control characters (keep newlines and tabs), collapse to a trimmed string.
        text = "".join(ch for ch in str(v) if ch in "\n\t" or ch.isprintable()).strip()
        if len(text) > INSTRUCTIONS_MAX:
            raise ValueError(INSTRUCTIONS_MSG)
        return text or None

    @model_validator(mode="after")
    def _type_or_mix(self):
        if self.mix:
            types = [p.question_type for p in self.mix]
            if len(set(types)) != len(types):
                raise ValueError(MIX_DUPLICATE_MSG)
            if sum(p.count for p in self.mix) > MAX_REQUEST_QUESTIONS:
                raise ValueError(MIX_TOTAL_MSG)
        elif self.question_type is None or self.count is None:
            raise ValueError(TYPE_COUNT_MSG)
        if self.for_practice and (
            self.difficulty_split.hard > 0 if self.difficulty_split else self.difficulty == Difficulty.hard
        ):
            raise ValueError(PRACTICE_LEVEL_MSG)
        if self.document_ids and (self.document_id is not None or self.section_ids):
            raise ValueError(CHAPTERS_MSG)
        return self

    def parts(self) -> list[tuple[str, int]]:
        """(question type, count) for every part of the request."""
        if self.mix:
            return [(p.question_type.value, p.count) for p in self.mix]
        return [(self.question_type.value, self.count)]


class GenerationJobOut(BaseModel):
    id: int
    status: str
    provider: str
    model: str | None
    is_global: bool
    requested_count: int
    stored_count: int
    rejected_count: int
    duplicate_count: int
    error: str | None
    usage: dict | None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_inr: str | None = None
    # US-41: stored candidates per question type and per difficulty.
    breakdown: dict | None = None
    # US-119: where the request is. `ahead` only while it waits.
    done_count: int = 0
    ahead: int | None = None
    partial: bool = False
    # US-136: a request for whole chapters: how many parts are done. Its
    # questions are stored part by part, so cancelling keeps them.
    parts_done: int | None = None
    parts_total: int | None = None
    cancelling: bool = False
    can_cancel: bool = False
    can_retry: bool = False
    subject: str | None = None
    for_practice: bool = False
    mine: bool = True
    requested_by_name: str | None = None
    created_at: datetime | None = None
    finished_at: datetime | None = None


# --- US-36: AI budgets and model prices ---

MAX_BUDGET_INR = Decimal("10000000")  # 1 crore a month per college
MAX_PRICE_INR = Decimal("1000000")
BUDGET_MSG = "Enter a budget between 0 and 10000000 rupees"
PRICE_MSG = "Enter a price between 0 and 1000000 rupees per million tokens"


def _amount(value, step: str, maximum: Decimal, msg: str) -> Decimal:
    try:
        amount = Decimal(str(value).replace(",", "").strip())
    except Exception:
        raise ValueError(msg)
    if not amount.is_finite() or amount < 0 or amount > maximum:
        raise ValueError(msg)
    quantized = amount.quantize(Decimal(step))
    if quantized != amount:
        raise ValueError(msg)
    return quantized


class BudgetIn(BaseModel):
    monthly_budget_inr: Decimal

    @field_validator("monthly_budget_inr", mode="before")
    @classmethod
    def _check(cls, v):
        return _amount(v, "0.01", MAX_BUDGET_INR, BUDGET_MSG)


class DefaultBudgetIn(BaseModel):
    default_college_budget_inr: Decimal

    @field_validator("default_college_budget_inr", mode="before")
    @classmethod
    def _check(cls, v):
        return _amount(v, "0.01", MAX_BUDGET_INR, BUDGET_MSG)


class ModelPriceIn(BaseModel):
    provider: str = Field(min_length=1, max_length=32)
    model: str = Field(min_length=1, max_length=128)
    input_inr_per_million: Decimal
    output_inr_per_million: Decimal

    @field_validator("provider", "model", mode="before")
    @classmethod
    def _trim(cls, v):
        return v.strip() if isinstance(v, str) else v

    @field_validator("provider")
    @classmethod
    def _lower(cls, v: str) -> str:
        return v.lower()

    @field_validator("input_inr_per_million", "output_inr_per_million", mode="before")
    @classmethod
    def _price(cls, v):
        return _amount(v, "0.0001", MAX_PRICE_INR, PRICE_MSG)


# --- US-59: AI provider keys ---


class AiKeyIn(BaseModel):
    # Checked in ai_key_service, so that a refused key is never echoed back
    # inside a validation error.
    api_key: str | None = None  # None keeps the saved key
    model: str
    # US-63: the chatbot's model. None keeps the saved one, "" = same as model.
    chat_model: str | None = None
    # US-135: the model that reads scanned pages; the same rule.
    scan_model: str | None = None
    in_use: bool = True


class AiModelsIn(BaseModel):
    api_key: str | None = None  # None uses the saved key


class OwnKeyAllowedIn(BaseModel):
    allowed: bool


# --- US-38: one-off top-up for the current month ---

TOPUP_MSG = "Enter a top-up between 0.01 and 10000000 rupees"
REASON_MSG = "A reason is required"


class TopupIn(BaseModel):
    amount_inr: Decimal
    reason: str

    @field_validator("amount_inr", mode="before")
    @classmethod
    def _check_amount(cls, v):
        amount = _amount(v, "0.01", MAX_BUDGET_INR, TOPUP_MSG)
        if amount <= 0:
            raise ValueError(TOPUP_MSG)
        return amount

    @field_validator("reason", mode="before")
    @classmethod
    def _check_reason(cls, v):
        text = str(v or "").strip()
        if len(text) < 3 or len(text) > 500:
            raise ValueError(REASON_MSG)
        return text


# --- US-39: platform budget for global-library generation ---

GLOBAL_BUDGET_MSG = "Enter a budget between 0 and 10000000 rupees, or leave it empty"


class GlobalBudgetIn(BaseModel):
    global_monthly_budget_inr: Decimal | None = None

    @field_validator("global_monthly_budget_inr", mode="before")
    @classmethod
    def _check(cls, v):
        if v is None or (isinstance(v, str) and not v.strip()):
            return None
        return _amount(v, "0.01", MAX_BUDGET_INR, GLOBAL_BUDGET_MSG)

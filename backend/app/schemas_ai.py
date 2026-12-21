"""Schemas for Phase 5 AI generation."""
from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, Field, field_validator

from app.models import Difficulty, QuestionType


INSTRUCTIONS_MAX = 500
INSTRUCTIONS_MSG = "Instructions can be up to 500 characters"


class GenerationRequest(BaseModel):
    question_type: QuestionType
    count: int = Field(ge=1, le=200)
    difficulty: Difficulty = Difficulty.medium
    subject: str | None = None
    topics: list[str] = Field(default_factory=list)
    grade: str | None = None
    idempotency_key: str | None = Field(default=None, max_length=64)
    # US-39: optional catalogue course, so spend can be reported per course.
    course_id: int | None = None
    # US-40: free-text instructions for the AI (style, focus), max 500 characters.
    instructions: str | None = None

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

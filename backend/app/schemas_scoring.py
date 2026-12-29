"""Schemas for Phase 8 scoring and results."""
from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class CorrectionIn(BaseModel):
    awarded_marks: int = Field(ge=0)
    reason: str = Field(max_length=500)

    @field_validator("reason")
    @classmethod
    def _reason_required(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("A reason is required")
        return v


class MarkIn(BaseModel):
    """US-11: staff marks for one short-answer or essay answer."""

    marks: int = Field(ge=0)
    comment: str | None = Field(default=None, max_length=1000)

    @field_validator("comment")
    @classmethod
    def _trim(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return v.strip() or None

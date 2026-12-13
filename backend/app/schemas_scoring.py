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

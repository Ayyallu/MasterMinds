"""Schemas for Phase 7 student exam delivery."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class AnswerIn(BaseModel):
    selected_option_ids: list[int] | None = Field(default=None, max_length=100)
    numerical_value: str | None = None
    # US-11: the answer to a short-answer or essay question.
    text: str | None = None


class AnswerSaved(BaseModel):
    question_version_id: int
    answer_version: int
    saved: bool = True


class AttemptQuestionOut(BaseModel):
    question_version_id: int
    type: str
    text: str
    marks: int
    options: list[dict]  # {id, text} only — never answer keys
    answer: dict | None = None


class AttemptOut(BaseModel):
    id: int
    exam_id: int
    status: str
    attempt_no: int
    started_at: datetime
    deadline_at: datetime
    submitted_at: datetime | None
    seconds_remaining: int
    questions: list[AttemptQuestionOut]


class IntegrityEventIn(BaseModel):
    """US-18: one "left exam tab" period reported by the browser."""

    client_event_id: str = Field(pattern=r"^[A-Za-z0-9_-]{8,64}$")
    kind: Literal["left_tab"] = "left_tab"
    started_at: datetime
    duration_seconds: int = Field(ge=0, le=86400)


class IntegrityEventsIn(BaseModel):
    events: list[IntegrityEventIn] = Field(min_length=1, max_length=50)

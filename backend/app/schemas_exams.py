"""Schemas for Phase 6 exam authoring, blueprint and approval."""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models import QuestionType, ResultReleaseRule, Difficulty


def _check_zone(value: str | None) -> str | None:
    if value is None or not value.strip():
        return None
    try:
        ZoneInfo(value.strip())
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError(f"Unknown time zone: {value}")
    return value.strip()


class DistributionRule(BaseModel):
    count: int = Field(ge=1)
    type: QuestionType | None = None
    difficulty: Difficulty | None = None
    topic_id: int | None = None


class ExamCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    course_id: int | None = None
    grade_level_id: int | None = None
    term_id: int | None = None
    class_group_id: int | None = None
    duration_minutes: int = Field(default=60, ge=1)
    attempt_limit: int = Field(default=1, ge=1)
    distribution: list[DistributionRule] = Field(default_factory=list)
    randomize: bool = True
    late_entry_minutes: int = Field(default=0, ge=0)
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

    @model_validator(mode="after")
    def _check_schedule(self) -> "ExamCreate":
        if self.start_at and self.end_at and self.end_at <= self.start_at:
            raise ValueError("end_at must be after start_at")
        return self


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
            raise ValueError("end_at must be after start_at")
        return self


class ExamOut(BaseModel):
    id: int
    title: str
    status: str
    num_questions: int
    duration_minutes: int
    attempt_limit: int
    randomize: bool
    result_release_rule: str
    frozen: bool
    start_at: datetime | None
    end_at: datetime | None
    timezone: str
    class_group_id: int | None = None
    class_group_name: str | None = None
    results_published: bool = False
    negative_marking: bool = False
    distribution: list[dict] = Field(default_factory=list)

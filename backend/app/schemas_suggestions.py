"""US-116 to US-121: suggestions about MasterMinds."""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, BeforeValidator, Field

Kind = Literal["feature", "improvement", "problem"]
Area = Literal["exams", "questions", "results", "people", "courses", "ai", "app", "other"]
Status = Literal["new", "under_review", "planned", "done", "not_planned"]

TITLE_MSG = "Enter a title of 3 to 120 characters"
TEXT_MSG = "Describe your suggestion in 10 to 2000 characters"


def _clean(value):
    """Keeps line breaks; other control characters are dropped."""
    if not isinstance(value, str):
        return value
    return "".join(c for c in value.replace("\r\n", "\n") if c == "\n" or c.isprintable()).strip()


def _length(low: int, high: int, message: str):
    def check(value: str) -> str:
        if not low <= len(value) <= high:
            raise ValueError(message)
        return value

    return AfterValidator(check)


def _one_line(value):
    return " ".join(value.split()) if isinstance(value, str) else value


Title = Annotated[str, _length(3, 120, TITLE_MSG), BeforeValidator(_one_line)]
Body = Annotated[str, _length(10, 2000, TEXT_MSG), BeforeValidator(_clean)]
Remark = Annotated[str, _length(0, 1000, "Write up to 1000 characters"), BeforeValidator(_clean)]


class SuggestionIn(BaseModel):
    # Made by the page, so sending twice saves it once.
    client_id: str = Field(min_length=8, max_length=64)
    kind: Kind
    area: Area | None = None
    title: Title
    text: Body


class SuggestionAnswerIn(BaseModel):
    status: Status
    answer: Remark = ""
    note: Remark = ""


class SuggestionShareIn(BaseModel):
    """The text that all colleges see, checked by the Super Admin."""

    title: Title
    text: Body
    answer: Remark = ""


class VoteIn(BaseModel):
    voted: bool

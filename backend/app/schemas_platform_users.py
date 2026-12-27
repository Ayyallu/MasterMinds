"""US-44: Super Admin creates a user in any college."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.schemas import NEW_PASSWORD_MAX

CollegeRole = Literal["institution_admin", "teacher", "student"]


class CollegeUserIn(BaseModel):
    full_name: str = Field(min_length=1, max_length=255)
    email: EmailStr | None = None
    roles: list[CollegeRole] = Field(default_factory=list, max_length=3)
    central_reviewer: bool = False
    # Faculty / College Admin
    department_id: int | None = None
    # Student
    roll_number: str | None = Field(default=None, max_length=64)
    programme_id: int | None = None
    batch_id: int | None = None
    section_id: int | None = None
    current_semester: int | None = Field(default=None, ge=1, le=12)

    @field_validator("full_name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("Enter the person's name")
        return v

    @field_validator("roll_number")
    @classmethod
    def _roll(cls, v: str | None) -> str | None:
        v = (v or "").strip()
        return v or None

    @field_validator("email", mode="before")
    @classmethod
    def _email(cls, v):
        if isinstance(v, str):
            v = v.strip()
            return v or None
        return v

    @field_validator("roles")
    @classmethod
    def _roles(cls, v: list[str]) -> list[str]:
        return list(dict.fromkeys(v))


class CollegeImportIn(BaseModel):
    kind: Literal["students", "staff"]
    csv_text: str = Field(min_length=1, max_length=2_000_000)
    commit: bool = False


# --- US-46: account support across colleges ---
REASON_MSG = "A reason is required"


class AccountReasonIn(BaseModel):
    reason: str

    @field_validator("reason", mode="before")
    @classmethod
    def _reason(cls, v):
        text = " ".join(str(v or "").split())
        if len(text) < 3 or len(text) > 500:
            raise ValueError(REASON_MSG)
        return text


class PasswordResetIn(AccountReasonIn):
    """US-57: without `new_password` the user gets a one-time link; with it,
    the password works until their next sign-in, when they must replace it."""

    new_password: str | None = Field(default=None, min_length=8, max_length=NEW_PASSWORD_MAX)


class BulkResetScopeIn(BaseModel):
    scope: Literal["all", "students", "staff"]


class BulkResetIn(BulkResetScopeIn, AccountReasonIn):
    """US-58: confirmed with the college's code and a current authenticator code."""

    college_code: str = Field(min_length=1, max_length=64)
    totp_code: str = Field(min_length=6, max_length=10)
    idempotency_key: str = Field(min_length=8, max_length=64)


class CollegeRolesIn(AccountReasonIn):
    institution_id: int
    roles: list[Literal["institution_admin", "teacher"]] = Field(min_length=1, max_length=2)

    @field_validator("roles")
    @classmethod
    def _unique(cls, v):
        return sorted(set(v))

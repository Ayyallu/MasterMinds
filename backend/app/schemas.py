"""Pydantic request/response schemas for auth endpoints."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, EmailStr, Field, computed_field, model_validator


# Bounds stop oversized values from being hashed. New passwords have a tighter
# limit; the looser one still accepts any password set before it existed.
NEW_PASSWORD_MAX = 128
PASSWORD_INPUT_MAX = 1024


class LoginRequest(BaseModel):
    """Login with either an email or an institution-scoped register number."""

    password: str = Field(min_length=1, max_length=PASSWORD_INPUT_MAX)
    email: EmailStr | None = None
    institution_code: str | None = Field(default=None, max_length=100)
    register_number: str | None = Field(default=None, max_length=100)
    totp_code: str | None = Field(default=None, max_length=16)
    # Single-use code for when the authenticator is unavailable (US-05).
    recovery_code: str | None = Field(default=None, max_length=32)

    @model_validator(mode="after")
    def _one_identifier(self) -> "LoginRequest":
        has_email = self.email is not None
        has_register = (
            self.institution_code is not None and self.register_number is not None
        )
        if has_email == has_register:
            raise ValueError(
                "Provide either email, or both institution_code and "
                "register_number — not both and not neither."
            )
        return self


class TokenResponse(BaseModel):
    access_token: str
    # Omitted (null) when the refresh token was set as an httpOnly cookie.
    refresh_token: str | None = None
    token_type: str = "bearer"
    mfa_required: bool = False


class RefreshRequest(BaseModel):
    # Optional: browsers send the httpOnly cookie instead.
    refresh_token: str | None = Field(default=None, min_length=1)


class LogoutRequest(BaseModel):
    refresh_token: str | None = Field(default=None, min_length=1)
    all_sessions: bool = False
    # The phone that gets messages (US-104); it gets none after signing out.
    push_device: str | None = Field(default=None, max_length=255)


class PushDeviceIn(BaseModel):
    device_id: str = Field(min_length=1, max_length=255, pattern=r"^[A-Za-z0-9_:-]+$")
    kinds: list[Literal["exams", "results", "approvals"]] = Field(max_length=3)
    language: str = Field(max_length=8)


class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordResetConfirm(BaseModel):
    token: str = Field(min_length=1)
    new_password: str = Field(min_length=8, max_length=NEW_PASSWORD_MAX)


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=PASSWORD_INPUT_MAX)
    new_password: str = Field(min_length=8, max_length=NEW_PASSWORD_MAX)


class CurrentUser(BaseModel):
    id: int
    email: str | None
    full_name: str
    is_super_admin: bool
    roles: list[str]
    institution_ids: list[int]
    # US-33: departments this user heads (in colleges where they are active).
    hod_department_ids: list[int] = []
    # US-49: roles and headed departments per college, platform roles
    # (super admin, central reviewer) and the college the user used last.
    # Institution-scoped dependencies narrow `roles` and `hod_department_ids`
    # to the college in the route, so one college's role never applies in another.
    roles_by_institution: dict[int, list[str]] = {}
    hod_by_institution: dict[int, list[int]] = {}
    platform_roles: list[str] = []
    last_institution_id: int | None = None
    # The user's own screen language (None follows the college default).
    language: str | None = None
    mfa_enabled: bool = False
    # A Super Admin without MFA can reach only MFA setup until it is enabled.
    mfa_setup_required: bool = False
    # US-57: an administrator reset the password; only choosing a new one works.
    must_change_password: bool = False


class CollegeRef(BaseModel):
    id: int
    code: str
    name: str
    # The Super Admin has made the chatbot available to this college.
    chat_available: bool = False
    # US-122: its students may see their own internal marks.
    internal_marks: bool = False


class MeOut(CurrentUser):
    """/auth/me: the session user plus the colleges they can switch between (US-49)."""
    colleges: list[CollegeRef] = []

    @computed_field
    @property
    def chat_available(self) -> bool:
        """Available in any of the user's colleges; the screens use the college's own."""
        return any(c.chat_available for c in self.colleges)


class ActiveCollegeIn(BaseModel):
    institution_id: int


class LanguageIn(BaseModel):
    """null follows the college default."""
    language: str | None = None


class MFASetupResponse(BaseModel):
    secret: str
    otpauth_uri: str


class MFAEnableRequest(BaseModel):
    totp_code: str = Field(min_length=6, max_length=8)


class MFAEnableResponse(BaseModel):
    """Plain recovery codes, shown once; only their hashes are stored."""

    recovery_codes: list[str]


class RecoveryCodesRegenerateRequest(BaseModel):
    totp_code: str = Field(min_length=6, max_length=8)


class MfaResetRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class SuperAdminOut(BaseModel):
    id: int
    full_name: str
    email: str | None
    mfa_enabled: bool
    recovery_codes_left: int

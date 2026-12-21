"""Pydantic request/response schemas for auth endpoints."""
from __future__ import annotations

from pydantic import BaseModel, EmailStr, Field, model_validator


class LoginRequest(BaseModel):
    """Login with either an email or an institution-scoped register number."""

    password: str = Field(min_length=1)
    email: EmailStr | None = None
    institution_code: str | None = None
    register_number: str | None = None
    totp_code: str | None = None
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


class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordResetConfirm(BaseModel):
    token: str = Field(min_length=1)
    new_password: str = Field(min_length=8)


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(min_length=1)
    new_password: str = Field(min_length=8)


class CurrentUser(BaseModel):
    id: int
    email: str | None
    full_name: str
    is_super_admin: bool
    roles: list[str]
    institution_ids: list[int]
    # US-33: departments this user heads (in colleges where they are active).
    hod_department_ids: list[int] = []
    mfa_enabled: bool = False
    # A Super Admin without MFA can reach only MFA setup until it is enabled.
    mfa_setup_required: bool = False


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

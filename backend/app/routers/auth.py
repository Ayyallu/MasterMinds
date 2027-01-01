"""Authentication, session and tenant-security endpoints."""
from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app import rate_limit
from app.config import get_settings
from app.db import get_session
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.dependencies import (
    enforce_tenant_scope,
    get_current_user,
    get_current_user_allow_mfa_setup,
    require_super_admin,
    require_super_admin_allow_mfa_setup,
)
from app.models import Institution, User
from app.schemas import (
    PushDeviceIn,
    ActiveCollegeIn,
    LanguageIn,
    CollegeRef,
    CurrentUser,
    MeOut,
    LoginRequest,
    LogoutRequest,
    MFAEnableRequest,
    MFAEnableResponse,
    MFASetupResponse,
    MfaResetRequest,
    RecoveryCodesRegenerateRequest,
    SuperAdminOut,
    PasswordChangeRequest,
    PasswordResetConfirm,
    PasswordResetRequest,
    RefreshRequest,
    TokenResponse,
)
from app.security import (
    generate_totp_secret,
    totp_provisioning_uri,
    verify_totp,
)
from app.net import client_ip
from app.email import templates as email_templates
from app.services import college_email_service as college_email
from app.services.ai_job_service import maker_of
from app.services import auth_service, push_service
from app.services.auth_service import AuthError

router = APIRouter(prefix="/auth", tags=["auth"])


def _client_ip(request: Request) -> str:
    return client_ip(request)


def _wants_cookie(request: Request) -> bool:
    return request.headers.get("x-refresh-cookie") == "1"


def _set_refresh_cookie(response: Response, token: str) -> None:
    s = auth_service._settings
    response.set_cookie(
        s.refresh_cookie_name,
        token,
        max_age=s.refresh_token_ttl_days * 86400,
        path=s.refresh_cookie_path,
        httponly=True,
        secure=s.cookie_secure,
        samesite="strict",
    )


def _clear_refresh_cookie(response: Response) -> None:
    s = auth_service._settings
    response.delete_cookie(
        s.refresh_cookie_name,
        path=s.refresh_cookie_path,
        httponly=True,
        secure=s.cookie_secure,
        samesite="strict",
    )


def _token_response(request: Request, response: Response, access: str, refresh: str) -> TokenResponse:
    """Browsers (X-Refresh-Cookie: 1) get the refresh token as an httpOnly
    cookie and never see it in the body; API clients get it in the body."""
    if _wants_cookie(request):
        _set_refresh_cookie(response, refresh)
        return TokenResponse(access_token=access)
    return TokenResponse(access_token=access, refresh_token=refresh)


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> TokenResponse:
    ip = _client_ip(request)
    # Normalised so case/spacing variants share one rate-limit counter.
    identifier = (
        payload.email.lower()
        if payload.email
        else f"{(payload.institution_code or '').strip().upper()}:{(payload.register_number or '').strip().upper()}"
    )
    rl_key = f"{identifier}|{ip}"

    # Reserve this attempt before checking the password (atomic across
    # instances), so a burst of parallel guesses cannot all slip past the
    # limit. A successful sign-in clears the counter.
    await rate_limit.enforce(
        f"login-ip|{ip}", get_settings().login_ip_max_per_minute, 60,
        "Too many login attempts; try again later.",
    )
    if await rate_limit.reserve_login_attempt(rl_key):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts; try again later.",
        )

    try:
        user = await auth_service.authenticate(
            session,
            email=payload.email,
            institution_code=payload.institution_code,
            register_number=payload.register_number,
            password=payload.password,
            totp_code=payload.totp_code,
            recovery_code=payload.recovery_code,
        )
    except AuthError as exc:
        await auth_service.record_audit(
            session, "auth.login_failed", target=identifier, ip=ip
        )
        await session.commit()
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    await rate_limit.reset(rl_key)
    access, refresh = await auth_service.issue_tokens(session, user)
    await auth_service.record_audit(
        session, "auth.login_success", actor_user_id=user.id, ip=ip
    )
    await session.commit()
    return _token_response(request, response, access, refresh)


def _presented_refresh(request: Request, body_token: str | None) -> str | None:
    return body_token or request.cookies.get(auth_service._settings.refresh_cookie_name)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    request: Request,
    response: Response,
    payload: RefreshRequest | None = None,
    session: AsyncSession = Depends(get_session),
) -> TokenResponse:
    token = _presented_refresh(request, payload.refresh_token if payload else None)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not signed in")
    try:
        access, new_refresh = await auth_service.rotate_refresh(session, token)
    except AuthError as exc:
        await session.commit()  # persist replay-revocation / audit
        headers = None
        if _wants_cookie(request):
            # Drop the dead cookie so the browser stops presenting it.
            cleared = Response()
            _clear_refresh_cookie(cleared)
            headers = {"set-cookie": cleared.headers["set-cookie"]}
        raise HTTPException(status_code=exc.status_code, detail=exc.message, headers=headers)
    await session.commit()
    return _token_response(request, response, access, new_refresh)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def logout(
    request: Request,
    payload: LogoutRequest | None = None,
    session: AsyncSession = Depends(get_session),
) -> Response:
    token = _presented_refresh(request, payload.refresh_token if payload else None)
    if token:
        await auth_service.revoke_refresh(
            session, token, all_sessions=bool(payload and payload.all_sessions),
            push_device=payload.push_device if payload else None,
        )
        await session.commit()
    out = Response(status_code=status.HTTP_204_NO_CONTENT)
    _clear_refresh_cookie(out)
    return out


async def _colleges(session: AsyncSession, ids: list[int]) -> list[CollegeRef]:
    if not ids:
        return []
    rows = await session.execute(
        select(Institution.id, Institution.code, Institution.name, Institution.chat_allowed,
               Institution.internal_marks_to_students)
        .where(Institution.id.in_(ids))
        .order_by(Institution.name, Institution.id)
    )
    server_on = get_settings().chat_enabled
    return [
        CollegeRef(id=i, code=c, name=n, chat_available=server_on and chat, internal_marks=marks)
        for i, c, n, chat, marks in rows.all()
    ]


@router.get("/me", response_model=MeOut)
async def me(
    current: CurrentUser = Depends(get_current_user_allow_mfa_setup),
    session: AsyncSession = Depends(get_session),
) -> MeOut:
    return MeOut(**current.model_dump(), colleges=await _colleges(session, current.institution_ids))


@router.put("/me/college", response_model=MeOut)
async def set_active_college(
    payload: ActiveCollegeIn,
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> MeOut:
    """US-49: remember the college the user is working in. Only one of the
    user's own active colleges; the server still checks roles per request."""
    if payload.institution_id not in current.institution_ids:
        raise HTTPException(status_code=403, detail="You are not a member of this college")
    user = await session.get(User, current.id)
    if user.last_institution_id != payload.institution_id:
        user.last_institution_id = payload.institution_id
        await session.commit()
    out = current.model_copy(update={"last_institution_id": payload.institution_id})
    return MeOut(**out.model_dump(), colleges=await _colleges(session, current.institution_ids))


@router.put("/me/push-device", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def set_push_device(
    payload: PushDeviceIn,
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """The phone this person is signed in on, and what it shows (US-104)."""
    await push_service.save_device(session, current.id, payload.device_id, payload.kinds, payload.language)
    try:
        await session.commit()
    except IntegrityError:  # the same phone, sent twice at once
        await session.rollback()
        raise HTTPException(status_code=409, detail="Please try again")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/me/language", response_model=MeOut)
async def set_language(
    payload: LanguageIn,
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> MeOut:
    """The user's screen language. Any supported language may be saved; the
    screens use it only where the college has it turned on."""
    from app.languages import SUPPORTED

    lang = (payload.language or "").strip().lower() or None
    if lang is not None and lang not in SUPPORTED:
        raise HTTPException(status_code=422, detail="Choose a supported language")
    user = await session.get(User, current.id)
    if user.language != lang:
        user.language = lang
        await session.commit()
    out = current.model_copy(update={"language": lang})
    return MeOut(**out.model_dump(), colleges=await _colleges(session, current.institution_ids))


@router.post("/password/reset-request", status_code=status.HTTP_202_ACCEPTED)
async def reset_request(
    payload: PasswordResetRequest,
    background: BackgroundTasks,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict:
    busy = "Too many reset requests; try again later."
    await rate_limit.enforce(
        f"reset-ip|{_client_ip(request)}", get_settings().public_write_max_per_hour, 3600, busy
    )
    await rate_limit.enforce(
        f"reset-email|{payload.email.lower()}", get_settings().reset_email_max_per_hour, 3600, busy
    )
    raw = await auth_service.create_password_reset(session, payload.email)
    await auth_service.record_audit(
        session, "auth.password_reset_requested", target=payload.email
    )
    await session.commit()
    settings = auth_service._settings
    if raw is not None:
        # Sent after the response so the reply looks (and takes) the same
        # whether or not the address belongs to an account.
        background.add_task(
            college_email.send_to_account, maker_of(session), payload.email.lower(),
            email_templates.password_reset(
                payload.email.lower(), raw, settings.password_reset_ttl_minutes
            ),
            kind="password_reset",
        )
    # Only a local development server returns the token (so the flow is
    # testable without email); any deployed environment, staging included,
    # must not — otherwise anyone could reset any account by email.
    response: dict = {"status": "accepted"}
    if settings.is_development and raw is not None:
        response["debug_reset_token"] = raw
    return response


@router.post(
    "/password/reset-confirm",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def reset_confirm(
    payload: PasswordResetConfirm, session: AsyncSession = Depends(get_session)
) -> Response:
    try:
        await auth_service.confirm_password_reset(
            session, payload.token, payload.new_password
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/password/change",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def change_password(
    payload: PasswordChangeRequest,
    request: Request,
    current: CurrentUser = Depends(get_current_user_allow_mfa_setup),
    session: AsyncSession = Depends(get_session),
) -> Response:
    user = await session.get(User, current.id)
    try:
        await auth_service.change_password(
            session, user, payload.current_password, payload.new_password,
            keep_refresh=_presented_refresh(request, None),
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    await auth_service.record_audit(
        session, "auth.password_changed", actor_user_id=current.id
    )
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- MFA (TOTP) for Super Admin: required, with recovery codes (US-05) ---
@router.post("/mfa/setup", response_model=MFASetupResponse)
async def mfa_setup(
    current: CurrentUser = Depends(require_super_admin_allow_mfa_setup()),
    session: AsyncSession = Depends(get_session),
) -> MFASetupResponse:
    user = await session.get(User, current.id)
    if user.mfa_enabled:
        # Re-staging a secret here would silently break the working authenticator.
        raise HTTPException(status_code=409, detail="MFA is already enabled")
    secret = generate_totp_secret()
    user.totp_secret = secret  # staged; not active until enable confirms a code
    await session.commit()
    account = user.email or f"user:{user.id}"
    return MFASetupResponse(
        secret=secret, otpauth_uri=totp_provisioning_uri(secret, account)
    )


@router.post("/mfa/enable", response_model=MFAEnableResponse)
async def mfa_enable(
    payload: MFAEnableRequest,
    current: CurrentUser = Depends(require_super_admin_allow_mfa_setup()),
    session: AsyncSession = Depends(get_session),
) -> MFAEnableResponse:
    user = await session.get(User, current.id)
    if user.mfa_enabled:
        raise HTTPException(status_code=409, detail="MFA is already enabled")
    if not user.totp_secret:
        raise HTTPException(status_code=400, detail="Run /auth/mfa/setup first")
    if not verify_totp(user.totp_secret, payload.totp_code):
        raise HTTPException(status_code=400, detail="Invalid TOTP code")
    user.mfa_enabled = True
    codes = await auth_service.issue_recovery_codes(session, user)
    await auth_service.record_audit(
        session, "auth.mfa_enabled", actor_user_id=current.id
    )
    await session.commit()
    return MFAEnableResponse(recovery_codes=codes)


@router.post("/mfa/recovery-codes", response_model=MFAEnableResponse)
async def regenerate_recovery_codes(
    payload: RecoveryCodesRegenerateRequest,
    current: CurrentUser = Depends(require_super_admin()),
    session: AsyncSession = Depends(get_session),
) -> MFAEnableResponse:
    """Replace all recovery codes; needs a current authenticator code."""
    user = await session.get(User, current.id)
    try:
        await auth_service.reserve_mfa_attempt(user.id)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    if not verify_totp(user.totp_secret or "", payload.totp_code):
        raise HTTPException(status_code=400, detail="Invalid TOTP code")
    await auth_service.clear_mfa_attempts(user.id)
    codes = await auth_service.issue_recovery_codes(session, user)
    await auth_service.record_audit(
        session, "auth.mfa_recovery_codes_regenerated", actor_user_id=current.id
    )
    await session.commit()
    return MFAEnableResponse(recovery_codes=codes)


@router.get("/super-admins", response_model=list[SuperAdminOut])
async def list_super_admins(
    _: CurrentUser = Depends(require_super_admin()),
    session: AsyncSession = Depends(get_session),
) -> list[SuperAdminOut]:
    users = (await session.execute(
        select(User).where(User.is_super_admin.is_(True)).order_by(User.full_name)
    )).scalars().all()
    return [
        SuperAdminOut(
            id=u.id, full_name=u.full_name, email=u.email, mfa_enabled=u.mfa_enabled,
            recovery_codes_left=await auth_service.recovery_codes_left(session, u.id),
        )
        for u in users
    ]


@router.post(
    "/super-admins/{user_id}/mfa-reset",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def reset_super_admin_mfa(
    user_id: int,
    payload: MfaResetRequest,
    current: CurrentUser = Depends(require_super_admin()),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """A second Super Admin unlocks one who lost their authenticator and codes."""
    actor = await session.get(User, current.id)
    try:
        await auth_service.reset_mfa(
            session, actor=actor, target_user_id=user_id, reason=payload.reason
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Tenant-scope demonstration (proves server-side isolation) ---
@router.get("/tenant/{institution_id}/context")
async def tenant_context(
    institution_id: int,
    request: Request,
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Return tenant-scoped context. Access is enforced server-side; a
    manipulated institution_id cannot reach another tenant's data."""
    enforce_tenant_scope(current, institution_id)
    if current.is_super_admin and institution_id not in current.institution_ids:
        # Explicit privileged cross-tenant access -> audit event.
        await auth_service.record_audit(
            session,
            "tenant.cross_tenant_access",
            actor_user_id=current.id,
            institution_id=institution_id,
            ip=_client_ip(request),
        )
        await session.commit()
    return {"institution_id": institution_id, "actor": current.id}

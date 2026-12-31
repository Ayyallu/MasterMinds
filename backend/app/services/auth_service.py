"""Authentication, session rotation, tenant-aware identity services."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app import rate_limit
from app.config import get_settings
from app.models import (
    AuditEvent,
    Department,
    Institution,
    InstitutionMembership,
    InstitutionStatus,
    MfaRecoveryCode,
    PasswordResetToken,
    RefreshToken,
    Role,
    RoleName,
    User,
    UserRole,
    UserStatus,
)
from app.security import (
    create_access_token,
    generate_opaque_token,
    generate_recovery_codes,
    hash_recovery_code,
    hash_password_async,
    hash_token,
    next_refresh_token,
    verify_password_async,
    verify_password_dummy,
    totp_timestep,
)
from app.services import push_service

_settings = get_settings()


# Wrong second-factor codes / current passwords allowed per account.
MFA_MAX_ATTEMPTS = 10
PASSWORD_CHANGE_MAX_ATTEMPTS = 10
CODE_WINDOW_SECONDS = 900


class AuthError(Exception):
    """Raised for authentication/authorization failures (maps to 401/403)."""

    def __init__(self, message: str, status_code: int = 401):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime) -> datetime:
    """Treat naive timestamps (e.g. from SQLite) as UTC."""
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


async def record_audit(
    session: AsyncSession,
    event_type: str,
    *,
    actor_user_id: int | None = None,
    institution_id: int | None = None,
    target: str | None = None,
    detail: dict | None = None,
    ip: str | None = None,
) -> None:
    session.add(
        AuditEvent(
            event_type=event_type,
            actor_user_id=actor_user_id,
            institution_id=institution_id,
            target=target,
            detail=detail,
            ip=ip,
        )
    )


async def get_user_roles(session: AsyncSession, user_id: int) -> list[str]:
    rows = await session.execute(
        select(Role.name)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(UserRole.user_id == user_id)
    )
    return sorted({r for (r,) in rows.all()})


PLATFORM_ROLE_NAMES = {RoleName.super_admin.value, RoleName.central_academic_reviewer.value}


async def get_roles_by_scope(
    session: AsyncSession, user_id: int, institution_ids: list[int]
) -> tuple[list[str], dict[int, list[str]]]:
    """US-49: (platform roles, {institution_id: roles}) for the given active
    colleges. A college role only counts in the college it was granted in; an
    old grant with no college applies in each of the user's colleges."""
    rows = await session.execute(
        select(UserRole.institution_id, Role.name)
        .join(Role, Role.id == UserRole.role_id)
        .where(UserRole.user_id == user_id)
    )
    platform: set[str] = set()
    unscoped: set[str] = set()
    by_inst: dict[int, set[str]] = {i: set() for i in institution_ids}
    for iid, name in rows.all():
        if name in PLATFORM_ROLE_NAMES:
            platform.add(name)
        elif iid is None:
            unscoped.add(name)
        elif iid in by_inst:
            by_inst[iid].add(name)
    return sorted(platform), {k: sorted(v | unscoped) for k, v in by_inst.items()}


async def departments_by_institution(
    session: AsyncSession, department_ids: list[int]
) -> dict[int, list[int]]:
    if not department_ids:
        return {}
    rows = await session.execute(
        select(Department.institution_id, Department.id).where(Department.id.in_(department_ids))
    )
    out: dict[int, list[int]] = {}
    for iid, did in rows.all():
        out.setdefault(iid, []).append(did)
    return {k: sorted(v) for k, v in out.items()}


async def get_hod_department_ids(
    session: AsyncSession, user_id: int, institution_ids: list[int]
) -> list[int]:
    """Departments the user heads, only in colleges where they are an active
    teacher (US-33). Losing the faculty role or membership drops the HoD rights."""
    if not institution_ids:
        return []
    teacher = select(UserRole.institution_id).join(Role, Role.id == UserRole.role_id).where(
        UserRole.user_id == user_id, Role.name == RoleName.teacher.value
    )
    rows = await session.scalars(
        select(Department.id).where(
            Department.hod_user_id == user_id,
            Department.institution_id.in_(institution_ids),
            Department.institution_id.in_(teacher),
        ).order_by(Department.id)
    )
    return list(rows.all())


async def get_user_institution_ids(session: AsyncSession, user_id: int) -> list[int]:
    """Institutions the user may act in: active membership AND active institution.
    A disabled institution drops out here, so tenant-scope checks deny it."""
    rows = await session.execute(
        select(InstitutionMembership.institution_id)
        .join(Institution, Institution.id == InstitutionMembership.institution_id)
        .where(
            InstitutionMembership.user_id == user_id,
            InstitutionMembership.status == UserStatus.active.value,
            Institution.status == InstitutionStatus.active.value,
        )
    )
    return sorted({i for (i,) in rows.all()})


async def institution_access_blocked(session: AsyncSession, user: User) -> bool:
    """True when a (non-platform) user's only institutions are disabled."""
    if user.is_super_admin:
        return False
    has_membership = await session.scalar(
        select(InstitutionMembership.id).where(
            InstitutionMembership.user_id == user.id,
            InstitutionMembership.status == UserStatus.active.value,
        ).limit(1)
    )
    if has_membership is None:
        return False  # platform-only users (e.g. central reviewer)
    return not await get_user_institution_ids(session, user.id)


async def find_institution_by_code(session: AsyncSession, code: str | None) -> Institution | None:
    """Ignores case and outer spaces; an exact match wins, an ambiguous code finds nothing."""
    code = (code or "").strip()
    if not code:
        return None
    exact = await session.scalar(select(Institution).where(Institution.code == code))
    if exact is not None:
        return exact
    found = (await session.scalars(
        select(Institution).where(func.upper(Institution.code) == code.upper()).limit(2)
    )).all()
    return found[0] if len(found) == 1 else None


async def _find_user_for_login(
    session: AsyncSession,
    *,
    email: str | None,
    institution_code: str | None,
    register_number: str | None,
) -> User | None:
    if email is not None:
        res = await session.execute(select(User).where(User.email == email.lower()))
        return res.scalar_one_or_none()

    # Register-number login is scoped to a single institution. Roll numbers
    # follow the same rule as codes: any case, an exact match wins.
    institution = await find_institution_by_code(session, institution_code)
    number = (register_number or "").strip()
    if institution is None or not number:
        return None
    here = select(InstitutionMembership).where(InstitutionMembership.institution_id == institution.id)
    membership = await session.scalar(here.where(InstitutionMembership.register_number == number))
    if membership is None:
        found = (await session.scalars(
            here.where(func.upper(InstitutionMembership.register_number) == number.upper()).limit(2)
        )).all()
        if len(found) != 1:
            return None
        membership = found[0]
    user_res = await session.execute(select(User).where(User.id == membership.user_id))
    return user_res.scalar_one_or_none()


# One message for an unknown user and a wrong password, so sign-in never
# reveals whether an account exists (US-47).
LOGIN_FAILED = "Email/roll number or password is incorrect"


async def authenticate(
    session: AsyncSession,
    *,
    email: str | None,
    institution_code: str | None,
    register_number: str | None,
    password: str,
    totp_code: str | None,
    recovery_code: str | None = None,
) -> User:
    user = await _find_user_for_login(
        session,
        email=email,
        institution_code=institution_code,
        register_number=register_number,
    )
    # Always verify against something to reduce user-enumeration timing signals.
    if user is None:
        await verify_password_dummy(password)
        raise AuthError(LOGIN_FAILED)

    if not await verify_password_async(password, user.hashed_password):
        raise AuthError(LOGIN_FAILED)

    check_active(user)
    if await institution_access_blocked(session, user):
        raise AuthError(COLLEGE_DISABLED, status_code=403)
    await check_second_factor(session, user, totp_code=totp_code, recovery_code=recovery_code)
    return user


COLLEGE_DISABLED = "Your institution's access has been disabled"


def check_active(user: User) -> None:
    if user.status == UserStatus.disabled.value:
        raise AuthError("Account is disabled", status_code=403)
    if user.status != UserStatus.active.value:
        raise AuthError("Account is not active", status_code=403)


async def check_second_factor(
    session: AsyncSession, user: User, *, totp_code: str | None, recovery_code: str | None
) -> None:
    """After the password, or after Google or Microsoft (US-53)."""
    if user.mfa_enabled:
        if recovery_code or totp_code:
            await reserve_mfa_attempt(user.id)
        if recovery_code:
            if not await _use_recovery_code(session, user, recovery_code):
                raise AuthError("Invalid or already used recovery code", status_code=401)
        elif not totp_code:
            raise AuthError("MFA code required", status_code=401)
        else:
            step = totp_timestep(user.totp_secret or "", totp_code)
            if step is None:
                raise AuthError("Invalid MFA code", status_code=401)
            # One sign-in per code: a code seen by someone else is useless.
            if await rate_limit.is_limited(f"totp-used|{user.id}|{step}", 1, 300):
                raise AuthError(
                    "This code has already been used. Wait for the next one.", status_code=401
                )
        await clear_mfa_attempts(user.id)


def _mfa_key(user_id: int) -> str:
    return f"mfa|{user_id}"


async def reserve_mfa_attempt(user_id: int) -> None:
    """Limit wrong second-factor codes per account, from any address. Only
    someone who already has the password (or a session) can use these up."""
    if await rate_limit.is_limited(_mfa_key(user_id), MFA_MAX_ATTEMPTS, CODE_WINDOW_SECONDS):
        raise AuthError("Too many incorrect codes; try again later.", status_code=429)


async def clear_mfa_attempts(user_id: int) -> None:
    await rate_limit.reset(_mfa_key(user_id))


async def confirm_authenticator(user: User, code: str) -> None:
    """A second check of someone signed in, before a step with wide effect."""
    if not user.mfa_enabled or not user.totp_secret:
        raise AuthError("Set up two-factor sign-in first", status_code=403)
    await reserve_mfa_attempt(user.id)
    step = totp_timestep(user.totp_secret, code)
    if step is None:
        raise AuthError("The authenticator code is not correct. Nothing was changed.", status_code=400)
    if await rate_limit.is_limited(f"totp-used|{user.id}|{step}", 1, 300):
        raise AuthError("This code has already been used. Wait for the next one.", status_code=400)
    await clear_mfa_attempts(user.id)


async def _use_recovery_code(session: AsyncSession, user: User, code: str) -> bool:
    """Consume one unused recovery code; audited with how many remain."""
    digest = hash_recovery_code(code)
    row = (await session.execute(
        select(MfaRecoveryCode).where(
            MfaRecoveryCode.user_id == user.id,
            MfaRecoveryCode.code_hash == digest,
            MfaRecoveryCode.used_at.is_(None),
        ).with_for_update()
    )).scalar_one_or_none()
    if row is None:
        return False
    row.used_at = _utcnow()
    await session.flush()
    remaining = await recovery_codes_left(session, user.id)
    await record_audit(
        session, "auth.mfa_recovery_code_used", actor_user_id=user.id,
        detail={"remaining": remaining},
    )
    return True


async def recovery_codes_left(session: AsyncSession, user_id: int) -> int:
    return (await session.execute(
        select(func.count()).select_from(MfaRecoveryCode).where(
            MfaRecoveryCode.user_id == user_id, MfaRecoveryCode.used_at.is_(None)
        )
    )).scalar_one()


async def issue_recovery_codes(session: AsyncSession, user: User) -> list[str]:
    """Replace any existing codes with 10 new ones; returns the plain codes once."""
    await session.execute(delete(MfaRecoveryCode).where(MfaRecoveryCode.user_id == user.id))
    codes = generate_recovery_codes(10)
    session.add_all(
        MfaRecoveryCode(user_id=user.id, code_hash=hash_recovery_code(c)) for c in codes
    )
    await session.flush()
    return codes


async def reset_mfa(
    session: AsyncSession, *, actor: User, target_user_id: int, reason: str
) -> User:
    """Another Super Admin clears a locked-out Super Admin's MFA.

    The target must enrol again at their next sign-in, and every session they
    had is signed out.
    """
    if target_user_id == actor.id:
        raise AuthError("You can't reset your own MFA. Ask another Super Admin.", 403)
    target = await session.get(User, target_user_id)
    if target is None or not target.is_super_admin:
        raise AuthError("Super Admin not found", 404)
    target.mfa_enabled = False
    target.totp_secret = None
    await session.execute(delete(MfaRecoveryCode).where(MfaRecoveryCode.user_id == target.id))
    await _revoke_all_user_tokens(session, target.id)
    await record_audit(
        session, "auth.mfa_reset", actor_user_id=actor.id,
        target=str(target.id), detail={"reason": reason.strip()},
    )
    return target


async def issue_tokens(
    session: AsyncSession, user: User, *, family_id: str | None = None,
    raw_refresh: str | None = None, store: bool = True,
) -> tuple[str, str]:
    roles = await get_user_roles(session, user.id)
    institution_ids = await get_user_institution_ids(session, user.id)
    access = create_access_token(
        user.id,
        claims={
            "roles": roles,
            "institution_ids": institution_ids,
            "is_super_admin": user.is_super_admin,
        },
    )

    raw_refresh = raw_refresh or generate_opaque_token()
    if store:
        session.add(
            RefreshToken(
                user_id=user.id,
                token_hash=hash_token(raw_refresh),
                family_id=family_id or uuid.uuid4().hex,
                expires_at=_utcnow() + timedelta(days=_settings.refresh_token_ttl_days),
            )
        )
    return access, raw_refresh


async def _revoke_family(session: AsyncSession, family_id: str) -> None:
    rows = await session.execute(
        select(RefreshToken).where(
            RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None)
        )
    )
    for token in rows.scalars().all():
        token.revoked_at = _utcnow()


async def _reply_was_lost(session: AsyncSession, token: RefreshToken, successor: str) -> bool:
    """A used token shown again at once, while the token that replaced it has
    not been used: the client did not get our reply (B5). Repeating the reply
    creates no second session, so a thief and the owner still share one token
    and the later of the two to use it trips the replay detection."""
    grace = timedelta(seconds=_settings.refresh_grace_seconds)
    if token.revoked_at is not None or not grace or _utcnow() - _aware(token.used_at) > grace:
        return False
    res = await session.execute(
        select(RefreshToken).where(
            RefreshToken.token_hash == hash_token(successor),
            RefreshToken.family_id == token.family_id,
            RefreshToken.used_at.is_(None),
            RefreshToken.revoked_at.is_(None),
        )
    )
    return res.scalar_one_or_none() is not None


async def rotate_refresh(
    session: AsyncSession, raw_refresh: str
) -> tuple[str, str]:
    # Lock the row: two concurrent refreshes with the same token must not both
    # see used_at as NULL. The second waits, then gets the same new token
    # (within the grace time) or trips replay detection.
    res = await session.execute(
        select(RefreshToken)
        .where(RefreshToken.token_hash == hash_token(raw_refresh))
        .with_for_update()
    )
    token = res.scalar_one_or_none()
    if token is None:
        raise AuthError("Invalid refresh token")

    successor = next_refresh_token(raw_refresh)
    repeat = token.used_at is not None and await _reply_was_lost(session, token, successor)

    # Replay detection: a token presented after it was already rotated or
    # revoked means the whole family is compromised.
    if token.revoked_at is not None or (token.used_at is not None and not repeat):
        await _revoke_family(session, token.family_id)
        await record_audit(
            session,
            "refresh_token.replay_detected",
            actor_user_id=token.user_id,
            detail={"family_id": token.family_id},
        )
        raise AuthError("Refresh token reuse detected; session revoked")

    if _aware(token.expires_at) < _utcnow():
        raise AuthError("Refresh token expired")

    user_res = await session.execute(select(User).where(User.id == token.user_id))
    user = user_res.scalar_one_or_none()
    if user is None or user.status != UserStatus.active.value:
        raise AuthError("Account is not active", status_code=403)
    if await institution_access_blocked(session, user):
        raise AuthError("Your institution's access has been disabled", status_code=403)

    if repeat:
        await record_audit(
            session,
            "refresh_token.reissued",
            actor_user_id=token.user_id,
            detail={"family_id": token.family_id},
        )
    else:
        token.used_at = _utcnow()
    return await issue_tokens(
        session, user, family_id=token.family_id, raw_refresh=successor, store=not repeat
    )


async def revoke_refresh(
    session: AsyncSession, raw_refresh: str, *, all_sessions: bool, push_device: str | None = None
) -> None:
    res = await session.execute(
        select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw_refresh))
    )
    token = res.scalar_one_or_none()
    if token is None:
        return
    if push_device or all_sessions:
        await push_service.forget_devices(session, token.user_id, None if all_sessions else push_device)
    if all_sessions:
        rows = await session.execute(
            select(RefreshToken).where(
                RefreshToken.user_id == token.user_id,
                RefreshToken.revoked_at.is_(None),
            )
        )
        for t in rows.scalars().all():
            t.revoked_at = _utcnow()
    else:
        token.revoked_at = _utcnow()


# --- Password management ---
async def create_password_reset(session: AsyncSession, email: str) -> str | None:
    res = await session.execute(select(User).where(User.email == email.lower()))
    user = res.scalar_one_or_none()
    if user is None:
        return None  # Do not reveal whether the email exists.
    raw = generate_opaque_token()
    session.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=hash_token(raw),
            expires_at=_utcnow()
            + timedelta(minutes=_settings.password_reset_ttl_minutes),
        )
    )
    return raw


async def confirm_password_reset(
    session: AsyncSession, raw_token: str, new_password: str
) -> None:
    res = await session.execute(
        select(PasswordResetToken)
        .where(PasswordResetToken.token_hash == hash_token(raw_token))
        .with_for_update()  # single use, even for two requests at once
    )
    token = res.scalar_one_or_none()
    if token is None or token.used_at is not None:
        raise AuthError("This link has already been used or is not valid. Ask for a new one.")
    if _aware(token.expires_at) < _utcnow():
        raise AuthError("This link has expired. Ask for a new one.")

    user_res = await session.execute(select(User).where(User.id == token.user_id))
    user = user_res.scalar_one()
    user.hashed_password = await hash_password_async(new_password)
    user.must_change_password = False
    token.used_at = _utcnow()
    await _revoke_all_user_tokens(session, user.id)


async def _check_own_password(user: User, password: str) -> str:
    # A stolen access token must not allow unlimited guesses at the password.
    key = f"password-change|{user.id}"
    if await rate_limit.is_limited(key, PASSWORD_CHANGE_MAX_ATTEMPTS, CODE_WINDOW_SECONDS):
        raise AuthError("Too many attempts; try again later.", status_code=429)
    if not await verify_password_async(password, user.hashed_password):
        raise AuthError("Current password is incorrect", status_code=400)
    return key


async def confirm_own_password(user: User, password: str) -> None:
    await rate_limit.reset(await _check_own_password(user, password))


async def change_password(
    session: AsyncSession, user: User, current: str, new_password: str,
    keep_refresh: str | None = None,
) -> None:
    """Change your own password. Every other session is signed out; the one
    holding `keep_refresh` (the browser making the change) stays signed in."""
    key = await _check_own_password(user, current)
    if user.must_change_password and new_password == current:
        raise AuthError("Choose a password different from the one you were given", status_code=400)
    await rate_limit.reset(key)
    user.hashed_password = await hash_password_async(new_password)
    user.must_change_password = False
    await _revoke_all_user_tokens(
        session, user.id, keep_hash=hash_token(keep_refresh) if keep_refresh else None
    )


async def _revoke_all_user_tokens(
    session: AsyncSession, user_id: int, *, keep_hash: str | None = None
) -> None:
    """Sign the user out everywhere and end their open set-password links. Their
    phones get no messages until the app registers again."""
    await push_service.forget_devices(session, user_id)
    await session.execute(
        update(PasswordResetToken)
        .where(PasswordResetToken.user_id == user_id, PasswordResetToken.used_at.is_(None))
        .values(used_at=_utcnow())
    )
    rows = await session.execute(
        select(RefreshToken).where(
            RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None)
        )
    )
    for t in rows.scalars().all():
        if t.token_hash == keep_hash:
            continue
        t.revoked_at = _utcnow()

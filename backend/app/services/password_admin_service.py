"""US-57: administrators reset passwords.

The Super Admin may reset any user except another Super Admin; a College Admin
only students who belong solely to their college. Either way the old password
and every session end at once. The user then gets a one-time link, or a
password chosen by the administrator that must be replaced at the next sign-in.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.email import send_email, templates as email_templates
from app.models import (
    AttemptStatus,
    ExamAttempt,
    Institution,
    InstitutionMembership,
    PasswordResetToken,
    Role,
    RoleName,
    User,
    UserRole,
    UserStatus,
)
from app.security import generate_opaque_token, hash_password_async, hash_token
from app.services import college_email_service as college_email
from app.services.auth_service import AuthError, _revoke_all_user_tokens, record_audit

LINK_TTL = timedelta(days=7)
NOT_FOUND_MSG = "User not found"
STUDENT_NOT_FOUND_MSG = "Student not found in this college"
SELF_MSG = "Use Change password for your own account"
SUPER_MSG = "A Super Admin's password can't be reset here. They can use Forgot password."
DISABLED_MSG = "This account is disabled. Enable it first."
PENDING_MSG = "This account is waiting for approval"
WRITING_MSG = "This student is writing an exam. Try again after it ends."
SHARED_MSG = "This account is also used outside your college. Ask the Super Admin to reset it."


@dataclass
class Reset:
    user: User
    college: str | None
    raw: str | None = None  # the one-time link's token; None when a password was set
    expires_at: datetime | None = None


async def _reset(
    session: AsyncSession, actor_id: int, user: User, reason: str, new_password: str | None,
    *, college: str | None, by_platform: bool,
) -> Reset:
    """Shared rules and effects; the caller has already checked its scope."""
    if user.status == UserStatus.disabled.value:
        raise AuthError(DISABLED_MSG, 409)
    if user.status != UserStatus.active.value:
        raise AuthError(PENDING_MSG, 409)
    now = datetime.now(timezone.utc)
    # Signing a student out mid-exam would lock them out of it.
    writing = await session.scalar(
        select(ExamAttempt.id).where(
            ExamAttempt.student_user_id == user.id,
            ExamAttempt.status == AttemptStatus.in_progress.value,
            ExamAttempt.deadline_at > now,
        ).limit(1)
    )
    if writing is not None:
        raise AuthError(WRITING_MSG, 409)

    result = Reset(user=user, college=college)
    # Without a chosen password the old one is replaced by a discarded secret.
    user.hashed_password = await hash_password_async(new_password or generate_opaque_token())
    # Also stops access tokens issued before the reset from working.
    user.must_change_password = True
    await _revoke_all_user_tokens(session, user.id)
    if new_password is None:
        result.raw = generate_opaque_token()
        result.expires_at = now + LINK_TTL
        session.add(PasswordResetToken(
            user_id=user.id, token_hash=hash_token(result.raw), expires_at=result.expires_at
        ))
    # One event per college the account belongs to, so each sees it.
    colleges = list((await session.scalars(
        select(InstitutionMembership.institution_id).where(InstitutionMembership.user_id == user.id)
    )).all())
    for iid in colleges or [None]:
        await record_audit(
            session, "user.password_reset", actor_user_id=actor_id, institution_id=iid,
            target=str(user.id),
            detail={"reason": reason, "method": "link" if new_password is None else "set_by_admin",
                    "by_platform": by_platform},
        )
    return result


async def reset_any_user(
    session: AsyncSession, actor_id: int, user_id: int, reason: str, new_password: str | None
) -> Reset:
    if user_id == actor_id:
        raise AuthError(SELF_MSG, 400)
    user = await session.get(User, user_id, with_for_update=True)
    if user is None:
        raise AuthError(NOT_FOUND_MSG, 404)
    if user.is_super_admin:
        raise AuthError(SUPER_MSG, 403)
    college = await session.scalar(
        select(Institution.name)
        .join(InstitutionMembership, InstitutionMembership.institution_id == Institution.id)
        .where(InstitutionMembership.user_id == user.id)
        .order_by(Institution.name).limit(1)
    )
    return await _reset(session, actor_id, user, reason, new_password, college=college, by_platform=True)


async def reset_student(
    session: AsyncSession, institution_id: int, actor_id: int, user_id: int, reason: str,
    new_password: str | None,
) -> Reset:
    membership = await session.scalar(select(InstitutionMembership).where(
        InstitutionMembership.institution_id == institution_id,
        InstitutionMembership.user_id == user_id,
    ))
    roles = (await session.execute(
        select(Role.name, UserRole.institution_id)
        .join(UserRole, UserRole.role_id == Role.id).where(UserRole.user_id == user_id)
    )).all()
    here = {name for name, iid in roles if iid in (institution_id, None)}
    user = await session.get(User, user_id, with_for_update=True)
    if (
        user is None or user.is_super_admin or membership is None
        or here != {RoleName.student.value}
    ):
        raise AuthError(STUDENT_NOT_FOUND_MSG, 404)
    if membership.status == UserStatus.pending.value:
        raise AuthError(PENDING_MSG, 409)
    if membership.status != UserStatus.active.value:
        raise AuthError(DISABLED_MSG, 409)
    # One password opens every college of the account, so an admin of one
    # college must not be able to take it over in another.
    elsewhere = await session.scalar(select(InstitutionMembership.id).where(
        InstitutionMembership.user_id == user_id,
        InstitutionMembership.institution_id != institution_id,
    ).limit(1))
    if elsewhere is not None or any(iid not in (institution_id, None) for _, iid in roles):
        raise AuthError(SHARED_MSG, 403)
    inst = await session.get(Institution, institution_id)
    return await _reset(session, actor_id, user, reason, new_password, college=inst.name, by_platform=False)


async def deliver(session: AsyncSession, reset: Reset) -> dict:
    """After the commit: email the link (or a notice that a password was set).
    The link is returned, once, only when it could not be emailed."""
    user = reset.user
    out: dict = {"user_id": user.id, "method": "link" if reset.raw else "set_by_admin", "email_sent": False}
    if user.email:
        message = (
            email_templates.platform_access_link(user.email, reset.raw, reset.college)
            if reset.raw else email_templates.password_reset_by_admin(user.email, reset.college)
        )
        out["email_sent"] = await send_email(
            message, kind="password_reset_by_admin", provider=await college_email.for_account(session, user.id))
    if out["email_sent"]:
        out["sent_to"] = user.email
    if reset.raw:
        out["expires_at"] = reset.expires_at.isoformat()
        if not out["email_sent"]:
            out["token"] = reset.raw
    return out

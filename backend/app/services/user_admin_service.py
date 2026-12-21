"""US-46: the Super Admin finds, disables, re-enables and recovers accounts
across colleges. College Admins keep their own People screen."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Institution,
    InstitutionMembership,
    PasswordResetToken,
    Role,
    RoleName,
    User,
    UserRole,
    UserStatus,
)
from app.security import generate_opaque_token, hash_token
from app.services.auth_service import AuthError, _revoke_all_user_tokens, record_audit

PAGE_SIZE = 50
ACCESS_LINK_TTL = timedelta(days=7)
STAFF_ROLES = (RoleName.institution_admin.value, RoleName.teacher.value)
PLATFORM_ROLES = (RoleName.super_admin.value, RoleName.central_academic_reviewer.value)

QUERY_MSG = "Enter at least 2 characters to search"
NOT_FOUND_MSG = "User not found"
SELF_MSG = "You cannot change your own account here"
LAST_SUPER_MSG = "At least one other active Super Admin must remain"
ALREADY_DISABLED_MSG = "This account is already disabled"
NOT_DISABLED_MSG = "This account is not disabled"
DISABLED_MSG = "This account is disabled; enable it first"
PENDING_MSG = "This account is waiting for its college to approve it"
SUPER_LINK_MSG = "Super Admin accounts are recovered with an MFA reset by another Super Admin"
NOT_MEMBER_MSG = "This user is not a member of that college"
STUDENT_ROLES_MSG = "Student accounts cannot be given staff roles; create a staff account instead"
LAST_ADMIN_MSG = "This is the college's only active College Admin; make someone else College Admin first"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _like(q: str) -> str:
    esc = q.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{esc}%"


async def _role_ids(session: AsyncSession) -> dict[str, int]:
    return {n: i for i, n in (await session.execute(select(Role.id, Role.name))).all()}


async def search_users(
    session: AsyncSession,
    *,
    q: str | None,
    institution_id: int | None,
    role: str | None,
    status: str | None,
    page: int,
) -> dict:
    query = (q or "").strip()
    if query and len(query) < 2:
        raise AuthError(QUERY_MSG, 422)
    conds = []
    if query:
        pattern = _like(query)
        conds.append(or_(
            func.lower(User.full_name).like(pattern, escape="\\"),
            func.lower(func.coalesce(User.email, "")).like(pattern, escape="\\"),
            exists().where(
                InstitutionMembership.user_id == User.id,
                func.lower(func.coalesce(InstitutionMembership.register_number, "")).like(
                    pattern, escape="\\"
                ),
                *( [InstitutionMembership.institution_id == institution_id] if institution_id else [] ),
            ),
        ))
    if institution_id:
        conds.append(exists().where(
            InstitutionMembership.user_id == User.id,
            InstitutionMembership.institution_id == institution_id,
        ))
    if role == RoleName.super_admin.value:
        conds.append(User.is_super_admin.is_(True))
    elif role:
        role_cond = [UserRole.user_id == User.id, Role.name == role]
        if institution_id and role not in PLATFORM_ROLES:
            role_cond.append(UserRole.institution_id == institution_id)
        conds.append(
            exists().where(UserRole.role_id == Role.id, *role_cond)
        )
    if status:
        conds.append(User.status == status)

    total = await session.scalar(select(func.count(User.id)).where(*conds)) or 0
    page = max(1, page)
    users = list((await session.scalars(
        select(User).where(*conds)
        .order_by(func.lower(User.full_name), User.id)
        .offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE)
    )).all())
    rows = await describe(session, users)
    return {
        "items": rows,
        "total": total,
        "page": page,
        "page_size": PAGE_SIZE,
        "pages": max(1, -(-total // PAGE_SIZE)),
    }


async def describe(session: AsyncSession, users: list[User]) -> list[dict]:
    """Each user with their colleges (code, name, roll number, roles)."""
    ids = [u.id for u in users]
    if not ids:
        return []
    mem = (await session.execute(
        select(InstitutionMembership, Institution)
        .join(Institution, Institution.id == InstitutionMembership.institution_id)
        .where(InstitutionMembership.user_id.in_(ids))
        .order_by(Institution.name)
    )).all()
    roles = (await session.execute(
        select(UserRole.user_id, UserRole.institution_id, Role.name)
        .join(Role, Role.id == UserRole.role_id)
        .where(UserRole.user_id.in_(ids))
    )).all()
    by_scope: dict[tuple[int, int | None], list[str]] = {}
    for uid, iid, name in roles:
        by_scope.setdefault((uid, iid), []).append(name)
    colleges: dict[int, list[dict]] = {}
    for m, inst in mem:
        colleges.setdefault(m.user_id, []).append({
            "institution_id": inst.id,
            "code": inst.code,
            "name": inst.name,
            "institution_status": inst.status,
            "roll_number": m.register_number,
            "membership_status": m.status,
            "roles": sorted(by_scope.get((m.user_id, inst.id), [])),
        })
    out = []
    for u in users:
        platform = sorted(set(by_scope.get((u.id, None), [])) & set(PLATFORM_ROLES))
        if u.is_super_admin and RoleName.super_admin.value not in platform:
            platform = sorted([*platform, RoleName.super_admin.value])
        out.append({
            "id": u.id,
            "full_name": u.full_name,
            "email": u.email,
            "status": u.status,
            "is_super_admin": u.is_super_admin,
            "mfa_enabled": u.mfa_enabled,
            "platform_roles": platform,
            "colleges": colleges.get(u.id, []),
        })
    return out


async def _target(session: AsyncSession, actor_id: int, user_id: int) -> User:
    user = await session.get(User, user_id)
    if user is None:
        raise AuthError(NOT_FOUND_MSG, 404)
    if user.id == actor_id:
        raise AuthError(SELF_MSG, 400)
    return user


async def _college_ids(session: AsyncSession, user_id: int) -> list[int]:
    return list((await session.scalars(
        select(InstitutionMembership.institution_id).where(InstitutionMembership.user_id == user_id)
    )).all())


async def _audit_each(
    session: AsyncSession, event: str, actor_id: int, user_id: int, detail: dict
) -> None:
    """One event per college, so each College Admin sees it in their audit
    log; a platform-only account gets one platform event."""
    colleges = await _college_ids(session, user_id) or [None]
    for iid in colleges:
        await record_audit(
            session, event, actor_user_id=actor_id, institution_id=iid,
            target=str(user_id), detail={**detail, "by_platform": True},
        )


async def disable(session: AsyncSession, actor_id: int, user_id: int, reason: str) -> User:
    user = await _target(session, actor_id, user_id)
    if user.status == UserStatus.disabled.value:
        raise AuthError(ALREADY_DISABLED_MSG, 409)
    if user.is_super_admin:
        others = await session.scalar(
            select(func.count(User.id)).where(
                User.is_super_admin.is_(True),
                User.status == UserStatus.active.value,
                User.id != user.id,
            )
        )
        if not others:
            raise AuthError(LAST_SUPER_MSG, 409)
    previous = user.status
    user.status = UserStatus.disabled.value
    # Signed out everywhere: refresh tokens stop now and every request
    # re-checks the account status, so access tokens stop too.
    await _revoke_all_user_tokens(session, user.id)
    await _audit_each(session, "user.disabled", actor_id, user.id,
                      {"reason": reason, "previous_status": previous})
    return user


async def enable(session: AsyncSession, actor_id: int, user_id: int, reason: str) -> User:
    user = await _target(session, actor_id, user_id)
    if user.status != UserStatus.disabled.value:
        raise AuthError(NOT_DISABLED_MSG, 409)
    user.status = UserStatus.active.value
    await _audit_each(session, "user.enabled", actor_id, user.id, {"reason": reason})
    return user


async def issue_access_link(
    session: AsyncSession, actor_id: int, user_id: int
) -> tuple[User, str, datetime, str | None]:
    """A one-time set-password link (7 days). Returns the user, the raw token,
    its expiry and a college name for the email."""
    user = await _target(session, actor_id, user_id)
    if user.is_super_admin:
        raise AuthError(SUPER_LINK_MSG, 403)
    if user.status == UserStatus.disabled.value:
        raise AuthError(DISABLED_MSG, 409)
    if user.status != UserStatus.active.value:
        raise AuthError(PENDING_MSG, 409)
    raw = generate_opaque_token()
    expires_at = _utcnow() + ACCESS_LINK_TTL
    session.add(PasswordResetToken(user_id=user.id, token_hash=hash_token(raw), expires_at=expires_at))
    await _audit_each(session, "account.access_link_issued", actor_id, user.id, {})
    name = await session.scalar(
        select(Institution.name)
        .join(InstitutionMembership, InstitutionMembership.institution_id == Institution.id)
        .where(InstitutionMembership.user_id == user.id)
        .order_by(Institution.name).limit(1)
    )
    return user, raw, expires_at, name


async def set_college_roles(
    session: AsyncSession, actor_id: int, user_id: int, institution_id: int,
    roles: list[str], reason: str,
) -> User:
    """Change a staff member's roles in one college (Faculty, College Admin)."""
    user = await _target(session, actor_id, user_id)
    m = await session.scalar(select(InstitutionMembership).where(
        InstitutionMembership.user_id == user.id,
        InstitutionMembership.institution_id == institution_id,
    ))
    if m is None:
        raise AuthError(NOT_MEMBER_MSG, 404)
    role_ids = await _role_ids(session)
    current = set((await session.scalars(
        select(Role.name).join(UserRole, UserRole.role_id == Role.id).where(
            UserRole.user_id == user.id, UserRole.institution_id == institution_id,
        )
    )).all())
    if RoleName.student.value in current:
        raise AuthError(STUDENT_ROLES_MSG, 409)
    wanted = set(roles)
    admin = RoleName.institution_admin.value
    if admin in current and admin not in wanted:
        others = await session.scalar(
            select(func.count(UserRole.id))
            .join(User, User.id == UserRole.user_id)
            .join(InstitutionMembership, and_(
                InstitutionMembership.user_id == UserRole.user_id,
                InstitutionMembership.institution_id == institution_id,
            ))
            .where(
                UserRole.role_id == role_ids[admin],
                UserRole.institution_id == institution_id,
                UserRole.user_id != user.id,
                User.status == UserStatus.active.value,
                InstitutionMembership.status == UserStatus.active.value,
            )
        )
        if not others:
            raise AuthError(LAST_ADMIN_MSG, 409)
    previous = sorted(current & set(STAFF_ROLES))
    if set(previous) == wanted:
        return user
    for name in current - wanted:
        if name in STAFF_ROLES:
            row = await session.scalar(select(UserRole).where(
                UserRole.user_id == user.id, UserRole.institution_id == institution_id,
                UserRole.role_id == role_ids[name],
            ))
            if row is not None:
                await session.delete(row)
    for name in wanted - current:
        session.add(UserRole(user_id=user.id, role_id=role_ids[name], institution_id=institution_id))
    await record_audit(
        session, "user.roles_changed", actor_user_id=actor_id, institution_id=institution_id,
        target=str(user.id),
        detail={"previous": previous, "roles": sorted(wanted), "reason": reason, "by_platform": True},
    )
    return user

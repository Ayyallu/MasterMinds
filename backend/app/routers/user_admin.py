"""US-46: Super Admin account support across colleges."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.dependencies import require_super_admin
from app.email import send_email, templates as email_templates
from app.models import RoleName, User, UserStatus
from app.schemas import CurrentUser
from app.schemas_platform_users import AccountReasonIn, CollegeRolesIn, PasswordResetIn
from app.services import college_email_service as college_email
from app.services import password_admin_service, user_admin_service as svc
from app.services.auth_service import AuthError, record_audit

router = APIRouter(prefix="/admin/users", tags=["user-admin"])

SuperDep = Annotated[CurrentUser, Depends(require_super_admin())]
DbDep = Annotated[AsyncSession, Depends(get_session)]
ROLE_FILTERS = {r.value for r in RoleName}
STATUS_FILTERS = {s.value for s in UserStatus}


def _err(exc: AuthError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.message)


async def _one(session: AsyncSession, user: User) -> dict:
    return (await svc.describe(session, [user]))[0]


@router.get("")
async def search(
    current: SuperDep,
    session: DbDep,
    q: str | None = Query(default=None, max_length=200),
    institution_id: int | None = None,
    role: str | None = None,
    status: str | None = None,
    page: int = Query(default=1, ge=1, le=10_000),
) -> dict:
    if role is not None and role not in ROLE_FILTERS:
        raise HTTPException(status_code=422, detail="Unknown role")
    if status is not None and status not in STATUS_FILTERS:
        raise HTTPException(status_code=422, detail="Unknown status")
    try:
        result = await svc.search_users(
            session, q=q, institution_id=institution_id, role=role, status=status, page=page
        )
    except AuthError as exc:
        raise _err(exc)
    # Cross-college access is audited; the search text itself is not stored.
    await record_audit(
        session, "user.searched", actor_user_id=current.id, institution_id=institution_id,
        detail={"results": result["total"], "page": result["page"], "filtered": bool(q)},
    )
    await session.commit()
    return result


@router.get("/{user_id}")
async def get_user(user_id: int, _: SuperDep, session: DbDep) -> dict:
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail=svc.NOT_FOUND_MSG)
    return await _one(session, user)


@router.post("/{user_id}/disable")
async def disable(user_id: int, payload: AccountReasonIn, current: SuperDep, session: DbDep) -> dict:
    try:
        user = await svc.disable(session, current.id, user_id, payload.reason)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return await _one(session, user)


@router.post("/{user_id}/enable")
async def enable(user_id: int, payload: AccountReasonIn, current: SuperDep, session: DbDep) -> dict:
    try:
        user = await svc.enable(session, current.id, user_id, payload.reason)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return await _one(session, user)


@router.post("/{user_id}/access-link")
async def access_link(user_id: int, current: SuperDep, session: DbDep) -> dict:
    """Email a one-time set-password link, or return it once when it could
    not be emailed (no address, email off or delivery failed)."""
    try:
        user, raw, expires_at, college = await svc.issue_access_link(session, current.id, user_id)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    sent = False
    if user.email:
        sent = await send_email(
            email_templates.platform_access_link(user.email, raw, college), kind="access_link",
            provider=await college_email.for_account(session, user.id),
        )
    result: dict = {"user_id": user.id, "expires_at": expires_at.isoformat(), "email_sent": sent}
    if sent:
        result["sent_to"] = user.email
    else:
        result["token"] = raw
    return result


@router.post("/{user_id}/reset-password")
async def reset_password(
    user_id: int, payload: PasswordResetIn, current: SuperDep, session: DbDep
) -> dict:
    """US-57: end the current password of any user except a Super Admin."""
    try:
        reset = await password_admin_service.reset_any_user(
            session, current.id, user_id, payload.reason, payload.new_password
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return await password_admin_service.deliver(session, reset)


@router.put("/{user_id}/roles")
async def set_roles(user_id: int, payload: CollegeRolesIn, current: SuperDep, session: DbDep) -> dict:
    try:
        user = await svc.set_college_roles(
            session, current.id, user_id, payload.institution_id, payload.roles, payload.reason
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return await _one(session, user)

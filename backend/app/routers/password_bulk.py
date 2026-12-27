"""US-58: the Super Admin resets the passwords of a whole college."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.dependencies import require_super_admin
from app.schemas import CurrentUser
from app.schemas_platform_users import BulkResetIn, BulkResetScopeIn
from app.services import password_bulk_service as svc
from app.services.auth_service import AuthError

router = APIRouter(prefix="/admin/institutions/{institution_id}/password-resets", tags=["password-resets"])

SuperDep = Annotated[CurrentUser, Depends(require_super_admin())]
DbDep = Annotated[AsyncSession, Depends(get_session)]


def _err(exc: AuthError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.message)


@router.post("/preview")
async def preview(institution_id: int, payload: BulkResetScopeIn, current: SuperDep, session: DbDep) -> dict:
    """Whom a reset would touch. Changes nothing."""
    try:
        return await svc.preview(session, institution_id, current.id, payload.scope)
    except AuthError as exc:
        raise _err(exc)


@router.post("", status_code=status.HTTP_201_CREATED)
async def reset_college(institution_id: int, payload: BulkResetIn, current: SuperDep, session: DbDep) -> dict:
    """The same idempotency key gives the first result and resets nobody again."""
    try:
        run = await svc.reset_college(
            session, institution_id, current.id, scope=payload.scope, reason=payload.reason,
            college_code=payload.college_code, totp_code=payload.totp_code, key=payload.idempotency_key,
        )
    except AuthError as exc:
        await session.rollback()
        raise _err(exc)
    await session.commit()
    return await svc.describe(session, run)


@router.get("")
async def list_resets(institution_id: int, _: SuperDep, session: DbDep) -> list[dict]:
    return await svc.list_resets(session, institution_id)


@router.get("/{reset_id}")
async def get_reset(institution_id: int, reset_id: int, _: SuperDep, session: DbDep) -> dict:
    try:
        return await svc.get_reset(session, institution_id, reset_id)
    except AuthError as exc:
        raise _err(exc)


@router.post("/{reset_id}/links")
async def take_links(
    institution_id: int, reset_id: int, current: SuperDep, session: DbDep, response: Response
) -> dict:
    """One-time links for people without an email, as CSV text. Only once."""
    try:
        text = await svc.take_links(session, institution_id, current.id, reset_id)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    response.headers["Cache-Control"] = "no-store"
    return {"csv": text}

"""Programme endpoints (US-28): College Admin manages programmes under departments."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.dependencies import require_institution_admin, require_institution_staff
from app.schemas import CurrentUser
from app.schemas_academic import ProgrammeIn
from app.services import programme_service
from app.services.auth_service import AuthError

router = APIRouter(prefix="/institutions/{institution_id}/programmes", tags=["programmes"])


def _err(exc: AuthError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("")
async def list_programmes(
    institution_id: int,
    department_id: int | None = Query(default=None),
    _: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    return await programme_service.list_programmes(session, institution_id, department_id)


@router.post("", status_code=201)
async def create_programme(
    institution_id: int,
    payload: ProgrammeIn,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    try:
        prog = await programme_service.create_programme(session, institution_id, payload, current.id)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return await programme_service.serialize_one(session, prog)


@router.put("/{programme_id}")
async def update_programme(
    institution_id: int,
    programme_id: int,
    payload: ProgrammeIn,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    try:
        prog = await programme_service.update_programme(
            session, institution_id, programme_id, payload, current.id
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return await programme_service.serialize_one(session, prog)


@router.delete("/{programme_id}", status_code=204)
async def delete_programme(
    institution_id: int,
    programme_id: int,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    try:
        await programme_service.delete_programme(session, institution_id, programme_id, current.id)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()

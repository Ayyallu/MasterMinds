"""US-17 (gap #7): per-student extra time. College Admins only."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.dependencies import require_institution_admin
from app.schemas import CurrentUser
from app.schemas_exams import AccommodationIn
from app.services import accommodation_service
from app.services.auth_service import AuthError

router = APIRouter(prefix="/institutions/{institution_id}/accommodations", tags=["accommodations"])


def _err(exc: AuthError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("")
async def list_accommodations(
    institution_id: int,
    student_user_id: int | None = None,
    exam_id: int | None = None,
    _: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    """With `exam_id`, the rows that apply to that exam (its own and all-exams ones)."""
    return await accommodation_service.list_accommodations(
        session, institution_id, student_user_id=student_user_id, exam_id=exam_id
    )


@router.put("")
async def set_accommodation(
    institution_id: int,
    payload: AccommodationIn,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    """Create or change a student's extra time; applies to attempts started afterwards."""
    try:
        out = await accommodation_service.set_accommodation(session, institution_id, current.id, payload)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return out


@router.delete("/{accommodation_id}", status_code=204)
async def remove_accommodation(
    institution_id: int,
    accommodation_id: int,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    try:
        await accommodation_service.remove_accommodation(session, institution_id, current.id, accommodation_id)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()

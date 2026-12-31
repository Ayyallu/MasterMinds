"""US-52: dashboard summaries for each role."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.dependencies import (
    get_current_user,
    require_institution_admin,
    require_institution_staff,
    require_super_admin,
)
from app.schemas import CurrentUser
from app.services import dashboard_service, internal_marks_service
from app.services.auth_service import AuthError

router = APIRouter(tags=["dashboard"])


def _err(exc: AuthError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("/institutions/{institution_id}/dashboard")
async def college_dashboard(
    institution_id: int,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Faculty: their offerings, exams by status, questions in review, AI use for
    their courses. College Admin adds approvals, pending registrations and budget."""
    try:
        out = await dashboard_service.college_dashboard(session, institution_id, current)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()  # exam statuses may have advanced with the clock
    return out


@router.get("/admin/dashboard")
async def platform_dashboard(
    _: CurrentUser = Depends(require_super_admin()),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await dashboard_service.platform_dashboard(session)


@router.get("/student/profile")
async def student_profile(
    institution_id: int = Query(...),
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    try:
        return await dashboard_service.student_profile(session, current, institution_id)
    except AuthError as exc:
        raise _err(exc)


@router.get("/student/internal-marks")
async def my_internal_marks(
    institution_id: int = Query(...),
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """US-122: the student's own marks in published exams, per course."""
    try:
        return await internal_marks_service.my_marks(session, current, institution_id)
    except AuthError as exc:
        raise _err(exc)


class StudentSettingsIn(BaseModel):
    internal_marks: bool


@router.get("/institutions/{institution_id}/student-settings")
async def student_settings(
    institution_id: int,
    _: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
) -> dict:
    try:
        return await internal_marks_service.student_settings(session, institution_id)
    except AuthError as exc:
        raise _err(exc)


@router.put("/institutions/{institution_id}/student-settings")
async def set_student_settings(
    institution_id: int,
    payload: StudentSettingsIn,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
) -> dict:
    try:
        out = await internal_marks_service.set_student_settings(
            session, institution_id, current.id, payload.internal_marks
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return out

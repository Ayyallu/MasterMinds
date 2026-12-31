"""US-123 to US-125: a student's progress, practising by themselves, and their mistakes."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StrictInt
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.dependencies import get_current_user, require_institution_staff
from app.schemas import CurrentUser
from app.services import practice_service, progress_service
from app.services.auth_service import AuthError

router = APIRouter(tags=["practice"])


class PracticeStartIn(BaseModel):
    institution_id: int
    course_id: int
    client_id: str = Field(pattern=r"^[A-Za-z0-9_-]{8,64}$")
    count: int = Field(default=10, ge=5, le=20)
    topic: str | None = Field(default=None, max_length=128)
    co_id: int | None = None
    mistakes: bool = False


class PracticeAnswerIn(BaseModel):
    item_id: int
    selected_option_ids: list[StrictInt] | None = Field(default=None, max_length=50)
    numerical_value: str | None = Field(default=None, max_length=64)


def _refused(exc: AuthError):
    """A refusal; during an exam also when it ends (UTC, None when open-ended)."""
    if not hasattr(exc, "locked_until"):
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    return JSONResponse(
        jsonable_encoder({"detail": exc.message, "locked": True, "locked_until": exc.locked_until}),
        status_code=exc.status_code,
    )


@router.get("/student/progress")
async def my_progress(
    institution_id: int = Query(...),
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    try:
        return await progress_service.my_progress(session, current, institution_id)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("/student/practice")
async def practice_overview(
    institution_id: int = Query(...),
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    try:
        return await practice_service.overview(session, current, institution_id)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("/student/practice/mistakes")
async def my_mistakes(
    institution_id: int = Query(...),
    course_id: int = Query(...),
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    try:
        return await practice_service.mistakes(session, current, institution_id, course_id)
    except AuthError as exc:
        return _refused(exc)


@router.post("/student/practice/sessions")
async def start_practice(
    payload: PracticeStartIn,
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    try:
        out = await practice_service.start(
            session, current, institution_id=payload.institution_id, course_id=payload.course_id,
            client_id=payload.client_id, count=payload.count, topic=payload.topic, co_id=payload.co_id,
            from_mistakes=payload.mistakes,
        )
    except AuthError as exc:
        return _refused(exc)
    await session.commit()
    return out


@router.get("/student/practice/sessions/{session_id}")
async def read_practice(
    session_id: int,
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    try:
        out = await practice_service.read(session, current, session_id)
    except AuthError as exc:
        return _refused(exc)
    await session.commit()  # questions that may no longer be practised were left out
    return out


@router.post("/student/practice/sessions/{session_id}/answers")
async def check_answer(
    session_id: int,
    payload: PracticeAnswerIn,
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Final for this question. Sending it again returns the first answer's outcome."""
    try:
        out = await practice_service.check(session, current, session_id, payload.item_id, payload)
    except AuthError as exc:
        return _refused(exc)
    await session.commit()
    return out


@router.get("/institutions/{institution_id}/offerings/{offering_id}/practice")
async def offering_practice(
    institution_id: int,
    offering_id: int,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """For the course's faculty, HoD and College Admins: numbers, never names."""
    try:
        return await practice_service.offering_use(session, institution_id, offering_id, current)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

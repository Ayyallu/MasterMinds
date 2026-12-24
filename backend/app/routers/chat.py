"""US-61: the college's chatbot switch, and what a student may ask about."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.dependencies import get_current_user, require_institution_admin
from app.schemas import CurrentUser
from app.services import chat_service
from app.services.auth_service import AuthError

router = APIRouter(tags=["chatbot"])


class ChatSettingsIn(BaseModel):
    enabled: bool


def _err(exc: AuthError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("/institutions/{institution_id}/chat/settings")
async def get_chat_settings(
    institution_id: int,
    _: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await chat_service.college_settings(session, institution_id)


@router.put("/institutions/{institution_id}/chat/settings")
async def put_chat_settings(
    institution_id: int,
    payload: ChatSettingsIn,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
) -> dict:
    try:
        await chat_service.set_enabled(
            session, actor_id=current.id, institution_id=institution_id, enabled=payload.enabled
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return await chat_service.college_settings(session, institution_id)


@router.get("/student/chat")
async def student_chat(
    institution_id: int = Query(...),
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Whether to show the chatbot, and for which of the student's courses."""
    try:
        courses = await chat_service.student_courses(session, current, institution_id)
    except AuthError as exc:
        raise _err(exc)
    return {"enabled": courses is not None, "courses": courses or []}

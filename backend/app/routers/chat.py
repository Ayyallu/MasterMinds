"""US-61, US-63: the chatbot's switch, limits, and trying it out."""
from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, Field, StrictInt, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app import rate_limit
from app.ai.answering import QUESTION_MAX
from app.ai.base import ProviderError
from app.config import get_settings
from app.db import get_session
from app.dependencies import get_current_user, require_institution_admin, require_institution_staff
from app.routers.ai import _queue_budget_warning
from app.schemas import CurrentUser
from app.services import chat_answer_service, chat_budget_service, chat_lock_service, chat_service, outcome_service
from app.services.auth_service import AuthError

router = APIRouter(tags=["chatbot"])


class ChatSettingsIn(BaseModel):
    enabled: bool


class ChatLimitsIn(BaseModel):
    daily_limit: StrictInt
    budget_percent: StrictInt
    monthly_questions: StrictInt


class ChatTryIn(BaseModel):
    question: str = Field(max_length=QUESTION_MAX)

    @field_validator("question")
    @classmethod
    def _not_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Type a question")
        return value.strip()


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


@router.put("/institutions/{institution_id}/chat/limits")
async def put_chat_limits(
    institution_id: int,
    payload: ChatLimitsIn,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
) -> dict:
    try:
        await chat_service.set_limits(
            session, actor_id=current.id, institution_id=institution_id, values=payload.model_dump()
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return await chat_service.college_settings(session, institution_id)


@router.post("/institutions/{institution_id}/courses/{course_id}/chat/try")
async def try_chat(
    institution_id: int,
    course_id: int,
    payload: ChatTryIn,
    background: BackgroundTasks,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Staff ask one question, as students would. Works before the college
    turns the chatbot on. Nothing is saved; the cost counts."""
    if not get_settings().chat_enabled:
        raise HTTPException(status_code=404, detail="The chatbot is not available")
    try:
        course = await outcome_service.course_of(session, institution_id, course_id)
        if not await outcome_service.can_manage(session, current, institution_id, course):
            raise AuthError("Only the course's faculty, its Head of Department and College Admins can try this", 403)
        # Staff of one college can be a student with an exam in another.
        await chat_lock_service.require_open(session, current, course.id)
        documents = await chat_service.shared_document_ids(session, institution_id, course.id)
        if not documents:
            raise AuthError("Share a document with the chatbot first", 409)
        await rate_limit.enforce(f"chat-try:{current.id}", 30, 3600, "Too many test questions. Try again later.")
        result = await chat_answer_service.ask(
            session, course=course, user_id=current.id, question=payload.question,
            document_ids=documents, trial=True,
        )
        if result.warning_due:
            await _queue_budget_warning(session, background, institution_id)
        await chat_lock_service.require_open(session, current, course.id)
    except AuthError as exc:
        raise _err(exc)
    except ProviderError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    answer = result.answer
    return {
        "status": answer.status,
        "answer": answer.text,
        "sources": [{"title": s.title, "label": s.label} for s in answer.cited],
    }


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
    if courses is None:
        return {"enabled": False, "courses": []}
    return {
        "enabled": True,
        "courses": courses,
        **await chat_budget_service.student_status(session, institution_id, current.id),
    }

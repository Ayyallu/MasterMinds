"""US-60 to US-63: the chatbot's switch, limits, trying it out, and students' chats."""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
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
from app.services import chat_answer_service, chat_budget_service, chat_lock_service, chat_service, chat_thread_service, outcome_service
from app.services.auth_service import AuthError

router = APIRouter(tags=["chatbot"])


class ChatSettingsIn(BaseModel):
    enabled: bool


class ChatLimitsIn(BaseModel):
    daily_limit: StrictInt
    budget_percent: StrictInt
    monthly_questions: StrictInt


class ChatTryIn(BaseModel):
    model_config = {"hide_input_in_errors": True}

    question: str = Field(max_length=QUESTION_MAX)

    @field_validator("question")
    @classmethod
    def _not_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Type a question")
        return value.strip()


class ChatAskIn(ChatTryIn):
    institution_id: int
    course_id: int
    thread_id: int | None = None
    client_id: str = Field(pattern=r"^[A-Za-z0-9-]{8,64}$")


def _refused(exc: AuthError) -> JSONResponse:
    """A refusal that also says when to come back, as UTC times. Returned, not
    raised, so that background tasks still run."""
    body = {"detail": exc.message}
    for name in ("locked_until", "resets_at"):
        if hasattr(exc, name):
            when: datetime | None = getattr(exc, name)
            body[name] = when
    return JSONResponse(jsonable_encoder(body), status_code=exc.status_code)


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
):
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
        return _refused(exc)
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


@router.post("/student/chat/ask")
async def ask(
    payload: ChatAskIn,
    background: BackgroundTasks,
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """One question. Send the same ``client_id`` again to retry it."""
    try:
        asked = await chat_thread_service.ask(
            session, current, institution_id=payload.institution_id, course_id=payload.course_id,
            thread_id=payload.thread_id, client_id=payload.client_id, question=payload.question,
        )
    except AuthError as exc:
        return _refused(exc)
    if asked.warning_due:
        await _queue_budget_warning(session, background, payload.institution_id)
    return _refused(asked.locked) if asked.locked else asked.turn


@router.get("/student/chat/threads")
async def list_threads(
    institution_id: int = Query(...),
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    try:
        return await chat_thread_service.list_threads(session, current, institution_id)
    except AuthError as exc:
        return _refused(exc)


@router.get("/student/chat/threads/{thread_id}")
async def read_thread(
    thread_id: int,
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    try:
        return await chat_thread_service.read_thread(session, current, thread_id)
    except AuthError as exc:
        return _refused(exc)


@router.delete("/student/chat/threads/{thread_id}", status_code=204)
async def delete_thread(
    thread_id: int,
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    try:
        await chat_thread_service.delete_thread(session, current, thread_id)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return Response(status_code=204)

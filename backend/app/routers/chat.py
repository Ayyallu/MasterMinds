"""US-60 to US-65: the chatbot's switch, limits, trying it out, and students' chats."""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, Response, UploadFile
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StrictInt, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app import rate_limit
from app.ai.answering import QUESTION_MAX
from app.ai.base import ProviderError
from app.config import get_settings
from app.db import get_session
from app.dependencies import get_current_user, require_institution_admin, require_institution_staff, require_super_admin
from app.email import send_email
from app.models import Course, Institution
from app.schemas import CurrentUser
from app.services import ai_job_service, chat_answer_service, chat_budget_service, chat_lock_service, chat_report_service, chat_service, chat_switch, chat_thread_service, outcome_service, syllabus_service
from app.services.auth_service import AuthError


async def _queue_budget_warning(session: AsyncSession, background: BackgroundTasks, institution_id: int) -> None:
    """US-38: sent after the response."""
    for message, provider in await ai_job_service.budget_warnings(session, institution_id):
        background.add_task(send_email, message, kind="ai_budget_warning", provider=provider)


router = APIRouter(tags=["chatbot"])


class ChatSettingsIn(BaseModel):
    enabled: bool


class ChatAllowedIn(BaseModel):
    allowed: bool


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
    course_id: int | None  # null: about the college itself (US-65)
    thread_id: int | None = None
    client_id: str = Field(pattern=r"^[A-Za-z0-9-]{8,64}$")


class ReportIn(BaseModel):
    model_config = {"hide_input_in_errors": True}

    reason: str = Field(max_length=2000)


class CorrectionIn(BaseModel):
    correction: str = Field(max_length=10_000)


class MaterialIn(BaseModel):
    question: str = Field(max_length=2000)
    # As when sharing a document: it holds no exam questions or answers.
    no_exam_questions: bool = False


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


@router.get("/admin/chat/colleges")
async def list_chat_colleges(
    _: CurrentUser = Depends(require_super_admin()),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await chat_switch.overview(session)


@router.put("/admin/chat/colleges/{institution_id}")
async def put_chat_allowed(
    institution_id: int,
    payload: ChatAllowedIn,
    current: CurrentUser = Depends(require_super_admin()),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """The Super Admin makes the chatbot available to a college, or takes it away."""
    try:
        await chat_switch.set_allowed(
            session, actor_id=current.id, institution_id=institution_id, allowed=payload.allowed
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return {"institution_id": institution_id, "allowed": payload.allowed}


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
    await _available(session, institution_id)
    try:
        course = await outcome_service.course_of(session, institution_id, course_id)
        if not await outcome_service.can_manage(session, current, institution_id, course):
            raise AuthError("Only the course's faculty, its Head of Department and College Admins can try this", 403)
    except AuthError as exc:
        return _refused(exc)
    return await _try(session, background, current, course, payload.question)


@router.post("/institutions/{institution_id}/chat/try")
async def try_college_chat(
    institution_id: int,
    payload: ChatTryIn,
    background: BackgroundTasks,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    """US-65: the same, about the college's own documents."""
    await _available(session, institution_id)
    college = await session.get(Institution, institution_id)
    if college is None:
        raise HTTPException(status_code=404, detail="College not found")
    return await _try(session, background, current, college, payload.question)


async def _available(session: AsyncSession, institution_id: int) -> None:
    try:
        await chat_switch.require(session, institution_id)
    except AuthError as exc:
        raise _err(exc)


async def _try(
    session: AsyncSession, background: BackgroundTasks, current: CurrentUser, about: Course | Institution, question: str
):
    institution_id, course_id = (about.id, None) if isinstance(about, Institution) else (about.institution_id, about.id)
    try:
        # Staff of one college can be a student with an exam in another.
        await chat_lock_service.require_open(session, current, course_id)
        documents = await chat_service.shared_document_ids(session, institution_id, course_id)
        if not documents:
            raise AuthError("Share a document with the chatbot first", 409)
        await rate_limit.enforce(f"chat-try:{current.id}", 30, 3600, "Too many test questions. Try again later.")
        result = await chat_answer_service.ask(
            session, course=about, user_id=current.id, question=question,
            document_ids=documents, trial=True,
        )
        if result.warning_due:
            await _queue_budget_warning(session, background, institution_id)
        await chat_lock_service.require_open(session, current, course_id)
    except AuthError as exc:
        return _refused(exc)
    except ProviderError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    answer = result.answer
    return {
        "status": answer.status,
        "answer": answer.text,
        "sources": chat_thread_service.sources_out(answer.cited),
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
        return {"enabled": False, "courses": [], "college": None}
    return {
        "enabled": True,
        "courses": courses,
        "college": await chat_service.student_college(session, current, institution_id),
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


@router.post("/student/chat/turns/{turn_id}/report")
async def report_answer(
    turn_id: int,
    payload: ReportIn,
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """US-64: send this answer, with a reason, to the course's faculty."""
    try:
        turn = await chat_thread_service.report_answer(session, current, turn_id, payload.reason)
    except AuthError as exc:
        return _refused(exc)
    await session.commit()
    return turn


@router.get("/institutions/{institution_id}/chat/reports")
async def list_reports(
    institution_id: int,
    corrected: bool = False,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Reports of the courses this person manages, never saying who sent them."""
    try:
        return await chat_report_service.list_reports(session, current, institution_id, corrected=corrected)
    except AuthError as exc:
        raise _err(exc)


@router.post("/institutions/{institution_id}/chat/reports/{report_id}/correct")
async def correct_report(
    institution_id: int,
    report_id: int,
    payload: CorrectionIn,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
) -> dict:
    try:
        out = await chat_report_service.correct(session, current, institution_id, report_id, payload.correction)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return out


@router.post("/institutions/{institution_id}/chat/reports/{report_id}/course-material")
async def add_correction_to_material(
    institution_id: int,
    report_id: int,
    payload: MaterialIn,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
) -> dict:
    try:
        out = await chat_report_service.add_to_material(
            session, current, institution_id, report_id,
            question=payload.question, no_exam_questions=payload.no_exam_questions,
        )
    except AuthError as exc:
        await session.rollback()
        raise _err(exc)
    await session.commit()
    return out


class PublishIn(BaseModel):
    published: bool
    # As for course documents: it holds no exam questions or answers.
    no_exam_questions: bool = False


@router.get("/institutions/{institution_id}/chat/documents")
async def list_college_documents(
    institution_id: int,
    _: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """US-65: documents about the college itself, such as exam rules."""
    await _available(session, institution_id)
    return {
        "max_bytes": get_settings().upload_max_bytes,
        "documents": await syllabus_service.list_college_documents(session, institution_id),
    }


@router.post("/institutions/{institution_id}/chat/documents", status_code=201)
async def upload_college_document(
    institution_id: int,
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Uploaded, not yet published: students get nothing from it."""
    await _available(session, institution_id)
    content = await file.read(get_settings().upload_max_bytes + 1)
    try:
        doc, _rows = await syllabus_service.upload_syllabus(
            session, current, institution_id, None, filename=file.filename or "document", content=content, title=title,
        )
    except AuthError as exc:
        await session.rollback()
        raise _err(exc)
    await session.commit()
    return {"id": doc.id, "title": doc.title or doc.filename, "text_status": doc.text_status}


@router.put("/institutions/{institution_id}/chat/documents/{document_id}")
async def publish_college_document(
    institution_id: int,
    document_id: int,
    payload: PublishIn,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
) -> dict:
    await _available(session, institution_id)
    try:
        await syllabus_service.get_college_document(session, institution_id, document_id)
        doc = await syllabus_service.set_shared(
            session, current, institution_id, document_id,
            shared=payload.published, no_exam_questions=payload.no_exam_questions,
        )
    except AuthError as exc:
        await session.rollback()
        raise _err(exc)
    await session.commit()
    return {"id": doc.id, "published_at": doc.shared_at}


@router.delete("/institutions/{institution_id}/chat/documents/{document_id}", status_code=204)
async def delete_college_document(
    institution_id: int,
    document_id: int,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
) -> Response:
    try:
        await syllabus_service.get_college_document(session, institution_id, document_id)
        key = await syllabus_service.delete_syllabus(session, current, institution_id, document_id)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    await syllabus_service.remove_file(key)
    return Response(status_code=204)

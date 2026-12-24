"""US-61, US-65: is the chatbot on, and what may it read?

``open_documents`` is the only way to get the material for a student's
question: it checks the switch, the registration and the exam lock (US-62).
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import ChatSettings, Course, CourseOffering, CourseRegistration, Document, RoleName
from app.schemas import CurrentUser
from app.services import chat_budget_service, chat_lock_service
from app.services.auth_service import AuthError, record_audit


async def is_on(session: AsyncSession, institution_id: int) -> bool:
    if not get_settings().chat_enabled:
        return False
    return bool(await session.scalar(
        select(ChatSettings.enabled).where(ChatSettings.institution_id == institution_id)
    ))


def _shared(institution_id: int):
    return (
        Document.institution_id == institution_id,
        Document.shared_with_students.is_(True),
        Document.text_status == "ready",
    )


async def college_settings(session: AsyncSession, institution_id: int) -> dict:
    """What the College Admin sees: the switch and what each course shares."""
    enabled = await session.scalar(
        select(ChatSettings.enabled).where(ChatSettings.institution_id == institution_id)
    )
    rows = await session.execute(
        select(Course.id, Course.code, Course.name, func.count(Document.id))
        .join(Document, Document.course_id == Course.id)
        .where(Course.institution_id == institution_id, *_shared(institution_id))
        .group_by(Course.id, Course.code, Course.name)
        .order_by(Course.code, Course.id)
    )
    return {
        "available": get_settings().chat_enabled,
        "enabled": bool(enabled),
        "courses": [{"id": i, "code": c, "name": n, "documents": k} for i, c, n, k in rows],
        "limits": await chat_budget_service.limits_of(session, institution_id),
        "month": await chat_budget_service.month_status(session, institution_id),
    }


async def _locked_row(session: AsyncSession, institution_id: int) -> ChatSettings:
    if not get_settings().chat_enabled:
        raise AuthError("The chatbot is not available", 404)
    row = await session.get(ChatSettings, institution_id, with_for_update=True)
    if row is None:
        row = ChatSettings(institution_id=institution_id, enabled=False)
        try:
            async with session.begin_nested():
                session.add(row)
        except IntegrityError:  # another request created it first
            row = await session.get(ChatSettings, institution_id, with_for_update=True, populate_existing=True)
    return row


LIMITS = {  # field: (lowest, highest, message)
    "daily_limit": (1, 200, "Enter between 1 and 200 questions a day"),
    "budget_percent": (1, 100, "Enter a share between 1 and 100 percent"),
    "monthly_questions": (1, 1_000_000, "Enter between 1 and 1000000 questions a month"),
}


async def set_limits(session: AsyncSession, *, actor_id: int, institution_id: int, values: dict[str, int]) -> None:
    """US-63: the College Admin changes how much the chatbot may be used."""
    for name, value in values.items():
        low, high, message = LIMITS[name]
        if not low <= value <= high:
            raise AuthError(message, 422)
    row = await _locked_row(session, institution_id)
    previous = {name: getattr(row, name) for name in values}
    if previous == values:
        return
    for name, value in values.items():
        setattr(row, name, value)
    row.updated_at = datetime.now(timezone.utc)
    row.updated_by_user_id = actor_id
    await record_audit(
        session, "chat.limits_changed", actor_user_id=actor_id, institution_id=institution_id,
        target=str(institution_id), detail={"previous": previous, "new": values},
    )


async def set_enabled(session: AsyncSession, *, actor_id: int, institution_id: int, enabled: bool) -> None:
    row = await _locked_row(session, institution_id)
    if row.enabled == enabled:
        return
    row.enabled = enabled
    row.updated_at = datetime.now(timezone.utc)
    row.updated_by_user_id = actor_id
    await record_audit(
        session, "chat.turned_on" if enabled else "chat.turned_off", actor_user_id=actor_id,
        institution_id=institution_id, target=str(institution_id), detail={},
    )


def _check_student(current: CurrentUser, institution_id: int) -> None:
    if RoleName.student.value not in current.roles_by_institution.get(institution_id, []):
        raise AuthError("Student access required", 403)


async def require_student(session: AsyncSession, current: CurrentUser, institution_id: int) -> None:
    """A student of a college that has the chatbot on."""
    _check_student(current, institution_id)
    if not await is_on(session, institution_id):
        raise AuthError("The chatbot is not available", 404)


async def student_courses(session: AsyncSession, current: CurrentUser, institution_id: int) -> list[dict] | None:
    """Courses the student is registered for that have shared material.
    None when the chatbot is off in this college."""
    _check_student(current, institution_id)
    if not await is_on(session, institution_id):
        return None
    rows = await session.execute(
        select(Course.id, Course.code, Course.name)
        .where(
            Course.institution_id == institution_id,
            Course.id.in_(
                select(CourseOffering.course_id)
                .join(CourseRegistration, CourseRegistration.offering_id == CourseOffering.id)
                .where(
                    CourseOffering.institution_id == institution_id,
                    CourseRegistration.student_user_id == current.id,
                    CourseRegistration.status == "active",
                )
            ),
            Course.id.in_(select(Document.course_id).where(*_shared(institution_id))),
        )
        .order_by(Course.code, Course.id)
    )
    lock = await chat_lock_service.current_lock(session, current)
    out = []
    for i, c, n in rows:
        locked, until = lock.of(i)
        out.append({"id": i, "code": c, "name": n, "locked": locked, "locked_until": until})
    return out


async def student_college(session: AsyncSession, current: CurrentUser, institution_id: int) -> dict | None:
    """US-65: whether the student can ask about the college itself. None when
    it has published nothing."""
    if not await shared_document_ids(session, institution_id, None):
        return None
    locked, until = (await chat_lock_service.current_lock(session, current)).of(None)
    return {"locked": locked, "locked_until": until}


async def open_documents(
    session: AsyncSession, current: CurrentUser, institution_id: int, course_id: int | None
) -> list[int]:
    """The documents a question about this course, or with None about the
    college itself (US-65), may be answered from.

    404 when the chatbot is off or the course is not one of the student's
    courses with shared material; ChatLocked (409) during an exam. After the AI
    has answered, call ``chat_lock_service.require_open`` again before showing
    the answer: an exam may have started meanwhile."""
    if course_id is None:
        await require_student(session, current, institution_id)
        documents = await shared_document_ids(session, institution_id, None)
        if not documents:
            raise AuthError("Your college has not published any information yet", 404)
        await chat_lock_service.require_open(session, current, None)
        return documents
    courses = await student_courses(session, current, institution_id)
    if not any(c["id"] == course_id for c in courses or []):
        raise AuthError("Course not found", 404)
    await chat_lock_service.require_open(session, current, course_id)
    return await shared_document_ids(session, institution_id, course_id)


async def shared_document_ids(session: AsyncSession, institution_id: int, course_id: int | None) -> list[int]:
    about = Document.for_college if course_id is None else Document.course_id == course_id
    return list(await session.scalars(
        select(Document.id).where(about, *_shared(institution_id)).order_by(Document.id)
    ))

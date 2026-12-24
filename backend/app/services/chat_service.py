"""US-61: is the chatbot on, and what may it read?

``student_courses`` and ``shared_document_ids`` are the only way course
material reaches a student through the chatbot (US-60 builds on them).
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import ChatSettings, Course, CourseOffering, CourseRegistration, Document, RoleName
from app.schemas import CurrentUser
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
    }


async def set_enabled(session: AsyncSession, *, actor_id: int, institution_id: int, enabled: bool) -> None:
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
    if row.enabled == enabled:
        return
    row.enabled = enabled
    row.updated_at = datetime.now(timezone.utc)
    row.updated_by_user_id = actor_id
    await record_audit(
        session, "chat.turned_on" if enabled else "chat.turned_off", actor_user_id=actor_id,
        institution_id=institution_id, target=str(institution_id), detail={},
    )


async def student_courses(session: AsyncSession, current: CurrentUser, institution_id: int) -> list[dict] | None:
    """Courses the student is registered for that have shared material.
    None when the chatbot is off in this college."""
    if RoleName.student.value not in current.roles_by_institution.get(institution_id, []):
        raise AuthError("Student access required", 403)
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
    return [{"id": i, "code": c, "name": n} for i, c, n in rows]


async def shared_document_ids(session: AsyncSession, institution_id: int, course_id: int) -> list[int]:
    return list(await session.scalars(
        select(Document.id).where(Document.course_id == course_id, *_shared(institution_id)).order_by(Document.id)
    ))

"""US-126: the course files that students may read.

Faculty turn it on per file (``documents.readable_by_students``), apart from
sharing with the chatbot. Every list and every download checks the switch, the
student's registration and the exam lock again, so an old link gives nothing.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Document
from app.schemas import CurrentUser
from app.services import chat_lock_service, practice_service, syllabus_service
from app.services.auth_service import AuthError

LOCKED_MSG = "Course material is closed while you have an exam"
NOT_FOUND = "Not found"


async def my_material(session: AsyncSession, current: CurrentUser, institution_id: int) -> list[dict]:
    """The student's courses that have files to read. A closed course says until when, without its files."""
    courses = {c.id: c for c in await practice_service.my_courses(session, current, institution_id)}
    files: dict[int, list[Document]] = {}
    for doc in await session.scalars(
        select(Document).where(Document.institution_id == institution_id, Document.course_id.in_(courses),
                               Document.readable_by_students)
        .order_by(*syllabus_service.IN_ORDER, Document.readable_at.desc(), Document.id.desc())
    ):
        files.setdefault(doc.course_id, []).append(doc)
    lock = await chat_lock_service.current_lock(session, current)
    out = []
    for course in courses.values():
        if course.id not in files:
            continue
        locked, until = lock.of(course.id)
        out.append({
            "id": course.id, "code": course.code, "name": course.name, "locked": locked, "locked_until": until,
            "files": [] if locked else [{
                "id": d.id, "title": d.title or d.filename, "filename": d.filename, "content_type": d.content_type,
                "size_bytes": d.size_bytes, "page_count": d.page_count, "added_at": d.readable_at,
            } for d in files[course.id]],
        })
    return out


async def open_file(session: AsyncSession, current: CurrentUser, document_id: int) -> tuple[Document, bytes]:
    doc = await session.get(Document, document_id)
    if doc is None or not doc.readable_by_students or doc.course_id is None:
        raise AuthError(NOT_FOUND, 404)
    try:
        courses = await practice_service.my_courses(session, current, doc.institution_id)
    except AuthError:  # not a student there: the same answer as for a file that is not there
        raise AuthError(NOT_FOUND, 404) from None
    if doc.course_id not in {c.id for c in courses}:
        raise AuthError(NOT_FOUND, 404)
    await chat_lock_service.require_open(session, current, doc.course_id, LOCKED_MSG)
    return doc, await syllabus_service.read_file(doc)

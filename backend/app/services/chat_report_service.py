"""US-64: a student reports a chatbot answer; the course's staff correct it.
Answers about the college itself (``course_id`` None, US-81) go to its College Admins.

A report is a copy of one question, its answer and sources, and the student's
reason. Staff never learn who sent it: no endpoint returns ``user_id`` and the
audit log does not record that a report was made. Text is never logged.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import false, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ChatReport, ChatThread, ChatTurn, Course, CourseOffering, OfferingFaculty, RoleName
from app.schemas import CurrentUser
from app.services import chat_lock_service, chat_service, chat_switch, outcome_service, syllabus_service
from app.services.auth_service import AuthError, record_audit

KEEP_FOR = timedelta(days=180)
MAX_LISTED = 100
REASON_MIN, REASON_MAX = 3, 500
CORRECTION_MAX = 2000
QUESTION_MAX = 500
NOT_FOUND = "Report not found"
# The answering rules prefer extracts whose title starts like this.
TITLE = "Faculty correction"


def student_view(report: ChatReport | None) -> dict | None:
    """What the student who reported it sees with their answer."""
    return report and {"correction": report.correction, "corrected_at": report.corrected_at}


async def by_turn(session: AsyncSession, turn_ids: list[int]) -> dict[int, ChatReport]:
    rows = await session.scalars(select(ChatReport).where(ChatReport.turn_id.in_(turn_ids)))
    return {r.turn_id: r for r in rows}


async def forget_turns(session: AsyncSession, turn_ids) -> None:
    """The chat goes, the report stays."""
    await session.execute(update(ChatReport).where(ChatReport.turn_id.in_(turn_ids)).values(turn_id=None))


async def report(session: AsyncSession, current: CurrentUser, turn_id: int, reason: str) -> ChatReport:
    reason = " ".join(reason.split())
    if not REASON_MIN <= len(reason) <= REASON_MAX:
        raise AuthError(f"Say what is wrong, in {REASON_MIN} to {REASON_MAX} characters", 422)
    turn = await session.get(ChatTurn, turn_id, with_for_update=True, populate_existing=True)
    if turn is None or turn.user_id != current.id:
        raise AuthError("Answer not found", 404)
    thread = await session.get(ChatThread, turn.thread_id)
    await chat_service.require_student(session, current, thread.institution_id)
    await chat_lock_service.require_open(session, current, thread.course_id)
    if turn.status != "answered":
        raise AuthError("Only an answer can be reported", 409)
    if await by_turn(session, [turn.id]):
        raise AuthError("You have already reported this answer", 409)
    row = ChatReport(
        institution_id=thread.institution_id, course_id=thread.course_id, user_id=current.id, turn_id=turn.id,
        question=turn.question, answer=turn.answer, sources=turn.sources, reason=reason,
        created_at=datetime.now(timezone.utc),
    )
    session.add(row)
    await session.flush()
    return row


def _is_admin(current: CurrentUser) -> bool:
    return current.is_super_admin or RoleName.institution_admin.value in current.roles


def _mine(current: CurrentUser, institution_id: int):
    """Reports of courses this person manages; the same people as
    ``outcome_service.can_manage``. Reports about the college have no course,
    so only College Admins get them."""
    if _is_admin(current):
        return ChatReport.institution_id == institution_id
    teaches = select(CourseOffering.course_id).join(
        OfferingFaculty, OfferingFaculty.offering_id == CourseOffering.id
    ).where(OfferingFaculty.user_id == current.id, CourseOffering.institution_id == institution_id)
    heads = select(Course.id).where(
        Course.institution_id == institution_id, Course.department_id.in_(current.hod_department_ids)
    ) if current.hod_department_ids else None
    return (ChatReport.institution_id == institution_id) & or_(
        ChatReport.course_id.in_(teaches), ChatReport.course_id.in_(heads) if heads is not None else false()
    )


def staff_view(row: ChatReport, code: str | None, name: str | None) -> dict:
    return {
        "id": row.id, "course_id": row.course_id, "course_code": code, "course_name": name,
        "question": row.question, "answer": row.answer, "sources": row.sources, "reason": row.reason,
        "created_at": row.created_at, "correction": row.correction, "corrected_at": row.corrected_at,
        "in_course_material": row.document_id is not None,
    }


async def list_reports(session: AsyncSession, current: CurrentUser, institution_id: int, *, corrected: bool) -> dict:
    await chat_switch.require(session, institution_id)
    mine = _mine(current, institution_id)
    waiting = ChatReport.correction.is_(None)
    rows = await session.execute(
        select(ChatReport, Course.code, Course.name).outerjoin(Course, Course.id == ChatReport.course_id)
        .where(mine, ~waiting if corrected else waiting)
        .order_by(ChatReport.created_at.desc(), ChatReport.id.desc()).limit(MAX_LISTED)
    )
    return {
        "waiting": await session.scalar(select(func.count()).select_from(ChatReport).where(mine, waiting)),
        "reports": [staff_view(*r) for r in rows],
    }


async def _managed(session: AsyncSession, current: CurrentUser, institution_id: int, report_id: int) -> tuple[ChatReport, Course | None]:
    await chat_switch.require(session, institution_id)
    row = await session.get(ChatReport, report_id, with_for_update=True, populate_existing=True)
    if row is None or row.institution_id != institution_id:
        raise AuthError(NOT_FOUND, 404)
    course = await session.get(Course, row.course_id) if row.course_id is not None else None
    allowed = _is_admin(current) if course is None else await outcome_service.can_manage(session, current, institution_id, course)
    if not allowed:
        raise AuthError(NOT_FOUND, 404)
    if row.document_id is not None:
        if course is None:
            raise AuthError("This correction is in the college information. Delete it there to change it.", 409)
        raise AuthError("This correction is in the course material. Delete it from the syllabus to change it.", 409)
    return row, course


async def correct(session: AsyncSession, current: CurrentUser, institution_id: int, report_id: int, text: str) -> dict:
    """Write or change the correction; the student sees it with the answer."""
    row, course = await _managed(session, current, institution_id, report_id)
    text = syllabus_service._clean(text)
    if not REASON_MIN <= len(text) <= CORRECTION_MAX:
        raise AuthError(f"Write a correction of {REASON_MIN} to {CORRECTION_MAX} characters", 422)
    if text != row.correction:
        row.correction, row.corrected_at, row.corrected_by_user_id = text, datetime.now(timezone.utc), current.id
        await record_audit(session, "chat.report_corrected", actor_user_id=current.id, institution_id=institution_id,
                           target=str(row.id), detail={"course_id": row.course_id})
        await session.flush()
    return staff_view(row, course and course.code, course and course.name)


async def add_to_material(
    session: AsyncSession, current: CurrentUser, institution_id: int, report_id: int,
    *, question: str, no_exam_questions: bool,
) -> dict:
    """Save the correction as a shared document of the course (or a published
    one of the college), so the chatbot
    can answer every student from it. It is then managed like any other
    document. ``question`` is the staff member's wording, not the student's."""
    row, course = await _managed(session, current, institution_id, report_id)
    if row.correction is None:
        raise AuthError("Write a correction first", 409)
    question = " ".join(question.split())
    if not REASON_MIN <= len(question) <= QUESTION_MAX:
        raise AuthError(f"Write the question in {REASON_MIN} to {QUESTION_MAX} characters", 422)
    try:
        doc, _ = await syllabus_service.upload_syllabus(
            session, current, institution_id, row.course_id, filename=f"correction-{row.id}.txt",
            content=f"Question: {question}\n\nAnswer: {row.correction}\n".encode(), title=f"{TITLE}: {question}",
        )
    except AuthError as exc:
        if exc.message == syllabus_service.DUPLICATE_MSG:
            raise AuthError("This correction is already in the course material", 409) from exc
        if exc.message == syllabus_service.COLLEGE_DUPLICATE_MSG:
            raise AuthError("This correction is already in the college information", 409) from exc
        raise
    await syllabus_service.set_shared(
        session, current, institution_id, doc.id, shared=True, no_exam_questions=no_exam_questions
    )
    row.document_id = doc.id
    await session.flush()
    return staff_view(row, course and course.code, course and course.name)

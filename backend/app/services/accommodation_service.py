"""Per-student extra time (US-17, gap #7, 2026-12-22).

An accommodation gives one student `extra_percent` more time: for one exam, or
for every exam of the college (exam_id NULL); an exam-specific row wins. It is
applied when an attempt starts (an attempt already running keeps its deadline).
The extra minutes also extend that student's window past the exam's end time.
Only College Admins manage or see accommodations.
"""
from __future__ import annotations

import math

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Exam,
    InstitutionMembership,
    StudentAccommodation,
    User,
    UserStatus,
)
from app.services.auth_service import AuthError, record_audit
from app.services.cohort_service import _is_student


def extra_minutes(duration_minutes: int, percent: int) -> int:
    """Whole minutes added to a duration; rounded up so +25% of 10 min is 3."""
    return math.ceil(duration_minutes * percent / 100) if percent > 0 else 0


async def effective_percent(session: AsyncSession, exam: Exam, student_user_id: int) -> int:
    rows = (await session.scalars(
        select(StudentAccommodation).where(
            StudentAccommodation.institution_id == exam.institution_id,
            StudentAccommodation.student_user_id == student_user_id,
            (StudentAccommodation.exam_id == exam.id) | StudentAccommodation.exam_id.is_(None),
        )
    )).all()
    specific = next((r for r in rows if r.exam_id == exam.id), None)
    general = next((r for r in rows if r.exam_id is None), None)
    row = specific or general
    return row.extra_percent if row else 0


async def _out(session: AsyncSession, rows: list[StudentAccommodation]) -> list[dict]:
    if not rows:
        return []
    inst_id = rows[0].institution_id
    users = {u.id: u for u in (await session.scalars(
        select(User).where(User.id.in_({r.student_user_id for r in rows}))
    )).all()}
    rolls = dict((await session.execute(
        select(InstitutionMembership.user_id, InstitutionMembership.register_number).where(
            InstitutionMembership.institution_id == inst_id,
            InstitutionMembership.user_id.in_({r.student_user_id for r in rows}),
        )
    )).all())
    exam_ids = {r.exam_id for r in rows if r.exam_id}
    exams = {e.id: e for e in (await session.scalars(select(Exam).where(Exam.id.in_(exam_ids)))).all()} if exam_ids else {}
    out = []
    for r in rows:
        e = exams.get(r.exam_id) if r.exam_id else None
        out.append({
            "id": r.id,
            "student_user_id": r.student_user_id,
            "student_name": users[r.student_user_id].full_name if r.student_user_id in users else None,
            "roll_number": rolls.get(r.student_user_id),
            "exam_id": r.exam_id,
            "exam_title": e.title if e else None,
            "duration_minutes": e.duration_minutes if e else None,
            "extra_percent": r.extra_percent,
            "updated_at": r.updated_at,
        })
    return out


async def list_accommodations(
    session: AsyncSession, institution_id: int, *, student_user_id: int | None = None, exam_id: int | None = None
) -> list[dict]:
    stmt = select(StudentAccommodation).where(StudentAccommodation.institution_id == institution_id)
    if student_user_id is not None:
        stmt = stmt.where(StudentAccommodation.student_user_id == student_user_id)
    if exam_id is not None:
        # Rows that apply to this exam: its own and the all-exams ones.
        stmt = stmt.where((StudentAccommodation.exam_id == exam_id) | StudentAccommodation.exam_id.is_(None))
    rows = list((await session.scalars(
        stmt.order_by(StudentAccommodation.student_user_id, StudentAccommodation.exam_id.is_not(None),
                      StudentAccommodation.exam_id)
    )).all())
    return await _out(session, rows)


async def set_accommodation(session: AsyncSession, institution_id: int, actor_id: int, data) -> dict:
    member = await session.scalar(select(InstitutionMembership).where(
        InstitutionMembership.institution_id == institution_id,
        InstitutionMembership.user_id == data.student_user_id,
        InstitutionMembership.status == UserStatus.active.value,
    ))
    if member is None or not await _is_student(session, data.student_user_id, institution_id):
        raise AuthError("Choose an active student of this college", 422)
    if data.exam_id is not None:
        exam = await session.get(Exam, data.exam_id)
        if exam is None or exam.institution_id != institution_id:
            raise AuthError("Choose an exam of this college", 422)
    stmt = select(StudentAccommodation).where(
        StudentAccommodation.institution_id == institution_id,
        StudentAccommodation.student_user_id == data.student_user_id,
        StudentAccommodation.exam_id.is_(None) if data.exam_id is None
        else StudentAccommodation.exam_id == data.exam_id,
    )
    row = await session.scalar(stmt.with_for_update())
    previous = row.extra_percent if row else None
    if row is None:
        row = StudentAccommodation(
            institution_id=institution_id, student_user_id=data.student_user_id,
            exam_id=data.exam_id, extra_percent=data.extra_percent, created_by_user_id=actor_id,
        )
        session.add(row)
    else:
        row.extra_percent = data.extra_percent
    await session.flush()
    if previous != data.extra_percent:
        await record_audit(
            session, "accommodation.set", actor_user_id=actor_id, institution_id=institution_id,
            target=str(data.student_user_id),
            detail={"exam_id": data.exam_id, "previous_percent": previous, "extra_percent": data.extra_percent},
        )
    return (await _out(session, [row]))[0]


async def remove_accommodation(session: AsyncSession, institution_id: int, actor_id: int, accommodation_id: int) -> None:
    row = await session.get(StudentAccommodation, accommodation_id)
    if row is None or row.institution_id != institution_id:
        raise AuthError("Extra time not found", 404)
    await record_audit(
        session, "accommodation.removed", actor_user_id=actor_id, institution_id=institution_id,
        target=str(row.student_user_id), detail={"exam_id": row.exam_id, "previous_percent": row.extra_percent},
    )
    await session.delete(row)

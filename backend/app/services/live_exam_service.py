"""US-112: who is writing a live exam. Shows how many questions are answered,
never which answers. The exam screen reports every 30 seconds; only the time of
the latest report is kept (``attempt_signals``)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import Text, case, cast, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AttemptAnswer, AttemptSignal, AttemptStatus, ExamAttempt, ExamQuestion, InstitutionMembership, User,
)
from app.services import integrity_service, notification_service, scoring_service
from app.services.auth_service import AuthError

OFFLINE_AFTER = timedelta(seconds=90)
# Cleared answers, as they are stored.
_EMPTY = ('{"selected_option_ids": []}', '{"numerical_value": ""}', '{"text": ""}', "null", "{}")


def _aware(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt


async def record_signal(session: AsyncSession, student_id: int, attempt_id: int) -> None:
    status = await session.scalar(select(ExamAttempt.status).where(
        ExamAttempt.id == attempt_id, ExamAttempt.student_user_id == student_id))
    if status is None:
        raise AuthError("Attempt not found", 404)
    if status != AttemptStatus.in_progress.value:
        raise AuthError("Attempt is no longer open", 409)
    now = datetime.now(timezone.utc)
    done = await session.execute(update(AttemptSignal).where(AttemptSignal.attempt_id == attempt_id)
                                 .values(seen_at=now).execution_options(synchronize_session=False))
    if done.rowcount:
        return
    try:
        async with session.begin_nested():
            session.add(AttemptSignal(attempt_id=attempt_id, seen_at=now))
    except IntegrityError:
        pass  # another tab reported in the same moment


async def live_view(session: AsyncSession, institution_id: int, exam_id: int, *, admin: bool) -> dict:
    exam = await scoring_service._load_exam(session, institution_id, exam_id)
    now = datetime.now(timezone.utc)
    total = await session.scalar(select(func.count()).select_from(ExamQuestion).where(ExamQuestion.exam_id == exam_id))
    # The latest attempt of each student, without its large snapshot.
    attempts = {}
    for row in (await session.execute(
        select(ExamAttempt.id, ExamAttempt.student_user_id, ExamAttempt.status, ExamAttempt.started_at,
               ExamAttempt.deadline_at, ExamAttempt.submitted_at, AttemptSignal.seen_at,
               ExamAttempt.snapshot["extra_minutes"].as_integer().label("extra"))
        .outerjoin(AttemptSignal, AttemptSignal.attempt_id == ExamAttempt.id)
        .where(ExamAttempt.exam_id == exam_id).order_by(ExamAttempt.attempt_no)
    )).all():
        attempts[row.student_user_id] = row
    saved = {
        r.attempt_id: r for r in (await session.execute(
            select(AttemptAnswer.attempt_id, func.max(AttemptAnswer.updated_at).label("at"),
                   func.sum(case((cast(AttemptAnswer.answer, Text).in_(_EMPTY), 0), else_=1)).label("answered"))
            .join(ExamAttempt, ExamAttempt.id == AttemptAnswer.attempt_id)
            .where(ExamAttempt.exam_id == exam_id).group_by(AttemptAnswer.attempt_id)
        )).all()
    }
    left = await integrity_service.counts_for_exam(session, exam_id) if admin else {}
    student_ids = await notification_service.exam_student_ids(session, exam) | set(attempts)
    people = {uid: (name, roll) for uid, name, roll in (await session.execute(
        select(User.id, User.full_name, InstitutionMembership.register_number)
        .outerjoin(InstitutionMembership, (InstitutionMembership.user_id == User.id)
                   & (InstitutionMembership.institution_id == institution_id))
        .where(User.id.in_(student_ids))
    )).all()}

    rows = []
    for uid in student_ids:
        name, roll = people.get(uid, (None, None))
        row = {"student_user_id": uid, "name": name, "register_number": roll, "state": "not_started",
               "answered": 0, "seconds_left": None, "last_heard_at": None, "last_saved_at": None,
               "submitted_at": None}
        a = attempts.get(uid)
        if a is not None:
            work = saved.get(a.id)
            row["answered"] = int(work.answered or 0) if work else 0
            seconds = int((_aware(a.deadline_at) - now).total_seconds())
            if a.status != AttemptStatus.in_progress.value or seconds < 0:
                row["state"] = "submitted"
                row["submitted_at"] = _aware(a.submitted_at) or _aware(a.deadline_at)
            else:
                seen, saved_at = _aware(a.seen_at), _aware(work.at) if work else None
                row["seconds_left"], row["last_saved_at"] = seconds, saved_at
                row["state"] = "writing"
                if seen is not None:  # an older app reports nothing, so it is never "offline"
                    row["last_heard_at"] = max(seen, saved_at or seen)
                    if now - row["last_heard_at"] >= OFFLINE_AFTER:
                        row["state"] = "offline"
            if admin:
                row["extra_minutes"] = a.extra or 0
                row["left_exam"] = left.get(a.id, 0)
        rows.append(row)
    order = {"offline": 0, "writing": 1, "not_started": 2, "submitted": 3}
    rows.sort(key=lambda r: (order[r["state"]], (r["register_number"] or "~").lower(), r["student_user_id"]))
    counts = {state: sum(r["state"] == state for r in rows) for state in order}
    return {
        "exam_id": exam.id, "title": exam.title, "status": exam.status, "end_at": _aware(exam.end_at),
        "at": now, "total_questions": total, "admin": admin, "counts": counts, "rows": rows,
    }

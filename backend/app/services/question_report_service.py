"""US-129: a student reports a question that looks wrong; the course's staff deal with it.

Only a question whose answer this student may already look back at can be
reported: in a published result, a finished practice test, or once they have
answered it in a practice of their own. Never during an exam.

Staff never learn who sent a report: no endpoint returns ``user_id`` and the
audit log does not record that a report was made. Text is never logged. It is
not re-evaluation: no report changes a mark.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Course, Exam, ExamAttempt, GlobalAdoption, PracticeItem, PracticeSession, Question, QuestionReport,
    QuestionVersion, RoleName,
)
from app.schemas import CurrentUser
from app.services import exam_choice_service, library_service, outcome_service, practice_service, scoring_service
from app.services.attempt_service import _advisory_lock
from app.services.auth_service import AuthError, record_audit
from app.services.exam_service import is_practice
from app.services.question_service import load_questions, serialize, set_retired

REASONS = ("unclear", "no_answer", "many_answers", "broken", "other")
CORRECTED, RETIRED, NOTHING_WRONG = "corrected", "retired", "nothing_wrong"
DAILY_LIMIT = 10
TEXT_MIN, TEXT_MAX = 3, 500
MAX_LISTED = 100
KEEP_FOR = timedelta(days=180)
NOT_FOUND = "Question not found"
TOO_EARLY = "You can report a question once its results are out"
ALREADY = "You have already reported this question"


# --- The student --------------------------------------------------------------
def student_view(row: QuestionReport | None) -> dict | None:
    return row and {"reason": row.reason, "outcome": row.outcome, "reply": row.reply, "decided_at": row.decided_at}


async def with_reports(session: AsyncSession, user_id: int, institution_id: int, lines: list[dict]) -> list[dict]:
    """Adds this student's own report (or None) to questions they look back at."""
    asked = QuestionVersion.__table__.alias("asked")
    rows = await session.execute(
        select(asked.c.id, QuestionReport)
        .join(QuestionReport, QuestionReport.question_id == asked.c.question_id)
        .where(asked.c.id.in_([line["version_id"] for line in lines]), QuestionReport.user_id == user_id,
               QuestionReport.institution_id == institution_id)
    )
    found = dict(rows.all())
    return [line | {"report": student_view(found.get(line["version_id"]))} for line in lines]


async def _from_attempt(
    session: AsyncSession, current: CurrentUser, attempt_id: int, version_id: int
) -> tuple[int, int | None]:
    """College and course. The same rule as for opening the result."""
    attempt = await session.get(ExamAttempt, attempt_id)
    if attempt is None or attempt.student_user_id != current.id:
        raise AuthError(NOT_FOUND, 404)
    if version_id not in {q["version_id"] for q in (attempt.snapshot or {}).get("questions", [])}:
        raise AuthError(NOT_FOUND, 404)
    exam = await session.get(Exam, attempt.exam_id)
    await scoring_service.release_if_due(session, exam)
    if attempt.status not in scoring_service._DONE or not (is_practice(exam) or exam.results_published):
        raise AuthError(TOO_EARLY, 403)
    return attempt.institution_id, await exam_choice_service.exam_course_id(session, exam)


async def _from_practice(
    session: AsyncSession, current: CurrentUser, session_id: int, version_id: int
) -> tuple[int, int | None]:
    practice = await session.get(PracticeSession, session_id)
    if practice is None or practice.user_id != current.id:
        raise AuthError(NOT_FOUND, 404)
    item = await session.scalar(select(PracticeItem).where(
        PracticeItem.session_id == practice.id, PracticeItem.question_version_id == version_id).limit(1))
    if item is None:
        raise AuthError(NOT_FOUND, 404)
    if item.answered_at is None:
        raise AuthError("Answer the question first", 403)
    return practice.institution_id, practice.course_id


async def report(
    session: AsyncSession, current: CurrentUser, *, attempt_id: int | None, practice_id: int | None,
    version_id: int, reason: str, comment: str | None,
) -> dict:
    comment = " ".join((comment or "").split()) or None
    if comment is None and reason == "other" or comment is not None and not TEXT_MIN <= len(comment) <= TEXT_MAX:
        raise AuthError(f"Say what is wrong, in {TEXT_MIN} to {TEXT_MAX} characters", 422)
    if attempt_id is not None:
        institution_id, course_id = await _from_attempt(session, current, attempt_id, version_id)
    else:
        institution_id, course_id = await _from_practice(session, current, practice_id, version_id)
    practice_service.check_student(current, institution_id)
    version = await session.get(QuestionVersion, version_id)
    await _advisory_lock(session, 7003, current.id)
    mine = select(func.count(QuestionReport.id)).where(QuestionReport.user_id == current.id)
    if await session.scalar(mine.where(QuestionReport.question_id == version.question_id,
                                       QuestionReport.institution_id == institution_id)):
        raise AuthError(ALREADY, 409)
    today = await practice_service.midnight(session, institution_id)
    if await session.scalar(mine.where(QuestionReport.created_at >= today)) >= DAILY_LIMIT:
        raise AuthError(f"You can report {DAILY_LIMIT} questions a day. Try again tomorrow.", 429)
    row = QuestionReport(
        institution_id=institution_id, user_id=current.id, question_id=version.question_id,
        question_version_id=version.id, course_id=version.course_id or course_id, reason=reason, comment=comment,
        created_at=datetime.now(timezone.utc),
    )
    session.add(row)
    await session.flush()
    return student_view(row)


# --- The course's staff -------------------------------------------------------
def _mine(current: CurrentUser, institution_id: int):
    return outcome_service.managed_filter(
        current, institution_id, QuestionReport.institution_id, QuestionReport.course_id)


async def list_reports(session: AsyncSession, current: CurrentUser, institution_id: int, *, decided: bool) -> dict:
    """Each reported question once, those with most reports first (or the
    latest decisions first), with its answer. Never who reported it."""
    mine = _mine(current, institution_id)
    waiting = QuestionReport.decided_at.is_(None)
    groups = (await session.execute(
        select(QuestionReport.question_id, QuestionReport.decided_at)
        .where(mine, ~waiting if decided else waiting)
        .group_by(QuestionReport.question_id, QuestionReport.decided_at)
        .order_by(*([QuestionReport.decided_at.desc()] if decided else [func.count(QuestionReport.id).desc()]),
                  QuestionReport.question_id)
        .limit(MAX_LISTED)
    )).all()
    rows: dict[tuple, list[QuestionReport]] = {tuple(g): [] for g in groups}
    ids = {g.question_id for g in groups}
    for r in await session.scalars(
        select(QuestionReport).where(mine, ~waiting if decided else waiting, QuestionReport.question_id.in_(ids))
        .order_by(QuestionReport.id)
    ):
        if (r.question_id, r.decided_at) in rows:
            rows[(r.question_id, r.decided_at)].append(r)

    questions = {q.id: q for q in await session.scalars(select(Question).where(Question.id.in_(ids)))}
    newest: dict[int, QuestionVersion] = {}
    for v in await session.scalars(
        select(QuestionVersion).where(QuestionVersion.question_id.in_(ids)).order_by(QuestionVersion.version_no)
    ):
        newest[v.question_id] = v
    reported = {key: max(r.question_version_id for r in found) for key, found in rows.items()}
    loaded = await load_questions(session, reported.values())
    courses = {c.id: c for c in await session.scalars(
        select(Course).where(Course.id.in_({r.course_id for found in rows.values() for r in found})))}
    admin = current.is_super_admin or RoleName.institution_admin.value in current.roles
    out = []
    for key, found in rows.items():
        question, version = questions[key[0]], loaded[reported[key]].version
        last, course = found[-1], courses.get(found[-1].course_id)
        latest = newest[question.id]
        reasons = Counter(r.reason for r in found)
        out.append({
            "question_id": question.id,
            "question": serialize(version, loaded[version.id].options, include_keys=True),
            "course_id": course and course.id, "course_code": course and course.code,
            "course_name": course and course.name,
            "reports": len(found),
            "reasons": [{"reason": r, "count": reasons[r]} for r in REASONS if reasons[r]],
            "comments": [r.comment for r in found if r.comment],
            "last_reported_at": last.created_at,
            # A question of the shared library belongs to no college.
            "shared": question.institution_id != institution_id,
            "retired": question.withdrawn,
            "can_retire": admin or question.withdrawn or question.institution_id != institution_id,
            "new_version": None if latest.version_no <= version.version_no or question.institution_id != institution_id
            else {"version_no": latest.version_no, "status": latest.status},
            "outcome": last.outcome, "reply": last.reply, "decided_at": last.decided_at,
        })
    return {
        "waiting": await session.scalar(
            select(func.count(QuestionReport.question_id.distinct())).where(mine, waiting)),
        "questions": out,
    }


async def decide(
    session: AsyncSession, current: CurrentUser, institution_id: int, question_id: int, *, outcome: str, reply: str,
) -> int:
    """Answers all open reports of a question; the students see ``reply``."""
    reply = " ".join(reply.split())
    if not TEXT_MIN <= len(reply) <= TEXT_MAX:
        raise AuthError(f"Write a reply of {TEXT_MIN} to {TEXT_MAX} characters", 422)
    rows = list(await session.scalars(
        select(QuestionReport).where(_mine(current, institution_id), QuestionReport.question_id == question_id)
        .order_by(QuestionReport.id).with_for_update().execution_options(populate_existing=True)
    ))
    if not rows:
        raise AuthError("Report not found", 404)
    rows = [r for r in rows if r.decided_at is None]
    if not rows:
        raise AuthError("These reports have already been answered", 409)
    question = await session.get(Question, question_id)
    own = question.institution_id == institution_id
    if outcome == CORRECTED:
        await _check_corrected(session, question_id, own, max(r.question_version_id for r in rows))
    elif outcome == RETIRED:
        await _retire(session, current, institution_id, question, own)
    now = datetime.now(timezone.utc)
    for r in rows:
        r.outcome, r.reply, r.decided_at, r.decided_by_user_id = outcome, reply, now, current.id
    await record_audit(
        session, "question.reports_answered", actor_user_id=current.id, institution_id=institution_id,
        target=str(question_id), detail={"outcome": outcome, "reports": len(rows)},
    )
    await session.flush()
    return len(rows)


async def _check_corrected(session: AsyncSession, question_id: int, own: bool, reported_version_id: int) -> None:
    if not own:
        raise AuthError("A question of the shared library cannot be corrected here. You can stop using it.", 409)
    newer = await session.scalar(select(QuestionVersion.id).where(
        QuestionVersion.question_id == question_id, QuestionVersion.version_no > select(QuestionVersion.version_no)
        .where(QuestionVersion.id == reported_version_id).scalar_subquery()).limit(1))
    if newer is None:
        raise AuthError("Edit the question first. The new version then needs approval, as always.", 409)


async def _retire(
    session: AsyncSession, current: CurrentUser, institution_id: int, question: Question, own: bool
) -> None:
    if not own:  # "Retired" for a shared question: this college stops using it.
        for version_id in (await session.scalars(
            select(GlobalAdoption.question_version_id)
            .join(QuestionVersion, QuestionVersion.id == GlobalAdoption.question_version_id)
            .where(GlobalAdoption.institution_id == institution_id, QuestionVersion.question_id == question.id)
        )).all():
            await library_service.unadopt(session, institution_id, current.id, version_id)
    elif not question.withdrawn:
        if not (current.is_super_admin or RoleName.institution_admin.value in current.roles):
            raise AuthError("Only a College Admin can retire a question. Ask them first.", 403)
        await set_retired(session, institution_id, question.id, current.id, True)


# --- Clearing up ----------------------------------------------------------------
async def sweep(maker, now: datetime) -> None:
    async with maker() as session:
        await session.execute(delete(QuestionReport).where(QuestionReport.created_at < now - KEEP_FOR)
                              .execution_options(synchronize_session=False))
        await session.commit()

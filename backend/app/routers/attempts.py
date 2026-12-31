"""Phase 7 endpoints: student exam delivery and reliable attempts."""
from __future__ import annotations

from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_session
from app.dependencies import get_current_user
from app.models import (
    AttemptScore, Course, CourseOffering, Exam, ExamAttempt, ExamStatus,
    Institution, InstitutionMembership, Role, RoleName, UserRole, UserStatus,
)
from app.schemas import CurrentUser
from app.net import client_ip
from app.schemas_attempts import AnswerIn, AnswerSaved, IntegrityEventsIn
from app.services import attempt_service, exam_calendar, integrity_service, live_exam_service, mark_suggestion_service, scoring_service
from app.services.auth_service import AuthError
from app.services.exam_audience import student_exam_filter
from app.services.exam_choice_service import exam_course_id
from app.services.exam_service import is_practice

router = APIRouter(tags=["attempts"])


def _err(exc: AuthError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.message)


def _require_student(current: CurrentUser) -> None:
    if "student" not in current.roles:
        raise HTTPException(status_code=403, detail="Student access required")


@router.post("/exams/{exam_id}/attempts/start")
async def start_attempt(
    exam_id: int,
    request: Request,
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    _require_student(current)
    try:
        attempt = await attempt_service.start_or_resume(session, current, exam_id)
    except AuthError as exc:
        raise _err(exc)
    if attempt.status == "in_progress":
        # US-18: where the attempt was started or resumed from (College Admins only see it).
        await integrity_service.record_device(session, attempt, client_ip(request), request.headers.get("user-agent"))
    out = await attempt_service.build_output(session, attempt)
    await session.commit()
    return out


@router.get("/attempts/{attempt_id}")
async def get_attempt(
    attempt_id: int,
    request: Request,
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    _require_student(current)
    try:
        attempt = await attempt_service.get_view(session, current, attempt_id)
    except AuthError as exc:
        raise _err(exc)
    if attempt.status == "in_progress":
        # The app resumes with this request, never with a start (US-77).
        await integrity_service.record_device(session, attempt, client_ip(request), request.headers.get("user-agent"))
    out = await attempt_service.build_output(session, attempt)
    await session.commit()  # persist any auto-finalize on expiry
    return out


@router.put("/attempts/{attempt_id}/answers/{question_version_id}", response_model=AnswerSaved)
async def save_answer(
    attempt_id: int,
    question_version_id: int,
    payload: AnswerIn,
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> AnswerSaved:
    _require_student(current)
    try:
        row = await attempt_service.save_answer(
            session, current, attempt_id, question_version_id, payload
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return AnswerSaved(
        question_version_id=question_version_id, answer_version=row.answer_version
    )


@router.post("/attempts/{attempt_id}/integrity-events")
async def report_integrity_events(
    attempt_id: int,
    payload: IntegrityEventsIn,
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """US-18: the browser reports periods when the student left the exam tab."""
    _require_student(current)
    try:
        added = await integrity_service.record_client_events(session, current.id, attempt_id, payload.events)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return {"accepted": added}


@router.post("/attempts/{attempt_id}/signal", status_code=204)
async def attempt_signal(
    attempt_id: int,
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    """US-112: the exam screen is still connected (sent every 30 seconds)."""
    _require_student(current)
    try:
        await live_exam_service.record_signal(session, current.id, attempt_id)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()


@router.post("/attempts/{attempt_id}/submit")
async def submit_attempt(
    attempt_id: int,
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    _require_student(current)
    try:
        attempt = await attempt_service.submit(session, current, attempt_id)
    except AuthError as exc:
        raise _err(exc)
    out = await attempt_service.build_output(session, attempt)
    await session.commit()
    return out


async def _by_id(session: AsyncSession, model, ids: set) -> dict:
    rows = await session.scalars(select(model).where(model.id.in_(ids - {None})))
    return {row.id: row for row in rows}


@router.get("/student/exams/{exam_id}/calendar.ics")
async def exam_calendar_entry(
    exam_id: int,
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """US-128: a coming exam of this student for their own calendar app."""
    exam = await session.scalar(select(Exam).where(
        Exam.id == exam_id, Exam.status.in_([ExamStatus.scheduled.value, ExamStatus.live.value]),
        Exam.start_at.is_not(None), Exam.end_at.is_not(None), student_exam_filter(current.id),
    ))
    if exam is None or RoleName.student.value not in current.roles_by_institution.get(exam.institution_id, []):
        raise HTTPException(status_code=404, detail="Exam not found")
    course = await session.get(Course, await exam_course_id(session, exam) or 0)
    text = exam_calendar.entry(
        exam_id=exam.id, title=exam.title, course=course and f"{course.code} {course.name}",
        start=exam.start_at, end=exam.end_at, url=f"{get_settings().app_public_url.rstrip('/')}/student",
    )
    return Response(text, media_type="text/calendar; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="exam-{exam.id}.ics"', "Cache-Control": "private, no-store"})


@router.get("/student/exams")
async def list_student_exams(
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """List only exams belonging to institutions where the caller is an active student."""
    student_role_rows = await session.execute(
        select(UserRole.institution_id)
        .join(Role, Role.id == UserRole.role_id)
        .where(
            UserRole.user_id == current.id,
            Role.name == RoleName.student.value,
            UserRole.institution_id.is_not(None),
        )
    )
    student_institution_ids = {row[0] for row in student_role_rows.all()}
    if not student_institution_ids:
        raise HTTPException(status_code=403, detail="Student access required")

    membership_rows = await session.execute(
        select(InstitutionMembership.institution_id).where(
            InstitutionMembership.user_id == current.id,
            InstitutionMembership.institution_id.in_(student_institution_ids),
            InstitutionMembership.status == UserStatus.active.value,
        )
    )
    institution_ids = {row[0] for row in membership_rows.all()}
    if not institution_ids:
        return []

    exam_rows = await session.execute(
        select(Exam)
        .where(
            Exam.institution_id.in_(institution_ids),
            Exam.status.in_([
                ExamStatus.scheduled.value,
                ExamStatus.live.value,
                ExamStatus.closed.value,
                ExamStatus.results_pending.value,
                ExamStatus.published.value,
                ExamStatus.archived.value,
            ]),
            student_exam_filter(current.id),
        )
        .order_by(Exam.start_at.desc(), Exam.id.desc())
    )
    exams = list(exam_rows.scalars().all())
    now = datetime.now(timezone.utc)
    # Show the clock-derived status (live/closed) even if nobody on the staff
    # side has opened the exam since its window started or ended. "after close"
    # exams also publish their results here (US-01). In one order everywhere,
    # because each may lock its exam.
    for exam in sorted(exams, key=lambda e: e.id):
        await scoring_service.release_if_due(session, exam, now)

    attempts_by_exam: dict[int, list[ExamAttempt]] = {}
    for attempt in await session.scalars(
        select(ExamAttempt)
        .where(ExamAttempt.exam_id.in_([e.id for e in exams]), ExamAttempt.student_user_id == current.id)
        .order_by(ExamAttempt.attempt_no)
    ):
        attempts_by_exam.setdefault(attempt.exam_id, []).append(attempt)
    for exam in exams:
        if is_practice(exam):
            await scoring_service.score_practice_attempts(session, exam, attempts_by_exam.get(exam.id, []))
    # Released results only (US-52 dashboard); per-question detail stays on the
    # result page. A practice attempt's own score is the student's as soon as
    # it is done (US-106).
    scores = {
        sc.attempt_id: sc for sc in await session.scalars(select(AttemptScore).where(
            AttemptScore.attempt_id.in_([
                a.id for e in exams if e.results_published or is_practice(e)
                for a in attempts_by_exam.get(e.id, [])
            ])
        ))
    }
    institutions = await _by_id(session, Institution, {e.institution_id for e in exams})
    # US-52: the dashboard groups exams by course.
    offerings = await _by_id(session, CourseOffering, {e.course_offering_id for e in exams})
    courses = await _by_id(
        session, Course, {o.course_id for o in offerings.values()} | {e.course_id for e in exams}
    )
    written = await mark_suggestion_service.with_written(
        session, [e.id for e in exams if institutions[e.institution_id].ai_marking_enabled]
    )

    output = []
    for exam in exams:
        attempts = attempts_by_exam.get(exam.id, [])
        practice = is_practice(exam)
        institution = institutions[exam.institution_id]
        offering = offerings.get(exam.course_offering_id)
        course = courses.get((offering.course_id if offering else None) or exam.course_id)
        output.append({
            "id": exam.id,
            "institution_id": exam.institution_id,
            "institution_name": institution.name,
            "title": exam.title,
            "course_code": course.code if course else None,
            "course_name": course.name if course else None,
            "offering_name": offering.name if offering else None,
            "exam_type": exam.exam_type,
            # US-130: what a skill test is about, and what is needed to pass.
            "skill_name": exam.skill_name,
            "pass_percent": exam.pass_percent,
            "status": exam.status,
            "start_at": exam.start_at,
            "end_at": exam.end_at,
            # US-128: the zone the college planned it in.
            "time_zone": exam.timezone,
            "duration_minutes": exam.duration_minutes,
            "attempt_limit": exam.attempt_limit,
            "results_published": exam.results_published,
            "practice": practice,
            # US-113: told before the exam starts.
            "ai_marking": exam.id in written and not practice,
            # Why Start is not offered while the exam is still open.
            "entry_closed": attempt_service.entry_closed(exam, now),
            "can_start": attempt_service.can_start(exam, now, len(attempts)),
            "attempts": [{
                "id": attempt.id,
                "attempt_no": attempt.attempt_no,
                "status": attempt.status,
                "started_at": attempt.started_at,
                "submitted_at": attempt.submitted_at,
                "awarded_marks": scores[attempt.id].awarded_marks if attempt.id in scores else None,
                "total_marks": scores[attempt.id].total_marks if attempt.id in scores else None,
            } for attempt in attempts],
        })
    await session.commit()  # persist clock-driven status and any auto-release
    return output

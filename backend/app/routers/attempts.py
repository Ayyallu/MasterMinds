"""Phase 7 endpoints: student exam delivery and reliable attempts."""
from __future__ import annotations

from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.dependencies import get_current_user
from app.models import (
    AttemptScore, Course, CourseOffering, Exam, ExamAttempt, ExamStatus,
    Institution, InstitutionMembership, Role, RoleName, UserRole, UserStatus,
)
from app.schemas import CurrentUser
from app.net import client_ip
from app.schemas_attempts import AnswerIn, AnswerSaved, IntegrityEventsIn
from app.services import attempt_service, integrity_service, live_exam_service, mark_suggestion_service, scoring_service
from app.services.auth_service import AuthError
from app.services.exam_audience import student_can_take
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
        )
        .order_by(Exam.start_at.desc(), Exam.id.desc())
    )
    exams = list(exam_rows.scalars().all())
    output = []
    now = datetime.now(timezone.utc)
    for exam in exams:
        # Show the clock-derived status (live/closed) even if nobody on the
        # staff side has opened the exam since its window started or ended.
        # "after close" exams also publish their results here (US-01).
        await scoring_service.release_if_due(session, exam, now)
        if not await student_can_take(session, exam, current.id):
            continue

        attempts_result = await session.execute(
            select(ExamAttempt)
            .where(
                ExamAttempt.exam_id == exam.id,
                ExamAttempt.student_user_id == current.id,
            )
            .order_by(ExamAttempt.attempt_no)
        )
        attempts = list(attempts_result.scalars().all())
        practice = is_practice(exam)
        if practice:
            await scoring_service.score_practice_attempts(session, exam, attempts)
        scores: dict[int, AttemptScore] = {}
        # A practice attempt's own score is the student's as soon as it is done (US-106).
        if (exam.results_published or practice) and attempts:
            # Released results only (US-52 dashboard); per-question detail stays on the result page.
            score_rows = await session.execute(
                select(AttemptScore).where(AttemptScore.attempt_id.in_([a.id for a in attempts]))
            )
            scores = {sc.attempt_id: sc for sc in score_rows.scalars().all()}
        institution = await session.get(Institution, exam.institution_id)
        # US-52: the dashboard groups exams by course.
        offering = await session.get(CourseOffering, exam.course_offering_id) if exam.course_offering_id else None
        course_id = (offering.course_id if offering else None) or exam.course_id
        course = await session.get(Course, course_id) if course_id else None
        output.append({
            "id": exam.id,
            "institution_id": exam.institution_id,
            "institution_name": institution.name if institution else "Institution",
            "title": exam.title,
            "course_code": course.code if course else None,
            "course_name": course.name if course else None,
            "offering_name": offering.name if offering else None,
            "exam_type": exam.exam_type,
            "status": exam.status,
            "start_at": exam.start_at,
            "end_at": exam.end_at,
            "duration_minutes": exam.duration_minutes,
            "attempt_limit": exam.attempt_limit,
            "results_published": exam.results_published,
            "practice": practice,
            # US-113: told before the exam starts.
            "ai_marking": bool(
                institution is not None and institution.ai_marking_enabled and not practice
                and await mark_suggestion_service.has_written(session, exam.id)
            ),
            "can_start": (
                exam.status in (ExamStatus.scheduled.value, ExamStatus.live.value)
                and (exam.start_at is None or ((exam.start_at if exam.start_at.tzinfo else exam.start_at.replace(tzinfo=timezone.utc)) <= now))
                and (exam.end_at is None or ((exam.end_at if exam.end_at.tzinfo else exam.end_at.replace(tzinfo=timezone.utc)) >= now))
                and (practice or len(attempts) < exam.attempt_limit)
            ),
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

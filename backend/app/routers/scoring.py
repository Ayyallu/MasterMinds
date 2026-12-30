"""Phase 8 endpoints: scoring, result release, corrections and reporting."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.net import client_ip
from app.dependencies import (
    get_current_user,
    require_institution_admin,
    require_institution_staff,
    require_super_admin,
)
from app.models import Department, Exam, ExamAttempt, RoleName
from app.services.exam_audience import faculty_teaches
from app.schemas import CurrentUser
from app.schemas_scoring import CorrectionIn, MarkIn
from app.routers.ai import _choose_provider, _rate_check
from app.services import (
    ai_job_service, exam_service, integrity_service, item_analysis_service, live_exam_service,
    mark_suggestion_service, marking_service, scoring_service,
)
from app.services.auth_service import AuthError, record_audit

router = APIRouter(prefix="/institutions/{institution_id}", tags=["scoring"])


def _err(exc: AuthError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.message)


@router.post("/exams/{exam_id}/score")
async def score_exam(
    institution_id: int,
    exam_id: int,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    try:
        result = await scoring_service.score_exam(
            session, institution_id, exam_id, current.id
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return result


@router.post("/exams/{exam_id}/publish-results")
async def publish_results(
    institution_id: int,
    exam_id: int,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    try:
        exam = await scoring_service.publish_results(
            session, institution_id, exam_id, current.id
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return {"exam_id": exam.id, "results_published": exam.results_published}


@router.post("/attempts/{attempt_id}/correct")
async def correct_score(
    institution_id: int,
    attempt_id: int,
    payload: CorrectionIn,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    try:
        score = await scoring_service.correct_score(
            session, institution_id, attempt_id, current.id,
            payload.awarded_marks, payload.reason,
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return {"attempt_id": attempt_id, "awarded_marks": score.awarded_marks,
            "score_version": score.score_version}


@router.get("/attempts/{attempt_id}/score-history")
async def attempt_score_history(
    institution_id: int,
    attempt_id: int,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    try:
        history = await scoring_service.score_history(session, institution_id, attempt_id)
        await _teacher_report_scope(session, current, institution_id, history["exam_id"])
    except AuthError as exc:
        raise _err(exc)
    return history


async def _teacher_report_scope(
    session: AsyncSession, current: CurrentUser, institution_id: int, exam_id: int
) -> None:
    """Faculty may only report on exams of course offerings they teach; an HoD
    also on exams of the departments they head (owner decision 2026-12-22)."""
    if current.is_super_admin or RoleName.institution_admin.value in current.roles:
        return
    exam = await session.get(Exam, exam_id)
    if exam is None or exam.institution_id != institution_id:
        raise AuthError("Exam not found", 404)
    if current.hod_department_ids:
        dept_id = await exam_service.exam_department_id(session, exam)
        if dept_id is not None and dept_id in current.hod_department_ids:
            dept = await session.get(Department, dept_id)
            if dept is not None and dept.institution_id == institution_id:
                return
    if not await faculty_teaches(
        session, institution_id, current.id, exam.course_offering_id, exam.class_group_id
    ):
        raise AuthError("Not authorized for this exam's report", 403)


@router.get("/exams/{exam_id}/report")
async def exam_report(
    institution_id: int,
    exam_id: int,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    try:
        await _teacher_report_scope(session, current, institution_id, exam_id)
        report = await scoring_service.exam_report(session, institution_id, exam_id)
    except AuthError as exc:
        raise _err(exc)
    if current.is_super_admin or RoleName.institution_admin.value in current.roles:
        # US-18: integrity signal counts, for College Admins only.
        counts = await integrity_service.counts_for_exam(session, exam_id)
        for row in report["rows"]:
            row["integrity_events"] = counts.get(row["attempt_id"], 0)
        report["integrity_visible"] = True
    await session.commit()  # persist clock-driven status and any auto-release
    return report


@router.get("/exams/{exam_id}/marking")
async def marking_queue(
    institution_id: int,
    exam_id: int,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    """US-11: short-answer and essay answers to mark (staff with report access)."""
    try:
        await _teacher_report_scope(session, current, institution_id, exam_id)
        queue = await marking_service.marking_queue(session, institution_id, exam_id)
        await mark_suggestion_service.add_to_queue(session, institution_id, exam_id, queue)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()  # persist clock-driven status
    return queue


@router.post("/exams/{exam_id}/marking/{version_id}/suggestions", status_code=202)
async def suggest_marks(
    institution_id: int,
    exam_id: int,
    version_id: int,
    background: BackgroundTasks,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    """US-113: AI suggestions for the unmarked answers to one question. They
    appear in the marking queue; a person still gives every mark."""
    try:
        await _teacher_report_scope(session, current, institution_id, exam_id)
        await _rate_check(current.id)
        provider = await _choose_provider(session, institution_id)
        job, answer_ids = await mark_suggestion_service.start(
            session, institution_id, exam_id, version_id, current.id, provider
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    background.add_task(
        mark_suggestion_service.suggest, ai_job_service.maker_of(session), provider, job.id, answer_ids
    )
    return {"answers": len(answer_ids)}


class AiMarkingIn(BaseModel):
    enabled: bool


@router.get("/ai-marking")
async def ai_marking_settings(
    institution_id: int,
    _: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    return await mark_suggestion_service.settings(session, institution_id)


@router.put("/ai-marking")
async def set_ai_marking(
    institution_id: int,
    payload: AiMarkingIn,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    out = await mark_suggestion_service.set_enabled(session, institution_id, current.id, payload.enabled)
    await session.commit()
    return out


@router.get("/exams/{exam_id}/live")
async def live_exam(
    institution_id: int,
    exam_id: int,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    """US-112: who is writing. Same staff as the report; others get 404."""
    try:
        await _teacher_report_scope(session, current, institution_id, exam_id)
        admin = current.is_super_admin or RoleName.institution_admin.value in current.roles
        view = await live_exam_service.live_view(session, institution_id, exam_id, admin=admin)
    except AuthError as exc:
        raise HTTPException(status_code=404, detail="Exam not found") if exc.status_code == 403 else _err(exc)
    await session.commit()  # persist clock-driven status
    return view


@router.put("/attempts/{attempt_id}/marks/{version_id}")
async def mark_answer(
    institution_id: int,
    attempt_id: int,
    version_id: int,
    payload: MarkIn,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    """US-11: give marks and an optional comment for one written answer."""
    try:
        attempt = await session.get(ExamAttempt, attempt_id)
        if attempt is None or attempt.institution_id != institution_id:
            raise AuthError("Attempt not found", 404)
        await _teacher_report_scope(session, current, institution_id, attempt.exam_id)
        result = await marking_service.mark_answer(
            session, institution_id, attempt_id, version_id, current.id,
            payload.marks, payload.comment,
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return result


@router.get("/attempts/{attempt_id}/integrity")
async def attempt_integrity(
    institution_id: int,
    attempt_id: int,
    _: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    """US-18: timeline of integrity signals for one attempt (College Admin only)."""
    try:
        return await integrity_service.timeline(session, institution_id, attempt_id)
    except AuthError as exc:
        raise _err(exc)


async def _analysis(session, current, institution_id: int, exam_id: int, target: int) -> dict:
    await _teacher_report_scope(session, current, institution_id, exam_id)
    exam = await scoring_service._load_exam(session, institution_id, exam_id)  # syncs clock status
    return await item_analysis_service.exam_analysis(session, institution_id, exam, target)


@router.get("/exams/{exam_id}/analysis")
async def exam_analysis(
    institution_id: int,
    exam_id: int,
    target: int = Query(default=60, ge=1, le=100),
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    """Gap #4: item analysis and CO / Bloom's attainment (staff with report access)."""
    try:
        report = await _analysis(session, current, institution_id, exam_id, target)
    except AuthError as exc:
        await session.commit()
        raise _err(exc)
    await session.commit()
    return report


@router.get("/exams/{exam_id}/analysis.csv", response_class=PlainTextResponse)
async def exam_analysis_csv(
    institution_id: int,
    exam_id: int,
    target: int = Query(default=60, ge=1, le=100),
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    try:
        report = await _analysis(session, current, institution_id, exam_id, target)
    except AuthError as exc:
        await session.commit()
        raise _err(exc)
    await session.commit()
    return PlainTextResponse(item_analysis_service.analysis_to_csv(report), media_type="text/csv")


@router.get("/exams/{exam_id}/report.csv", response_class=PlainTextResponse)
async def exam_report_csv(
    institution_id: int,
    exam_id: int,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    try:
        await _teacher_report_scope(session, current, institution_id, exam_id)
        report = await scoring_service.exam_report(session, institution_id, exam_id)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return PlainTextResponse(
        scoring_service.report_to_csv(report), media_type="text/csv"
    )


@router.get("/reports/enrollment")
async def enrollment_report(
    institution_id: int,
    census_date: date = Query(...),
    _: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    return await scoring_service.enrollment_census(session, institution_id, census_date)


# --- Student result ---
student_router = APIRouter(tags=["results"])


@student_router.get("/attempts/{attempt_id}/result")
async def my_result(
    attempt_id: int,
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    if RoleName.student.value not in current.roles:
        raise HTTPException(status_code=403, detail="Student access required")
    try:
        result = await scoring_service.student_result(session, current.id, attempt_id)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()  # an "after close" exam may have just been released
    return result


# --- Super Admin platform report (audited cross-tenant) ---
platform_router = APIRouter(prefix="/admin", tags=["platform-reports"])


@platform_router.get("/institutions/{institution_id}/exams/{exam_id}/report")
async def platform_exam_report(
    institution_id: int,
    exam_id: int,
    request: Request,
    current: CurrentUser = Depends(require_super_admin()),
    session: AsyncSession = Depends(get_session),
):
    try:
        report = await scoring_service.exam_report(session, institution_id, exam_id)
    except AuthError as exc:
        raise _err(exc)
    await record_audit(
        session, "platform.exam_report_accessed", actor_user_id=current.id,
        institution_id=institution_id, target=str(exam_id),
        ip=client_ip(request),
    )
    await session.commit()
    return report

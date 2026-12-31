"""Phase 6 endpoints: exam authoring, blueprint, approval and scheduling."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.dependencies import require_exam_approver, require_institution_admin, require_institution_staff
from app.models import Exam, ExamStatus
from app.paging import PAGE_SIZE
from app.schemas import CurrentUser
from app.schemas_exams import CancelIn, ChoiceSearch, ExamCreate, ExamOut, ExamPage, RejectIn, ScheduleIn
from app.services import exam_choice_service, exam_service, notification_service
from app.services.auth_service import AuthError

router = APIRouter(prefix="/institutions/{institution_id}/exams", tags=["exams"])


def _out(
    exam: Exam, class_group_name: str | None = None, offering_name: str | None = None,
    department_id: int | None = None,
) -> ExamOut:
    return ExamOut(
        department_id=department_id,
        class_group_id=exam.class_group_id,
        class_group_name=class_group_name,
        course_offering_id=exam.course_offering_id,
        offering_name=offering_name,
        exam_type=exam.exam_type,
        weightage=float(exam.weightage) if exam.weightage is not None else None,
        original_exam_id=exam.original_exam_id,
        skill_name=exam.skill_name,
        pass_percent=exam.pass_percent,
        pass_mark=float(exam.pass_mark) if exam.pass_mark is not None else None,
        total_marks=(exam.frozen_snapshot or {}).get("total_marks") if exam.frozen else None,
        results_published=exam.results_published,
        negative_marking=exam.negative_marking,
        distribution=list(exam.distribution or []),
        chosen_question_ids=list(exam.chosen_question_ids or []),
        id=exam.id,
        title=exam.title,
        status=exam.status,
        num_questions=exam.num_questions,
        duration_minutes=exam.duration_minutes,
        attempt_limit=exam.attempt_limit,
        late_entry_minutes=exam.late_entry_minutes or 0,
        rejection_reason=exam.rejection_reason,
        rejected_at=exam.rejected_at,
        randomize=exam.randomize,
        result_release_rule=exam.result_release_rule,
        frozen=exam.frozen,
        start_at=exam.start_at,
        end_at=exam.end_at,
        timezone=exam.timezone,
    )


async def _one(session: AsyncSession, exam: Exam) -> ExamOut:
    cg_name, off_name = await exam_service.target_names(session, exam)
    out = _out(exam, cg_name, off_name, await exam_service.exam_department_id(session, exam))
    if exam.original_exam_id is not None:
        # US-108: which exam it supplements and how many students it reaches now.
        original = await session.get(Exam, exam.original_exam_id)
        out.original_exam_title = original.title if original else None
        out.audience_count = len(await notification_service.exam_student_ids(session, exam))
    return out


def _err(exc: AuthError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.message)


async def _check_hod(
    session: AsyncSession, institution_id: int, exam_id: int, current: CurrentUser, action: str
) -> None:
    """College Admins pass; an HoD only for their department. A refusal is
    committed (so the audit entry survives) before the 403."""
    if exam_service._is_admin(current):
        return
    try:
        allowed = await exam_service.hod_may_decide(session, institution_id, exam_id, current, action)
    except AuthError as exc:
        raise _err(exc)
    if not allowed:
        await session.commit()
        raise HTTPException(status_code=403, detail=exam_service.HOD_OUTSIDE_DEPARTMENT)


@router.get("", response_model=ExamPage | list[ExamOut])
async def list_exams(
    institution_id: int,
    q: str | None = Query(None, max_length=100),
    exam_status: ExamStatus | None = Query(None, alias="status"),
    archived: bool = True,
    course_offering_id: int | None = None,
    page: int | None = Query(None, ge=1, le=100_000),
    page_size: int = Query(PAGE_SIZE, ge=1),
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
) -> ExamPage | list[ExamOut]:
    """With ``page``: one page and the total (US-24); without it, for older
    apps, a list of the newest 200."""
    rows, pages = await exam_service.list_exams(
        session, institution_id, current, q=q, status=exam_status.value if exam_status else None,
        archived=archived, course_offering_id=course_offering_id, page=page, page_size=page_size,
    )
    await session.commit()  # persist any clock-driven status changes
    originals = {r.exam.original_exam_id for r in rows} - {None}
    titles = dict((await session.execute(
        select(Exam.id, Exam.title).where(Exam.id.in_(originals))
    )).all()) if originals else {}
    out = []
    for exam, cg, off, department_id in rows:
        item = _out(exam, cg, off, department_id)
        item.original_exam_title = titles.get(exam.original_exam_id)
        out.append(item)
    return out if pages is None else ExamPage(items=out, **pages)


@router.get("/topics")
async def topics(
    institution_id: int,
    course_offering_id: int,
    practice: bool = False,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
) -> list[dict]:
    """US-15: topics for the rules of an exam, with how many questions have them."""
    try:
        return await exam_choice_service.topics(
            session, institution_id, current, course_offering_id, practice=practice)
    except AuthError as exc:
        raise _err(exc)


@router.post("/question-choices")
async def question_choices(
    institution_id: int,
    payload: ChoiceSearch,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    """US-115: approved questions to choose from, 20 at a time, for the people
    who may write this offering's exams."""
    try:
        return await exam_choice_service.search(session, institution_id, current, payload)
    except AuthError as exc:
        raise _err(exc)


@router.post("/{exam_id}/close", response_model=ExamOut)
async def close_exam(
    institution_id: int,
    exam_id: int,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
) -> ExamOut:
    try:
        exam = await exam_service.close_now(session, institution_id, exam_id, current)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return await _one(session, exam)


@router.post("/{exam_id}/cancel", response_model=ExamOut)
async def cancel_exam(
    institution_id: int,
    exam_id: int,
    payload: CancelIn,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
) -> ExamOut:
    try:
        exam = await exam_service.cancel(
            session, institution_id, exam_id, current, payload.reason
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return await _one(session, exam)


@router.post("/{exam_id}/archive", response_model=ExamOut)
async def archive_exam(
    institution_id: int,
    exam_id: int,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
) -> ExamOut:
    try:
        exam = await exam_service.archive(session, institution_id, exam_id, current)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return await _one(session, exam)


@router.post("", response_model=ExamOut, status_code=201)
async def create_exam(
    institution_id: int,
    payload: ExamCreate,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
) -> ExamOut:
    try:
        exam = await exam_service.create_exam(session, institution_id, current, payload)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return await _one(session, exam)


@router.put("/{exam_id}", response_model=ExamOut)
async def update_exam(
    institution_id: int,
    exam_id: int,
    payload: ExamCreate,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
) -> ExamOut:
    try:
        exam = await exam_service.update_exam(
            session, institution_id, exam_id, current, payload
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return await _one(session, exam)


@router.post("/{exam_id}/submit", response_model=ExamOut)
async def submit(
    institution_id: int,
    exam_id: int,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
) -> ExamOut:
    try:
        exam = await exam_service.submit_for_approval(
            session, institution_id, exam_id, current
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return await _one(session, exam)


@router.post("/{exam_id}/approve", response_model=ExamOut)
async def approve(
    institution_id: int,
    exam_id: int,
    current: CurrentUser = Depends(require_exam_approver()),
    session: AsyncSession = Depends(get_session),
) -> ExamOut:
    await _check_hod(session, institution_id, exam_id, current, "approve")
    try:
        exam = await exam_service.approve(session, institution_id, exam_id, current)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return await _one(session, exam)


@router.post("/{exam_id}/reject", response_model=ExamOut)
async def reject(
    institution_id: int,
    exam_id: int,
    payload: RejectIn,
    current: CurrentUser = Depends(require_exam_approver()),
    session: AsyncSession = Depends(get_session),
) -> ExamOut:
    await _check_hod(session, institution_id, exam_id, current, "reject")
    try:
        exam = await exam_service.reject(session, institution_id, exam_id, current, payload.reason)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return await _one(session, exam)


@router.post("/{exam_id}/schedule", response_model=ExamOut)
async def schedule(
    institution_id: int,
    exam_id: int,
    payload: ScheduleIn,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
) -> ExamOut:
    try:
        exam = await exam_service.schedule(
            session, institution_id, exam_id, current, payload
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return await _one(session, exam)


@router.post("/{exam_id}/reopen", response_model=ExamOut)
async def reopen(
    institution_id: int,
    exam_id: int,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
) -> ExamOut:
    try:
        exam = await exam_service.reopen(session, institution_id, exam_id, current)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return await _one(session, exam)


@router.get("/{exam_id}", response_model=ExamOut)
async def get_exam(
    institution_id: int,
    exam_id: int,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
) -> ExamOut:
    try:
        await exam_service.ensure_can_view(session, institution_id, exam_id, current)
        exam = await exam_service.get_exam(session, institution_id, exam_id)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()  # persist any clock-driven status changes
    return await _one(session, exam)


@router.get("/{exam_id}/preview")
async def preview(
    institution_id: int,
    exam_id: int,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    try:
        await exam_service.ensure_can_view(session, institution_id, exam_id, current)
        return await exam_service.preview_questions(session, institution_id, exam_id)
    except AuthError as exc:
        raise _err(exc)


@router.get("/{exam_id}/coverage")
async def coverage(
    institution_id: int,
    exam_id: int,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    """US-42: marks per Course Outcome and per Bloom's level of the pinned
    questions (empty until the exam is approved)."""
    from app.services import outcome_service

    try:
        await exam_service.ensure_can_view(session, institution_id, exam_id, current)
        exam = await exam_service.get_exam(session, institution_id, exam_id)
    except AuthError as exc:
        raise _err(exc)
    return await outcome_service.exam_coverage(session, institution_id, exam)

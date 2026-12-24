"""Phase 5 endpoints: AI question generation and the global shared library."""
from __future__ import annotations

from dataclasses import replace
from datetime import date

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import rate_limit
from app.ai.base import GenerationSpec, ProviderNotConfigured, QuestionProvider
from app.ai.factory import get_provider
from app.config import get_settings
from app.db import get_session
from app.dependencies import (
    enforce_tenant_scope,
    require_institution_admin,
    require_central_reviewer,
    require_institution_staff,
    require_roles,
)
from app.email import send_email, templates as email_templates
from app.models import Course, CourseOffering, Document, GenerationJob, Institution, OfferingFaculty, RoleName
from app.schemas import CurrentUser
from app.schemas_exams import ReviewIn
from app.schemas_ai import GenerationJobOut, GenerationRequest
from app.schemas_questions import QuestionSearch
from app.services import ai_budget_service, ai_key_service, ai_usage_service, generation_mix, generation_service, outcome_service, question_service, syllabus_service
from app.services.auth_service import AuthError

settings = get_settings()


def _job_out(job: GenerationJob) -> GenerationJobOut:
    return GenerationJobOut(
        id=job.id,
        status=job.status,
        provider=job.provider,
        model=job.model,
        is_global=job.is_global,
        requested_count=job.requested_count,
        stored_count=job.stored_count,
        rejected_count=job.rejected_count,
        duplicate_count=job.duplicate_count,
        error=job.error,
        usage=job.usage,
        input_tokens=job.input_tokens,
        output_tokens=job.output_tokens,
        cost_inr=None if job.cost_inr is None else str(job.cost_inr),
        breakdown=(
            {
                "by_type": job.params["stored_by_type"],
                "by_difficulty": job.params.get("stored_by_difficulty", {}),
                # US-42
                "by_bloom": job.params.get("stored_by_bloom", {}),
                "by_co": job.params.get("stored_by_co", {}),
                # US-43
                "by_source": job.params.get("stored_by_source", {}),
            }
            if job.params and "stored_by_type" in job.params
            else None
        ),
    )


async def _rate_check(user_id: int) -> None:
    key = f"ai:{user_id}"
    if await rate_limit.is_limited(
        key,
        settings.ai_generation_max_per_window,
        settings.ai_generation_window_seconds,
    ):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="AI generation rate limit reached; try again later.",
        )


def _spec(payload: GenerationRequest, course: Course | None = None) -> GenerationSpec:
    """The whole request: its count is the total over every part (US-41)."""
    subject = (payload.subject or "").strip() or None
    parts = payload.parts()
    return GenerationSpec(
        question_type=parts[0][0],
        count=sum(n for _, n in parts),
        difficulty=payload.difficulty.value,
        # US-40: a catalogue course without a typed subject uses the course name.
        subject=subject or (course.name if course else None),
        topics=payload.topics,
        grade=payload.grade,
        course=f"{course.code} {course.name}" if course else None,
        instructions=payload.instructions,
    )


def _parts(payload: GenerationRequest, whole: GenerationSpec) -> tuple[list[GenerationSpec] | None, dict | None]:
    """US-41: the (type, difficulty, count) pieces of a mixed or split request,
    plus what the job records. A plain single-type request returns (None, None)."""
    split = payload.difficulty_split.model_dump() if payload.difficulty_split else None
    if not payload.mix and split is None:
        return None, None
    requested = payload.parts()
    offsets: dict[str, int] = {}
    pieces = []
    for qtype, difficulty, count in generation_mix.allocate(requested, split, whole.difficulty):
        pieces.append(replace(whole, question_type=qtype, difficulty=difficulty, count=count,
                              seed=offsets.get(qtype, 0)))
        offsets[qtype] = offsets.get(qtype, 0) + count
    mix = {
        "mix": [{"question_type": t, "count": n} for t, n in requested],
        "difficulty_split": split,
        "label": generation_mix.describe(requested),
    }
    return pieces, mix


OUTCOMES_MSG = "Choose course outcomes of this course"


async def _outcomes(
    session: AsyncSession, institution_id: int, course: Course | None, co_ids: list[int] | None
) -> dict[tuple[int, str], str]:
    """US-42: {(id, code): "CO1: description"} for the request. Only the
    catalogue's outcome text is sent to the AI, never student records."""
    if course is None:
        if co_ids:
            raise HTTPException(status_code=422, detail=OUTCOMES_MSG)
        return {}
    rows = await outcome_service.list_outcomes(session, institution_id, course.id)
    if co_ids:
        wanted = set(co_ids)
        if not wanted <= {o.id for o in rows}:
            raise HTTPException(status_code=422, detail=OUTCOMES_MSG)
        rows = [o for o in rows if o.id in wanted]
    return {(o.id, o.code): f"{o.code}: {o.description[:200]}" for o in rows}


async def _generation_course(
    session: AsyncSession, institution_id: int, course_id: int | None, current: CurrentUser
) -> Course | None:
    """The course must belong to this college; faculty who are not College
    Admins may only pick a course they teach (US-40)."""
    if course_id is None:
        return None
    course = await session.get(Course, course_id)
    if course is None or course.institution_id != institution_id:
        raise HTTPException(status_code=422, detail=COURSE_MSG)
    if current.is_super_admin or RoleName.institution_admin.value in current.roles:
        return course
    teaches = await session.scalar(
        select(OfferingFaculty.id)
        .join(CourseOffering, CourseOffering.id == OfferingFaculty.offering_id)
        .where(
            OfferingFaculty.user_id == current.id,
            CourseOffering.institution_id == institution_id,
            CourseOffering.course_id == course_id,
        )
        .limit(1)
    )
    if teaches is None:
        raise HTTPException(status_code=422, detail=NOT_TAUGHT_MSG)
    return course


# --- Provider status (lets the UI show which generator is active) ---
status_router = APIRouter(tags=["ai"])


@status_router.get("/ai/status")
async def ai_status(
    institution_id: int | None = None,
    current: CurrentUser = Depends(
        require_roles(
            RoleName.institution_admin,
            RoleName.teacher,
            RoleName.central_academic_reviewer,
        )
    ),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Which provider/model is active and whether it is configured, for one
    college (its own key may apply) or the platform. Never returns the key."""
    if institution_id is not None:
        enforce_tenant_scope(current, institution_id)
    return await ai_key_service.active(session, institution_id)


async def _choose_provider(session: AsyncSession, institution_id: int | None) -> QuestionProvider:
    """US-59: the college's own key, else the platform's, else the server's."""
    try:
        return await ai_key_service.resolve(session, institution_id) or get_provider()
    except ProviderNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc))


# --- Institution-private generation ---
COURSE_MSG = "Choose a course of this college"
NOT_TAUGHT_MSG = "Choose a course you teach"

inst_router = APIRouter(prefix="/institutions/{institution_id}", tags=["ai"])


@inst_router.post("/ai/generate", response_model=GenerationJobOut, status_code=201)
async def generate_private(
    institution_id: int,
    payload: GenerationRequest,
    background: BackgroundTasks,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
) -> GenerationJobOut:
    if payload.document_id is not None and payload.course_id is None:
        # US-43: the syllabus belongs to a course; the same course rules apply.
        doc = await session.get(Document, payload.document_id)
        if doc is not None and doc.institution_id == institution_id and doc.course_id is not None:
            payload.course_id = doc.course_id
    course = await _generation_course(session, institution_id, payload.course_id, current)
    whole = _spec(payload, course)
    if payload.document_id is not None:
        try:
            _, sections = await syllabus_service.resolve_sources(
                session, institution_id, payload.document_id, payload.section_ids, course
            )
        except AuthError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.message)
        whole.sources = [
            {"code": f"S{i}", "label": s.label,
             "text": s.text.replace("<<<", "").replace(">>>", "")}
            for i, s in enumerate(sections, 1)
        ]
    outcome_map = await _outcomes(session, institution_id, course, payload.co_ids)
    whole.outcomes = list(outcome_map.values())
    parts, mix = _parts(payload, whole)
    await _rate_check(current.id)
    provider = await _choose_provider(session, institution_id)
    try:
        job = await generation_service.run_generation(
            session,
            provider=provider,
            institution_id=institution_id,
            is_global=False,
            actor_id=current.id,
            spec=whole,
            idempotency_key=payload.idempotency_key,
            course_id=payload.course_id,
            parts=parts,
            mix=mix,
            outcome_ids={code: oid for oid, code in outcome_map.keys()},
            document_id=payload.document_id,
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    await session.commit()
    if getattr(job, "budget_warning_due", False):
        await _queue_budget_warning(session, background, institution_id)
    return _job_out(job)


async def _queue_budget_warning(session: AsyncSession, background: BackgroundTasks, institution_id: int) -> None:
    """US-38: email the College Admins and Super Admins once (sent after the response)."""
    inst = await session.get(Institution, institution_id)
    if inst is None:
        return
    status_ = await ai_budget_service.college_status(session, inst)
    month = date.fromisoformat(status_["month"]).strftime("%B %Y")
    for to in await ai_budget_service.warning_recipients(session, institution_id):
        background.add_task(
            send_email,
            email_templates.ai_budget_warning(to, inst.name, status_["spent_inr"], status_["effective_budget_inr"], month),
            kind="ai_budget_warning",
        )


@inst_router.get("/ai/budget")
async def college_ai_budget(
    institution_id: int,
    _: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """US-38: this month's AI budget, top-ups, spend and the 80% warning flag."""
    inst = await session.get(Institution, institution_id)
    if inst is None:
        raise HTTPException(status_code=404, detail="College not found")
    source = (await ai_key_service.active(session, institution_id))["source"]
    return {**await ai_budget_service.college_status(session, inst), "own_key": source == "college"}


@inst_router.get("/ai/usage")
async def college_ai_usage(
    institution_id: int,
    month: str | None = None,
    _: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """US-39: this month against the budget, 6-month history, and spend per
    faculty member and per course for `month` (YYYY-MM, default this month)."""
    inst = await session.get(Institution, institution_id)
    if inst is None:
        raise HTTPException(status_code=404, detail="College not found")
    try:
        return await ai_usage_service.college_usage(session, inst, month)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@inst_router.get("/ai/jobs/{job_id}", response_model=GenerationJobOut)
async def get_job(
    institution_id: int,
    job_id: int,
    _: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
) -> GenerationJobOut:
    job = await session.get(GenerationJob, job_id)
    if job is None or job.institution_id != institution_id:
        raise HTTPException(status_code=404, detail="Job not found")
    return _job_out(job)


# --- Global shared library ---
global_router = APIRouter(prefix="/global", tags=["global-library"])


@global_router.post("/ai/generate", response_model=GenerationJobOut, status_code=201)
async def generate_global(
    payload: GenerationRequest,
    current: CurrentUser = Depends(require_central_reviewer()),
    session: AsyncSession = Depends(get_session),
) -> GenerationJobOut:
    if payload.document_id is not None:
        # US-43: a college's syllabus never feeds the shared library.
        raise HTTPException(status_code=422, detail="A syllabus can only be used for your college's own questions")
    await _rate_check(current.id)
    provider = await _choose_provider(session, None)
    whole = _spec(payload)
    parts, mix = _parts(payload, whole)
    job = await generation_service.run_generation(
        session,
        provider=provider,
        institution_id=None,
        is_global=True,
        actor_id=current.id,
        spec=whole,
        idempotency_key=payload.idempotency_key,
        parts=parts,
        mix=mix,
    )
    await session.commit()
    return _job_out(job)


@global_router.post("/questions/versions/{version_id}/review")
async def review_global(
    version_id: int,
    approve: bool,
    payload: ReviewIn | None = None,
    current: CurrentUser = Depends(require_central_reviewer()),
    session: AsyncSession = Depends(get_session),
):
    reason = payload.reason if payload else None
    if not approve and reason is None:
        raise HTTPException(status_code=422, detail="A reason is required")
    try:
        v = await question_service.review_global_version(
            session, version_id, current.id, approve, reason=reason
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    await session.commit()
    return {"version_id": v.id, "status": v.status}


@global_router.post("/library/search")
async def search_global_library(
    filters: QuestionSearch,
    current: CurrentUser = Depends(
        require_roles(
            RoleName.institution_admin,
            RoleName.teacher,
            RoleName.central_academic_reviewer,
        )
    ),
    session: AsyncSession = Depends(get_session),
):
    can_review = (
        RoleName.central_academic_reviewer.value in current.roles
        or current.is_super_admin
    )
    versions = await question_service.search_global(
        session, filters, can_review=can_review
    )
    out = []
    for v in versions:
        opts = await question_service.load_options(session, v.id)
        out.append(question_service.serialize(v, opts, include_keys=True))
    return out

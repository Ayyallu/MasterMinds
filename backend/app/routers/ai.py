"""Phase 5 endpoints: AI question generation and the global shared library."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app import rate_limit
from app.ai.base import QuestionProvider
from app.config import get_settings
from app.db import get_session
from app.dependencies import (
    enforce_tenant_scope,
    require_institution_admin,
    require_central_reviewer,
    require_institution_staff,
    require_roles,
)
from app.models import GenerationJob, Institution, RoleName
from app.schemas import CurrentUser
from app.schemas_exams import ReviewIn
from app.schemas_ai import GenerationJobOut, GenerationRequest
from app.schemas_questions import QuestionSearch
from app.services import ai_budget_service, ai_key_service, ai_usage_service, generation_queue, question_service
from app.services.auth_service import AuthError

settings = get_settings()


def _job_out(
    job: GenerationJob, current: CurrentUser, *, ahead: int | None = None, name: str | None = None
) -> GenerationJobOut:
    params = job.params or {}
    chapters = params.get("parts")
    # Whole chapters replace what could not be used, so only stored ones count (US-136).
    received = job.stored_count + (0 if chapters else job.rejected_count + job.duplicate_count)
    open_ = job.status in ("pending", "running")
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
                "by_type": params["stored_by_type"],
                "by_difficulty": params.get("stored_by_difficulty", {}),
                # US-42
                "by_bloom": params.get("stored_by_bloom", {}),
                "by_co": params.get("stored_by_co", {}),
                # US-43
                "by_source": params.get("stored_by_source", {}),
            }
            if "stored_by_type" in params
            else None
        ),
        done_count=min(job.done_count, job.requested_count),
        ahead=ahead if job.status == "pending" else None,
        partial=job.status == "completed" and received < job.requested_count,
        cancelling=job.status == "running" and job.cancel_requested,
        can_cancel=open_ and job.request is not None and not job.cancel_requested,
        can_retry=generation_queue.can_retry(job),
        parts_done=chapters["done"] if chapters else None,
        parts_total=chapters["total"] if chapters else None,
        subject=params.get("course") or params.get("subject"),
        for_practice=bool(params.get("for_practice")),
        mine=job.requested_by_user_id == current.id,
        requested_by_name=name,
        created_at=job.created_at,
        finished_at=job.finished_at,
    )


async def _jobs_out(session: AsyncSession, current: CurrentUser, jobs: list[GenerationJob]) -> list[GenerationJobOut]:
    names = await generation_queue.names(session, jobs)
    line = await generation_queue.ahead(session) if any(j.status == "pending" for j in jobs) else {}
    generation_queue.see(current, jobs)
    out = [_job_out(j, current, ahead=line.get(j.id), name=names.get(j.requested_by_user_id)) for j in jobs]
    await session.commit()
    return out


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


def _err(exc: AuthError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.message)


async def _ask(
    session: AsyncSession, current: CurrentUser, institution_id: int | None, payload: GenerationRequest,
    rest: dict | None = None,
) -> GenerationJobOut:
    """Put a request in the queue (US-119)."""
    try:
        job = await generation_queue.ask(
            session, current, institution_id, payload, count_use=lambda: _rate_check(current.id), rest=rest
        )
    except AuthError as exc:
        raise _err(exc)
    return (await _jobs_out(session, current, [job]))[0]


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
    try:
        return await generation_queue.choose_provider(session, institution_id)
    except AuthError as exc:
        raise _err(exc)


# --- Institution-private generation ---

inst_router = APIRouter(prefix="/institutions/{institution_id}", tags=["ai"])


@inst_router.post("/ai/generate", response_model=GenerationJobOut, status_code=202)
async def generate_private(
    institution_id: int,
    payload: GenerationRequest,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
) -> GenerationJobOut:
    """Refuses at once (rights, budget, limits), or puts the request in the queue."""
    return await _ask(session, current, institution_id, payload)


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


@inst_router.get("/ai/jobs", response_model=list[GenerationJobOut])
async def college_jobs(
    institution_id: int,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
) -> list[GenerationJobOut]:
    """Faculty: their own requests; College Admins: those of the college. The last 30 days."""
    return await _jobs_out(session, current, await generation_queue.recent(session, current, institution_id))


@inst_router.get("/ai/jobs/{job_id}", response_model=GenerationJobOut)
async def college_job(
    institution_id: int,
    job_id: int,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
) -> GenerationJobOut:
    try:
        job = await generation_queue.find(session, current, institution_id, job_id)
    except AuthError as exc:
        raise _err(exc)
    return (await _jobs_out(session, current, [job]))[0]


@inst_router.post("/ai/jobs/{job_id}/cancel", response_model=GenerationJobOut)
async def college_job_cancel(
    institution_id: int,
    job_id: int,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
) -> GenerationJobOut:
    """US-120. A running one stops within a few seconds; what was used is charged."""
    try:
        job = await generation_queue.cancel(session, current, institution_id, job_id)
    except AuthError as exc:
        raise _err(exc)
    return (await _jobs_out(session, current, [job]))[0]


@inst_router.post("/ai/jobs/{job_id}/retry", response_model=GenerationJobOut, status_code=202)
async def college_job_retry(
    institution_id: int,
    job_id: int,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
) -> GenerationJobOut:
    try:
        payload, rest = await generation_queue.again(session, current, institution_id, job_id)
    except AuthError as exc:
        raise _err(exc)
    return await _ask(session, current, institution_id, payload, rest)


# --- Global shared library ---
global_router = APIRouter(prefix="/global", tags=["global-library"])


@global_router.post("/ai/generate", response_model=GenerationJobOut, status_code=202)
async def generate_global(
    payload: GenerationRequest,
    current: CurrentUser = Depends(require_central_reviewer()),
    session: AsyncSession = Depends(get_session),
) -> GenerationJobOut:
    if payload.document_id is not None or payload.document_ids:
        # US-43: a college's syllabus never feeds the shared library.
        raise HTTPException(status_code=422, detail="A syllabus can only be used for your college's own questions")
    if payload.for_practice:
        raise HTTPException(status_code=422, detail="Only a college's own questions can be kept for practice")
    payload.course_id = payload.co_ids = None  # a college's catalogue, as before
    return await _ask(session, current, None, payload)


@global_router.get("/ai/jobs", response_model=list[GenerationJobOut])
async def library_jobs(
    current: CurrentUser = Depends(require_central_reviewer()),
    session: AsyncSession = Depends(get_session),
) -> list[GenerationJobOut]:
    """The requests for the shared library. The last 30 days."""
    return await _jobs_out(session, current, await generation_queue.recent(session, current, None))


@global_router.get("/ai/jobs/{job_id}", response_model=GenerationJobOut)
async def library_job(
    job_id: int,
    current: CurrentUser = Depends(require_central_reviewer()),
    session: AsyncSession = Depends(get_session),
) -> GenerationJobOut:
    try:
        job = await generation_queue.find(session, current, None, job_id)
    except AuthError as exc:
        raise _err(exc)
    return (await _jobs_out(session, current, [job]))[0]


@global_router.post("/ai/jobs/{job_id}/cancel", response_model=GenerationJobOut)
async def library_job_cancel(
    job_id: int,
    current: CurrentUser = Depends(require_central_reviewer()),
    session: AsyncSession = Depends(get_session),
) -> GenerationJobOut:
    """US-120. A running one stops within a few seconds; what was used is charged."""
    try:
        job = await generation_queue.cancel(session, current, None, job_id)
    except AuthError as exc:
        raise _err(exc)
    return (await _jobs_out(session, current, [job]))[0]


@global_router.post("/ai/jobs/{job_id}/retry", response_model=GenerationJobOut, status_code=202)
async def library_job_retry(
    job_id: int,
    current: CurrentUser = Depends(require_central_reviewer()),
    session: AsyncSession = Depends(get_session),
) -> GenerationJobOut:
    try:
        payload, rest = await generation_queue.again(session, current, None, job_id)
    except AuthError as exc:
        raise _err(exc)
    return await _ask(session, current, None, payload, rest)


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

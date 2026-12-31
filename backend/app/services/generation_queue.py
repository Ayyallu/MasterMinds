"""US-119 and US-120: requests for AI questions wait in a queue (ADR-0008).

The queue is the table ``generation_jobs`` (kind "questions"). A request is
checked and its cost held when it is asked for; workers in the API processes
do it later and hold no database connection while the AI works. A worker that
stops (every release does) leaves its job to another one; questions are stored
all at once at the end, so a job never leaves them twice. A request for whole
chapters (US-136, chapter_service) stores them after each part instead, together
with how far it is.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone

from pydantic import ValidationError
from sqlalchemy import func, or_, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.base import GenerationSpec, ProviderNotConfigured, QuestionProvider
from app.ai.factory import get_provider
from app.models import Course, Document, GenerationJob, GenerationStatus, Institution, InstitutionStatus, User
from app.schemas import CurrentUser
from app.schemas_ai import GenerationRequest
from app.services import (
    ai_job_service, ai_key_service, chapter_service, generation_mix, generation_service, outcome_service, syllabus_service,
)
from app.services.auth_service import AuthError, record_audit

log = logging.getLogger("masterminds.ai_queue")

PER_COLLEGE = 2               # of one college at the same time (the shared library counts as one)
PER_PERSON = 5                # unfinished ones
HEARTBEAT_SECONDS = 5.0
GIVEN_UP = timedelta(minutes=2)   # without a sign of life
RESTARTS = 1                  # then it fails
POLL_SECONDS = 5.0
LISTED_DAYS = 30
LIST_LIMIT = 50
_LOCK = 7_119_000_119         # one worker chooses at a time

OUTCOMES_MSG = "Choose course outcomes of this course"
FINISHED_MSG = "This request is already finished"
PENDING, RUNNING = GenerationStatus.pending.value, GenerationStatus.running.value


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# --- From the request to what the AI is asked ---------------------------------


@dataclass
class Plan:
    spec: GenerationSpec
    parts: list[GenerationSpec] | None
    mix: dict | None
    outcome_ids: dict[str, int]
    chapters: chapter_service.Chapters | None = None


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


async def _outcomes(
    session: AsyncSession, institution_id: int | None, course: Course | None, co_ids: list[int] | None
) -> list:
    """US-42: the course's outcomes for the request. Only the catalogue's
    outcome text is sent to the AI, never student records."""
    if course is None or institution_id is None:
        if co_ids:
            raise AuthError(OUTCOMES_MSG, 422)
        return []
    rows = await outcome_service.list_outcomes(session, institution_id, course.id)
    if co_ids:
        wanted = set(co_ids)
        if not wanted <= {o.id for o in rows}:
            raise AuthError(OUTCOMES_MSG, 422)
        rows = [o for o in rows if o.id in wanted]
    return rows


async def plan(
    session: AsyncSession, institution_id: int | None, payload: GenerationRequest, course: Course | None,
    rest: dict | None = None,
) -> Plan:
    """What to ask the AI, from the request and the catalogue as they are now.
    Made when asking (to refuse and to hold the cost) and again when working.
    ``rest`` is what a stopped request for chapters left to do (US-136)."""
    parts = payload.parts()
    whole = GenerationSpec(
        question_type=parts[0][0],
        count=sum(n for _, n in parts),  # the total over every part (US-41)
        difficulty=payload.difficulty.value,
        # US-40: a catalogue course without a typed subject uses the course name.
        subject=(payload.subject or "").strip() or (course.name if course else None),
        topics=payload.topics,
        grade=payload.grade,
        course=f"{course.code} {course.name}" if course else None,
        instructions=payload.instructions,
    )
    if payload.document_id is not None:
        _, sections = await syllabus_service.resolve_sources(
            session, institution_id, payload.document_id, payload.section_ids, course
        )
        whole.sources = [
            {"code": f"S{i}", "label": s.label, "text": s.text.replace("<<<", "").replace(">>>", "")}
            for i, s in enumerate(sections, 1)
        ]
    outcomes = await _outcomes(session, institution_id, course, payload.co_ids)
    whole.outcomes = [f"{o.code}: {o.description[:200]}" for o in outcomes]
    pieces, mix = _parts(payload, whole)
    outcome_ids = {o.code: o.id for o in outcomes}
    if payload.document_ids:
        wanted = [(p.question_type, p.difficulty, p.count) for p in pieces or [whole]]
        chapters = await chapter_service.prepare(
            session, institution_id, payload.document_ids, course, wanted, rest
        )
        whole.count = sum(n for _, _, n in chapters.state["left"])
        return Plan(whole, None, mix, outcome_ids, chapters)
    return Plan(whole, pieces, mix, outcome_ids)


async def choose_provider(session: AsyncSession, institution_id: int | None) -> QuestionProvider:
    """US-59: the college's own key, else the platform's, else the server's."""
    try:
        return await ai_key_service.resolve(session, institution_id) or get_provider()
    except ProviderNotConfigured as exc:
        raise AuthError(str(exc), 503)


# --- Asking -------------------------------------------------------------------


async def ask(
    session: AsyncSession, current: CurrentUser, institution_id: int | None, payload: GenerationRequest,
    *, count_use: Callable[[], Awaitable[None]], rest: dict | None = None,
) -> GenerationJob:
    """Check a request, hold its cost and put it in the queue. Commits.
    ``count_use`` applies the hourly limit, to new and valid requests only."""
    is_global = institution_id is None
    key = payload.idempotency_key
    if key:
        prior = await generation_service.find_prior(session, key, current.id, institution_id, is_global)
        if prior is not None:
            return prior
    document_id = payload.document_ids[0] if payload.document_ids else payload.document_id
    if document_id is not None and payload.course_id is None:
        # US-43: the syllabus belongs to a course; the same course rules apply.
        doc = await session.get(Document, document_id)
        if doc is not None and doc.institution_id == institution_id and doc.course_id is not None:
            payload.course_id = doc.course_id
    course = None
    if not is_global and payload.course_id is not None:
        course = await outcome_service.teachable_course(session, current, institution_id, payload.course_id)
    wanted = await plan(session, institution_id, payload, course, rest)
    open_ = await session.scalar(
        select(func.count(GenerationJob.id)).where(
            GenerationJob.kind == "questions", GenerationJob.requested_by_user_id == current.id,
            GenerationJob.status.in_([PENDING, RUNNING]), GenerationJob.request.is_not(None),
        )
    )
    if (open_ or 0) >= PER_PERSON:
        raise AuthError(f"You have {PER_PERSON} requests that are not finished. Wait for one, or cancel one.", 429)
    await count_use()
    provider = await choose_provider(session, institution_id)
    try:
        job = await generation_service.ask(
            session, provider=provider, institution_id=institution_id, is_global=is_global, actor_id=current.id,
            spec=wanted.spec, idempotency_key=key, course_id=payload.course_id, parts=wanted.parts, mix=wanted.mix,
            outcome_ids=wanted.outcome_ids, document_id=payload.document_id,
            request={**payload.model_dump(mode="json", exclude={"idempotency_key"}, exclude_none=True),
                     **({"rest": rest} if rest else {})},
            for_practice=payload.for_practice, chapters=wanted.chapters,
        )
        if rest:
            await chapter_service.mark_continued(session, rest["of"])
        await session.commit()
    except IntegrityError:
        # The same request arrived twice at the same moment: the other one won.
        await session.rollback()
        prior = key and await generation_service.find_prior(session, key, current.id, institution_id, is_global)
        if not prior:
            raise
        return prior
    wake()
    return job


# --- Whose turn it is ---------------------------------------------------------


def _next(waiting: list[tuple[int, int]], running: Counter) -> tuple[int, int]:
    """The oldest request of the college with the fewest running ones, so one
    college's many requests never keep another waiting."""
    return min(waiting, key=lambda w: (running[w[1]], w[0]))


async def _line(session: AsyncSession) -> tuple[list[tuple[int, int]], Counter]:
    """Waiting jobs as (id, college), and how many run per college (0 = shared library)."""
    rows = (await session.execute(
        select(GenerationJob.id, func.coalesce(GenerationJob.institution_id, 0), GenerationJob.status).where(
            GenerationJob.kind == "questions", GenerationJob.request.is_not(None),
            GenerationJob.status.in_([PENDING, RUNNING]),
        )
    )).all()
    return (
        [(i, college) for i, college, status in rows if status == PENDING],
        Counter(college for _, college, status in rows if status == RUNNING),
    )


async def ahead(session: AsyncSession) -> dict[int, int]:
    """How many waiting requests start before each waiting one."""
    waiting, running = await _line(session)
    out: dict[int, int] = {}
    while waiting:
        job = _next(waiting, running)
        out[job[0]] = len(out)
        running[job[1]] += 1
        waiting.remove(job)
    return out


async def _claim(maker: async_sessionmaker[AsyncSession], worker: str) -> int | None:
    async with maker() as session:
        if session.bind.dialect.name == "postgresql":
            await session.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": _LOCK})
        waiting, running = await _line(session)
        waiting = [w for w in waiting if running[w[1]] < PER_COLLEGE]
        while waiting:
            turn = _next(waiting, running)
            job = await session.get(GenerationJob, turn[0], with_for_update=True, populate_existing=True)
            if job is not None and job.status == PENDING:
                now = _utcnow()
                job.status, job.worker = RUNNING, worker
                job.started_at = job.started_at or now
                job.heartbeat_at = now
                job.done_count = job.stored_count  # of finished parts (US-136), else 0
                await session.commit()
                return job.id
            waiting.remove(turn)  # cancelled this moment
        return None


# --- Working ------------------------------------------------------------------


async def _mine(session: AsyncSession, job_id: int, worker: str) -> GenerationJob | None:
    """The job, locked, unless it was given to another worker meanwhile."""
    job = await session.get(GenerationJob, job_id, with_for_update=True, populate_existing=True)
    return job if job is not None and job.status == RUNNING and job.worker == worker else None


async def _provider_for(session: AsyncSession, job: GenerationJob) -> QuestionProvider:
    """The kind of key that the cost was held for, with its current model."""
    if not job.own_key:
        return await choose_provider(session, None)
    provider = await choose_provider(session, job.institution_id)
    if not provider.own_key:
        raise AuthError("Your college's own AI key is no longer in use. Check the AI keys page, then try again.", 503)
    return provider


async def _prepare(session: AsyncSession, job: GenerationJob) -> tuple[GenerationRequest, Plan, QuestionProvider]:
    if job.institution_id is not None:
        college = await session.get(Institution, job.institution_id)
        if college is None or college.status != InstitutionStatus.active.value:
            raise AuthError("The college is not active", 409)
    payload = GenerationRequest(**job.request)
    course = None
    if job.institution_id is not None and payload.course_id is not None:
        course = await session.get(Course, payload.course_id)
        if course is None or course.institution_id != job.institution_id:
            raise AuthError("The course of this request no longer exists", 409)
    wanted = await plan(session, job.institution_id, payload, course, job.request.get("rest"))
    return payload, wanted, await _provider_for(session, job)


async def _watch(
    maker: async_sessionmaker[AsyncSession], job_id: int, worker: str, progress: generation_service.Progress
) -> None:
    """Keeps the job's sign of life and progress; returns when the job was
    cancelled or given to somebody else."""
    while True:
        await asyncio.sleep(HEARTBEAT_SECONDS)
        try:
            async with maker() as session:
                go_on = (await session.execute(
                    update(GenerationJob)
                    .where(GenerationJob.id == job_id, GenerationJob.worker == worker,
                           GenerationJob.status == RUNNING, GenerationJob.cancel_requested.is_(False))
                    .values(heartbeat_at=_utcnow(), done_count=progress.done,
                            input_tokens=progress.input_tokens, output_tokens=progress.output_tokens)
                )).rowcount
                await session.commit()
        except Exception as exc:  # noqa: BLE001 - the database may be back in a moment
            log.warning("AI queue: no sign of life for job %s (%s)", job_id, type(exc).__name__)
            continue
        if not go_on:
            return


async def _finish(
    maker: async_sessionmaker[AsyncSession], job_id: int, worker: str,
    how: Callable[[AsyncSession, GenerationJob], object], usage: dict,
) -> None:
    """The last step, once: under the job's lock, and only for its worker."""
    async with maker() as session:
        job = await _mine(session, job_id, worker)
        if job is None:
            return
        if job.cancel_requested:
            await _cancelled(session, job, usage)
        else:
            await how(session, job)
        college, warn = job.institution_id, getattr(job, "budget_warning_due", False)
        await session.commit()
        if warn and college is not None:
            await ai_job_service.send_budget_warning(session, college)


async def _cancelled(session: AsyncSession, job: GenerationJob, usage: dict) -> None:
    await generation_service.end(session, job, status=GenerationStatus.cancelled, error=None, usage=usage)


async def _put_back(
    maker: async_sessionmaker[AsyncSession], job_id: int, worker: str, progress: generation_service.Progress
) -> None:
    """This server stops: another one starts the job again."""
    async with maker() as session:
        job = await _mine(session, job_id, worker)
        if job is not None:
            job.status, job.worker, job.done_count = PENDING, None, job.stored_count
            job.input_tokens, job.output_tokens = progress.input_tokens, progress.output_tokens
            await session.commit()


async def work(maker: async_sessionmaker[AsyncSession], job_id: int, worker: str) -> None:
    """Do one claimed job from start to end."""
    progress = generation_service.Progress()
    try:
        async with maker() as session:
            job = await session.get(GenerationJob, job_id)
            progress = generation_service.Progress((job.input_tokens or 0, job.output_tokens or 0))
            progress.done = job.stored_count
            state = (job.params or {}).get("parts")
            try:
                payload, wanted, provider = await _prepare(session, job)
            except (AuthError, ValidationError) as exc:
                reason = exc.message if isinstance(exc, AuthError) else "This request can no longer be used"
                payload = None
        if payload is None:
            await _fail(maker, job_id, worker, reason, progress)
            return

        calling = asyncio.create_task(
            generation_service.call(provider, wanted.parts or [wanted.spec], progress) if wanted.chapters is None
            else chapter_service.make(
                maker, lambda session: _mine(session, job_id, worker), chapters=wanted.chapters, state=state,
                spec=wanted.spec, provider=provider, outcome_ids=wanted.outcome_ids,
                for_practice=payload.for_practice, progress=progress,
            )
        )
        watching = asyncio.create_task(_watch(maker, job_id, worker, progress))
        try:
            await asyncio.wait({calling, watching}, return_when=asyncio.FIRST_COMPLETED)
            done = calling.done()
            reply = calling.result() if done else None
        finally:
            calling.cancel()
            watching.cancel()
            await asyncio.gather(calling, watching, return_exceptions=True)

        async def store(session: AsyncSession, job: GenerationJob) -> None:
            job.provider, job.model = provider.name, provider.model
            if wanted.chapters is not None:
                await chapter_service.finish(session, job, reply, progress.usage)
                return
            await generation_service.settle(
                session, job, reply, progress, spec=wanted.spec, parts=wanted.parts, mix=wanted.mix,
                outcome_ids=wanted.outcome_ids, document_id=payload.document_id,
                for_practice=payload.for_practice,
            )

        if not done:  # cancelled, or no longer this worker's job
            await _finish(maker, job_id, worker, _nothing, progress.usage)
        else:
            await _finish(maker, job_id, worker, store, progress.usage)
    except asyncio.CancelledError:
        await _put_back(maker, job_id, worker, progress)
        raise
    except Exception:
        log.exception("AI queue: job %s failed", job_id)
        await _fail(maker, job_id, worker, "Something went wrong while making the questions. Try again.", progress)


async def _nothing(session: AsyncSession, job: GenerationJob) -> None:
    """Never reached for a job that is still this worker's: only a cancelled one stops early."""


async def _fail(
    maker: async_sessionmaker[AsyncSession], job_id: int, worker: str, reason: str,
    progress: generation_service.Progress,
) -> None:
    async def end(session: AsyncSession, job: GenerationJob) -> None:
        await _failed(session, job, reason, progress.usage)

    await _finish(maker, job_id, worker, end, progress.usage)


async def _failed(session: AsyncSession, job: GenerationJob, reason: str, usage: dict) -> None:
    if "parts" in (job.params or {}):  # US-136: the questions of finished parts stay
        await chapter_service.finish(session, job, reason, usage)
        return
    await generation_service.end(session, job, status=GenerationStatus.failed, error=reason, usage=usage)
    await record_audit(
        session, "ai.generation_failed", actor_user_id=job.requested_by_user_id,
        institution_id=job.institution_id, detail={"provider": job.provider},
    )


async def take_back(maker: async_sessionmaker[AsyncSession], now: datetime | None = None) -> int:
    """Jobs whose worker has gone silent wait again, once; then they fail."""
    now = now or _utcnow()
    async with maker() as session:
        jobs = list((await session.scalars(
            select(GenerationJob).where(
                GenerationJob.kind == "questions", GenerationJob.status == RUNNING,
                GenerationJob.worker.is_not(None), GenerationJob.heartbeat_at < now - GIVEN_UP,
            ).with_for_update(skip_locked=True)
        )).all())
        for job in jobs:
            usage = generation_service.Progress((job.input_tokens or 0, job.output_tokens or 0)).usage
            if job.cancel_requested:
                await _cancelled(session, job, usage)
            elif job.restarts < RESTARTS:
                job.status, job.worker, job.done_count = PENDING, None, job.stored_count
                job.restarts += 1
            else:
                await _failed(session, job, "The server stopped twice while making the questions. Try again.", usage)
        await session.commit()
        return len(jobs)


# --- The loop of one API process ----------------------------------------------

_bell: asyncio.Event | None = None


def wake() -> None:
    """A new request: do not wait for the next look."""
    if _bell is not None:
        _bell.set()


async def drain(maker: async_sessionmaker[AsyncSession]) -> int:
    """Work until nothing waits (tests and scripts)."""
    done = 0
    while (job_id := await _claim(maker, "drain")) is not None:
        await work(maker, job_id, "drain")
        done += 1
    return done


async def run_forever(workers: int, maker: async_sessionmaker[AsyncSession] | None = None) -> None:
    """Up to ``workers`` jobs at once in this process; cancelled on shutdown,
    when unfinished jobs go back to the queue."""
    global _bell
    if maker is None:
        from app.db import SessionLocal as maker
    _bell = asyncio.Event()
    busy: set[asyncio.Task] = set()
    look_again = 0.0
    loop = asyncio.get_running_loop()
    try:
        while True:
            _bell.clear()
            try:
                if loop.time() >= look_again:
                    look_again = loop.time() + 30
                    await take_back(maker)
                while len(busy) < workers:
                    worker = uuid.uuid4().hex
                    job_id = await _claim(maker, worker)
                    if job_id is None:
                        break
                    task = asyncio.create_task(work(maker, job_id, worker))
                    busy.add(task)
                    task.add_done_callback(lambda t: (busy.discard(t), wake()))
            except Exception:
                log.exception("AI queue: could not look for work")
            try:
                await asyncio.wait_for(_bell.wait(), POLL_SECONDS)
            except TimeoutError:
                pass
    finally:
        _bell = None
        left = list(busy)
        for task in left:
            task.cancel()
        await asyncio.gather(*left, return_exceptions=True)


# --- Looking, cancelling and trying again -------------------------------------


def _sees_all(current: CurrentUser, institution_id: int | None) -> bool:
    """College Admins see their college's requests, reviewers those of the library."""
    return institution_id is None or current.is_super_admin or "institution_admin" in current.roles


async def find(
    session: AsyncSession, current: CurrentUser, institution_id: int | None, job_id: int, *, lock: bool = False
) -> GenerationJob:
    job = await session.get(GenerationJob, job_id, with_for_update=lock or None, populate_existing=lock)
    if (
        job is None or job.kind != "questions" or job.institution_id != institution_id
        or not (_sees_all(current, institution_id) or job.requested_by_user_id == current.id)
    ):
        raise AuthError("Job not found", 404)
    return job


async def recent(session: AsyncSession, current: CurrentUser, institution_id: int | None) -> list[GenerationJob]:
    stmt = select(GenerationJob).where(
        GenerationJob.kind == "questions",
        GenerationJob.institution_id == institution_id if institution_id is not None
        else GenerationJob.institution_id.is_(None),
        GenerationJob.created_at >= _utcnow() - timedelta(days=LISTED_DAYS),
    )
    if not _sees_all(current, institution_id):
        stmt = stmt.where(GenerationJob.requested_by_user_id == current.id)
    return list((await session.scalars(stmt.order_by(GenerationJob.id.desc()).limit(LIST_LIMIT))).all())


async def names(session: AsyncSession, jobs: list[GenerationJob]) -> dict[int, str]:
    ids = {j.requested_by_user_id for j in jobs if j.requested_by_user_id}
    if not ids:
        return {}
    return dict((await session.execute(select(User.id, User.full_name).where(User.id.in_(ids)))).all())


def see(current: CurrentUser, jobs: list[GenerationJob]) -> None:
    """The person who asked has now seen that these are finished."""
    for job in jobs:
        if job.requested_by_user_id == current.id and job.finished_at is not None and job.seen_at is None:
            job.seen_at = _utcnow()


def unseen(user_id: int, institution_id: int):
    """How many of a person's requests finished since they last looked."""
    return select(func.count(GenerationJob.id)).where(
        GenerationJob.kind == "questions", GenerationJob.requested_by_user_id == user_id,
        GenerationJob.institution_id == institution_id, GenerationJob.seen_at.is_(None),
        or_(GenerationJob.status == GenerationStatus.completed.value, GenerationJob.status == GenerationStatus.failed.value),
        GenerationJob.finished_at >= _utcnow() - timedelta(days=LISTED_DAYS),
    )


async def cancel(
    session: AsyncSession, current: CurrentUser, institution_id: int | None, job_id: int
) -> GenerationJob:
    job = await find(session, current, institution_id, job_id, lock=True)
    if job.status == GenerationStatus.cancelled.value or (job.status == RUNNING and job.cancel_requested):
        return job
    if job.status not in (PENDING, RUNNING) or job.request is None:
        raise AuthError(FINISHED_MSG, 409)
    job.cancel_requested = True
    if job.status == PENDING:
        # Something may have been used before a restart put it back.
        await _cancelled(session, job, generation_service.Progress((job.input_tokens or 0, job.output_tokens or 0)).usage)
    await record_audit(
        session, "ai.generation_cancelled", actor_user_id=current.id, institution_id=institution_id,
        target=f"generation_job:{job.id}",
    )
    return job


def can_retry(job: GenerationJob) -> bool:
    return job.request is not None and (
        chapter_service.can_continue(job)
        or (job.status in (GenerationStatus.failed.value, GenerationStatus.cancelled.value) and not job.stored_count)
    )


async def again(
    session: AsyncSession, current: CurrentUser, institution_id: int | None, job_id: int
) -> tuple[GenerationRequest, dict | None]:
    """The same request once more, for ``ask``, which checks everything again
    and commits. Of whole chapters only what is left (US-136), and only once."""
    job = await find(session, current, institution_id, job_id, lock=True)
    rest = chapter_service.rest_of(job)
    if not can_retry(job):
        raise AuthError("Only a failed or cancelled request can be tried again", 409)
    try:
        return GenerationRequest(**(job.request or {})), rest
    except ValidationError:
        raise AuthError("This request can no longer be used. Fill in the form again.", 409)

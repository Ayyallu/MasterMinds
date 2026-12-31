"""Pre-exam AI question generation: validate, dedupe, store for human review."""
from __future__ import annotations

import asyncio
import math
import re
from collections import Counter
from dataclasses import dataclass, replace
from datetime import datetime, timezone

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.base import (
    GenerationResult,
    GenerationSpec,
    ProviderAuthError,
    ProviderError,
    ProviderTimeout,
    QuestionProvider,
)
from app.config import get_settings
from app.models import (
    Difficulty,
    GenerationJob,
    GlobalAdoption,
    GenerationStatus,
    Question,
    QuestionOption,
    QuestionStatus,
    QuestionVersion,
)
from app.schemas_ai import MAX_REQUEST_QUESTIONS
from app.schemas_questions import QuestionCreate
from app.services import ai_budget_service, outcome_service
from app.services.auth_service import AuthError, record_audit
from app.services.question_service import normalize_label, topics_key

_settings = get_settings()
TIME_LIMIT_SECONDS = 30 * 60  # for one request


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _sum_usage(usages: list[dict | None]) -> dict:
    """Add up numeric usage fields across the parts of a request."""
    total: dict = {}
    for usage in usages:
        for key, value in (usage or {}).items():
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                total[key] = total.get(key, 0) + value
    return total


def question_topics(
    requested: list[str] | None, declared: list[str] | None, text: str
) -> list[str]:
    """Topics to tag one generated question with.

    A generation request can list several topics; tagging every question with
    all of them made library matches wrong (a .NET question tagged
    "react native"). Prefer the topic the model says the question tests, then
    the requested topics named in the question text, and only fall back to the
    whole list when neither tells them apart.
    """
    requested = [t for t in (requested or []) if t and t.strip()]
    if len(requested) <= 1:
        return requested
    by_label = {normalize_label(t): t for t in requested}
    chosen = [by_label[n] for n in (normalize_label(d) for d in declared or []) if n in by_label]
    if chosen:
        return chosen
    haystack = f" {re.sub(r'[^a-z0-9#+.]+', ' ', text.lower())} "
    mentioned = [
        t for t in requested
        if f" {re.sub(r'[^a-z0-9#+.]+', ' ', t.lower()).strip()} " in haystack
    ]
    return mentioned or requested


def _normalize(text: str) -> str:
    return " ".join(text.strip().lower().split())


async def existing_texts(
    session: AsyncSession, institution_id: int | None, is_global: bool
) -> set[str]:
    stmt = select(QuestionVersion.text).join(
        Question, Question.id == QuestionVersion.question_id
    )
    if is_global:
        stmt = stmt.where(Question.is_global.is_(True))
    else:
        stmt = stmt.where(Question.institution_id == institution_id)
    res = await session.execute(stmt)
    texts = {_normalize(t) for (t,) in res.all()}
    if not is_global:
        # Global questions this institution already adopted count as "have".
        adopted = await session.execute(
            select(QuestionVersion.text)
            .join(
                GlobalAdoption,
                GlobalAdoption.question_version_id == QuestionVersion.id,
            )
            .where(GlobalAdoption.institution_id == institution_id)
        )
        texts |= {_normalize(t) for (t,) in adopted.all()}
    return texts


def source_tokens(parts: list[GenerationSpec]) -> int:
    """US-43: syllabus text is sent with every batch of every part; about four
    characters per token, so the budget estimate covers it."""
    from app.ai.batched import BATCH_SIZE

    total = 0
    for part in parts:
        chars = sum(len(s["text"]) + len(s["label"]) + 8 for s in part.sources)
        total += math.ceil(chars / 4) * math.ceil(part.count / BATCH_SIZE)
    return total


def _tag_source(raw: dict, sources: list[dict]) -> dict | None:
    """US-43: map the AI's "source" (S2, 2, or the label) to the section it
    came from. With one section it is implied; otherwise a candidate without a
    valid source is rejected."""
    if not sources:
        return {k: v for k, v in raw.items() if k != "source"}
    out = {k: v for k, v in raw.items() if k != "source"}
    given = str(raw.get("source") or "").strip()
    norm = given.upper().replace(" ", "")
    if norm.isdigit():
        norm = f"S{int(norm)}"
    match = next(
        (s for s in sources
         if s["code"].upper() == norm or (given and s["label"].lower() == given.lower())),
        None,
    )
    if match is None:
        if len(sources) != 1:
            return None
        match = sources[0]
    out["_source"] = match
    return out


def _tag_candidate(raw, outcome_ids: dict[str, int]) -> dict | None:
    """US-42: map the AI's Bloom's level and CO code onto the candidate. When
    the course has outcomes, a candidate without a valid level and one of the
    listed codes is rejected; otherwise the level is kept when valid. Course
    and CO ids never come from the AI itself."""
    if not isinstance(raw, dict):
        return raw
    out = {k: v for k, v in raw.items() if k not in ("co", "co_id", "bloom", "course_id")}
    bloom = outcome_service.normalize_bloom(raw.get("bloom_level", raw.get("bloom")))
    out["bloom_level"] = bloom
    out["co_id"] = None
    if outcome_ids:
        code = outcome_service.normalize_code(raw.get("co"))
        if code is not None and code.isdigit():
            code = f"CO{int(code)}"  # a bare "2" means CO2
        if bloom is None or code not in outcome_ids:
            return None
        out["co_id"] = outcome_ids[code]
    return out


async def find_prior(
    session: AsyncSession, key: str, actor_id: int, institution_id: int | None, is_global: bool
) -> GenerationJob | None:
    """The job of a repeated request. Scoped to this user and target: a key
    reused by someone else (or another college) must never return their job."""
    return await session.scalar(
        select(GenerationJob).where(
            GenerationJob.idempotency_key == key,
            GenerationJob.requested_by_user_id == actor_id,
            GenerationJob.is_global == is_global,
            GenerationJob.institution_id == institution_id
            if institution_id is not None
            else GenerationJob.institution_id.is_(None),
        )
    )


async def ask(
    session: AsyncSession,
    *,
    provider: QuestionProvider,
    institution_id: int | None,
    is_global: bool,
    actor_id: int,
    spec: GenerationSpec,
    idempotency_key: str | None = None,
    course_id: int | None = None,
    parts: list[GenerationSpec] | None = None,
    mix: dict | None = None,
    outcome_ids: dict[str, int] | None = None,
    document_id: int | None = None,
    request: dict | None = None,
    for_practice: bool = False,
    chapters=None,
) -> GenerationJob:
    """Hold the cost and save the job as waiting; nothing is sent to the AI.
    `spec` describes the whole request (its count is the total); `parts`
    (US-41) are its (type, difficulty, count) pieces. `mix` holds the request's
    mix and difficulty split for the job record, plus `label` for messages.
    `request` is what a worker needs to do it later. `chapters` (US-136) are
    the parts of a request for whole chapters. The caller commits."""
    most = MAX_REQUEST_QUESTIONS if chapters else _settings.ai_max_pool_size
    if spec.count < 1 or spec.count > most:
        raise AuthError(f"Pool size must be between 1 and {most}", 400)

    # US-37: hold the estimated cost against the college's month first. This
    # refuses (with no provider call) when the budget cannot cover it.
    from app.services import chapter_service  # it uses this module

    reservation = None
    if not is_global and institution_id is not None:
        try:
            reservation = await ai_budget_service.reserve(
                session, institution_id=institution_id, provider=provider,
                # US-136: all parts, and the tries that replace duplicates.
                count=chapters.state["limit"] if chapters else spec.count,
                extra_input_tokens=(
                    chapter_service.source_tokens(chapters) if chapters else source_tokens(parts or [spec])
                ),
            )
        except AuthError as exc:
            # US-41: the estimate covers the whole mix, and so does the refusal.
            if exc.status_code == 403 and mix and mix.get("label"):
                raise AuthError(
                    "Your college's AI budget for this month cannot cover this request "
                    f"({mix['label']}). Ask your College Admin.",
                    403,
                ) from exc
            raise

    job = GenerationJob(
        institution_id=institution_id,
        is_global=is_global,
        requested_by_user_id=actor_id,
        provider=provider.name,
        status=GenerationStatus.pending.value,
        params={
            "type": spec.question_type,
            "count": spec.count,
            "difficulty": spec.difficulty,
            "subject": spec.subject,
            "topics": spec.topics,
            "grade": spec.grade,
            "course": spec.course,
            "instructions": spec.instructions,
            **({"for_practice": True} if for_practice else {}),
            **({"outcomes": sorted(outcome_ids)} if outcome_ids else {}),
            # US-43: which syllabus sections were sent (labels and size, not text).
            **({"document_id": document_id,
                "sections": [s["label"] for s in spec.sources],
                "source_chars": sum(len(s["text"]) for s in spec.sources)} if spec.sources else {}),
            **({"document_ids": sorted({s.document_id for part in chapters.parts for s in part}),
                "chapters": chapters.titles,
                "source_chars": sum(s.chars for part in chapters.parts for s in part),
                "parts": chapters.state} if chapters else {}),
            **({"mix": mix.get("mix"), "difficulty_split": mix.get("difficulty_split")} if mix else {}),
        },
        idempotency_key=idempotency_key,
        requested_count=spec.count,
        model=provider.model,
        own_key=provider.own_key,
        course_id=None if is_global else course_id,
        request=request,
    )
    if reservation is not None:
        job.spend_month, job.reserved_inr = reservation
    session.add(job)
    await session.flush()
    return job


class Progress:
    """What one worker has received from the AI for a job so far. `before` is
    what an earlier worker had used when a restart cut it off."""

    def __init__(self, before: tuple[int, int] = (0, 0)) -> None:
        self.done = 0
        self.input_tokens, self.output_tokens = before
        self.before = before

    def add(self, received: int, usage: dict | None) -> None:
        self.done += received
        self.input_tokens += ai_budget_service._tokens(usage, "prompt_tokens", "input_tokens")
        self.output_tokens += ai_budget_service._tokens(usage, "completion_tokens", "output_tokens")

    @property
    def usage(self) -> dict:
        return {"prompt_tokens": self.input_tokens, "completion_tokens": self.output_tokens}


@dataclass
class Reply:
    results: list[tuple[GenerationSpec, GenerationResult]]
    failed_parts: list[GenerationSpec]
    error: str | None


async def call(
    provider: QuestionProvider, parts: list[GenerationSpec], progress: Progress, *, seconds: float = TIME_LIMIT_SECONDS
) -> Reply:
    """Ask the AI for each part, with bounded retries on transient failures.
    No database is used here."""
    reply = Reply([], [], None)
    last_error: Exception | None = None
    until = asyncio.get_running_loop().time() + seconds
    for n, part in enumerate(parts):
        part_result = None
        for attempt in range(_settings.ai_retry_max + 1):
            before = progress.done
            try:
                async with asyncio.timeout_at(until):
                    part_result = await provider.generate(replace(part, on_batch=progress.add))
                if progress.done == before:  # a provider without batches
                    progress.add(len(part_result.candidates), part_result.usage)
                break
            except ProviderAuthError as exc:
                # Bad key / unavailable model: retrying cannot succeed.
                last_error = exc
                break
            except TimeoutError:
                last_error = ProviderTimeout("The AI took too long to answer. Ask for fewer questions, or try again later.")
                break
            except ProviderError as exc:
                last_error = exc
                if attempt < _settings.ai_retry_max:
                    await asyncio.sleep(0.5 * (attempt + 1))  # short backoff
        if part_result is None:
            reply.failed_parts.append(part)
            if isinstance(last_error, (ProviderAuthError, ProviderTimeout)) and (
                isinstance(last_error, ProviderAuthError) or asyncio.get_running_loop().time() >= until
            ):
                reply.failed_parts.extend(parts[n + 1:])
                break
        else:
            reply.results.append((part, part_result))
    if last_error is not None:
        # Provider messages are written to be secret-free and actionable.
        reply.error = str(last_error) or type(last_error).__name__
    return reply


async def end(
    session: AsyncSession, job: GenerationJob, *, status: GenerationStatus, error: str | None, usage: dict
) -> None:
    """Finish a job that leaves no questions. Tokens already used are charged."""
    job.status = status.value
    job.error = (error or "")[:500] or None
    job.finished_at = _utcnow()
    if any(usage.values()):
        job.usage = usage
        job.budget_warning_due = await ai_budget_service.charge_job(session, job, usage)
    else:
        await ai_budget_service.release(session, job)
    await session.flush()


async def store_replies(
    session: AsyncSession,
    job: GenerationJob,
    results: list[tuple[GenerationSpec, GenerationResult]],
    *,
    spec: GenerationSpec,
    outcome_ids: dict[str, int] | None = None,
    document_id: int | None = None,
    for_practice: bool = False,
    same_type: bool = True,
    same_difficulty: bool = True,
    room: Counter | None = None,
) -> Counter:
    """Check the candidates and store the good ones for review; the counts are
    added to the job. ``room`` is how many are still wanted per (type,
    difficulty). Returns how many were stored of each."""
    seen = await existing_texts(session, job.institution_id, job.is_global)
    model = results[-1][1].model
    kept: Counter = Counter()
    by: dict[str, Counter] = {k: Counter() for k in ("type", "difficulty", "bloom", "co", "source")}
    codes = {i: c for c, i in (outcome_ids or {}).items()}
    for part, raw in ((part, raw) for part, res in results for raw in res.candidates):
        if same_type:
            # US-41: each part is held to the type (and difficulty) it asked for.
            if not isinstance(raw, dict) or raw.get("type", part.question_type) != part.question_type:
                job.rejected_count += 1
                continue
            if same_difficulty:
                raw = {**raw, "difficulty": part.difficulty}
        tagged = _tag_candidate(raw, outcome_ids or {})
        if tagged is not None:
            tagged = _tag_source(tagged, part.sources)
        if tagged is None:
            job.rejected_count += 1
            continue
        source = tagged.pop("_source", None)
        try:
            validated = QuestionCreate(**tagged)
        except (ValidationError, TypeError):
            job.rejected_count += 1
            continue
        if for_practice and validated.difficulty == Difficulty.hard:
            job.rejected_count += 1  # US-133
            continue
        norm = _normalize(validated.text)
        if norm in seen:
            job.duplicate_count += 1
            continue
        kind = (validated.type.value, validated.difficulty.value)
        if room is not None and kept[kind] >= room[kind]:
            continue
        seen.add(norm)
        await _store_candidate(
            session,
            institution_id=job.institution_id,
            is_global=job.is_global,
            actor_id=job.requested_by_user_id,
            data=validated,
            provider_name=job.provider,
            model=model,
            job_id=job.id,
            spec=spec,
            course_id=job.course_id,
            source_document_id=source.get("document_id", document_id) if source else None,
            source_section=source["label"] if source else None,
            for_practice=for_practice,
        )
        job.stored_count += 1
        kept[kind] += 1
        by["type"][kind[0]] += 1
        by["difficulty"][kind[1]] += 1
        if source:
            by["source"][source.get("group") or source["label"]] += 1
        if validated.bloom_level:
            by["bloom"][validated.bloom_level.value] += 1
        if validated.co_id:
            by["co"][codes[validated.co_id]] += 1

    before = job.params or {}
    job.params = {**before, **{
        f"stored_by_{k}": dict(Counter(before.get(f"stored_by_{k}", {})) + counts)
        for k, counts in by.items() if counts or k in ("type", "difficulty")
    }}
    return kept


async def complete(session: AsyncSession, job: GenerationJob, *, error: str | None, usage: dict) -> None:
    """Finish a job that left questions, and charge it."""
    job.error = (error or "")[:500] or None
    job.status = GenerationStatus.completed.value
    # Usage/cost metadata only — never secrets or full prompts.
    job.usage = usage or None
    job.finished_at = _utcnow()
    # US-36: tokens and INR cost on the job; add the cost to the college's month.
    # US-38: the router sends the 80% warning after the commit when this is set.
    job.budget_warning_due = await ai_budget_service.charge_job(session, job, usage)
    await record_audit(
        session,
        "ai.generation_completed",
        actor_user_id=job.requested_by_user_id,
        institution_id=job.institution_id,
        detail={
            "stored": job.stored_count,
            "rejected": job.rejected_count,
            "duplicate": job.duplicate_count,
            "input_tokens": job.input_tokens,
            "output_tokens": job.output_tokens,
            "cost_inr": None if job.cost_inr is None else str(job.cost_inr),
        },
    )
    await session.flush()


async def settle(
    session: AsyncSession,
    job: GenerationJob,
    reply: Reply,
    progress: Progress,
    *,
    spec: GenerationSpec,
    parts: list[GenerationSpec] | None = None,
    mix: dict | None = None,
    outcome_ids: dict[str, int] | None = None,
    document_id: int | None = None,
    for_practice: bool = False,
) -> GenerationJob:
    """Check and store what the AI sent, and charge it. The caller holds the
    job's row and commits, so a job leaves its questions once or not at all."""
    parts = parts or [spec]
    results, failed_parts = reply.results, reply.failed_parts
    job.done_count = progress.done
    if not results:
        await end(session, job, status=GenerationStatus.failed, error=reply.error, usage=progress.usage)
        await record_audit(
            session,
            "ai.generation_failed",
            actor_user_id=job.requested_by_user_id,
            institution_id=job.institution_id,
            detail={"provider": job.provider},
        )
        return job

    split_given = bool(mix and mix.get("difficulty_split"))
    await store_replies(
        session, job, results, spec=spec, outcome_ids=outcome_ids, document_id=document_id,
        for_practice=for_practice, same_type=len(parts) > 1 or split_given, same_difficulty=split_given,
    )
    job.model = results[-1][1].model
    received = sum(len(res.candidates) for _, res in results)
    error = None
    if failed_parts:
        missing = ", ".join(f"{p.count} {p.question_type} ({p.difficulty})" for p in failed_parts)
        error = f"Some parts could not be generated: {missing}"
    elif received < job.requested_count:
        error = f"The AI made {received} of {job.requested_count} questions."
    usage = _sum_usage([res.usage for _, res in results] + [
        {"prompt_tokens": progress.before[0], "completion_tokens": progress.before[1]} if any(progress.before) else None
    ])
    await complete(session, job, error=error, usage=usage)
    return job


async def _store_candidate(
    session: AsyncSession,
    *,
    institution_id: int | None,
    is_global: bool,
    actor_id: int | None,
    data: QuestionCreate,
    provider_name: str,
    model: str,
    job_id: int,
    spec: GenerationSpec | None = None,
    course_id: int | None = None,
    source_document_id: int | None = None,
    source_section: str | None = None,
    for_practice: bool = False,
) -> None:
    question = Question(
        institution_id=None if is_global else institution_id,
        is_global=is_global,
        created_by_user_id=actor_id,
        allowed_in_practice=for_practice,
    )
    session.add(question)
    await session.flush()

    version = QuestionVersion(
        question_id=question.id,
        version_no=1,
        type=data.type.value,
        text=data.text,
        explanation=data.explanation,
        difficulty=data.difficulty.value,
        marks=data.marks,
        bloom_level=data.bloom_level.value if data.bloom_level else None,
        co_id=data.co_id,
        # US-40: candidates are tagged with the course the job was for.
        course_id=data.course_id or course_id,
        topic_id=data.topic_id,
        objective_id=data.objective_id,
        grade_level_id=data.grade_level_id,
        term_id=data.term_id,
        numerical_answer=data.numerical_answer,
        numerical_tolerance=data.numerical_tolerance,
        # Classification from the request (authoritative), else the candidate.
        subject=normalize_label((spec.subject if spec else None) or data.subject),
        grade_label=normalize_label((spec.grade if spec else None) or data.grade, 64),
        topics_key=topics_key(
            question_topics((spec.topics if spec else None) or data.topics, data.topics, data.text)
        ),
        source=f"ai:{provider_name}:{model}",
        # Candidates always require human review before use.
        status=QuestionStatus.in_review.value,
        created_by_user_id=actor_id,
        generation_job_id=job_id,
        source_document_id=source_document_id,
        source_section=source_section,
    )
    session.add(version)
    await session.flush()
    for idx, opt in enumerate(data.options):
        session.add(
            QuestionOption(
                question_version_id=version.id,
                text=opt.text,
                is_correct=opt.is_correct,
                order_index=idx,
            )
        )

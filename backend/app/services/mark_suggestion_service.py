"""US-113: suggested marks for written answers. Staff see them; a person gives
every mark (``marking_service.mark_answer``), so a suggestion never changes a
score, and the answer still needs marking.

Only answers of attempts that started while the college had this turned on are
sent, because only those students were told before they began (owner decision
2026-12-30): the attempt's snapshot carries ``ai_marking``.
"""
from __future__ import annotations

import asyncio

from sqlalchemy import delete, select, text as sql
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai import marking as ai
from app.ai.base import ProviderError, ProviderTimeout
from app.db import EXAM_LOCK
from app.models import (
    DESCRIPTIVE_TYPES, AttemptAnswer, AttemptStatus, CourseOffering, Exam, ExamAttempt, ExamQuestion,
    GenerationJob, GenerationStatus, Institution, MarkSuggestion, QuestionVersion,
)
from app.services import ai_job_service, ai_key_service, scoring_service
from app.services.auth_service import AuthError, record_audit

MOST = 200  # answers in one request
_CHUNK = 8  # suggestions appear on the marking page a few at a time

OFF_MSG = "AI mark suggestions are not turned on for this college"
NO_MODEL_MSG = "Add a model answer in the question bank for next time"
PICTURE_MSG = "This question has a picture, which is not sent to the AI"
NOTHING_MSG = "There is no answer that needs a suggestion"
NOT_TOLD_MSG = "Students were not told about AI before this exam, so their answers are not sent"
BUSY_MSG = "Suggestions for this question are already being made"


# --- The college's choice -----------------------------------------------------

async def _college(session: AsyncSession, institution_id: int, *, lock: bool = False) -> Institution:
    inst = await session.get(Institution, institution_id, with_for_update=lock or None, populate_existing=lock)
    if inst is None:
        raise AuthError("College not found", 404)
    return inst


async def settings(session: AsyncSession, institution_id: int) -> dict:
    inst = await _college(session, institution_id)
    active = await ai_key_service.active(session, institution_id)
    return {"enabled": inst.ai_marking_enabled, "provider": active["provider"], "model": active["model"]}


async def set_enabled(session: AsyncSession, institution_id: int, actor_id: int, enabled: bool) -> dict:
    inst = await _college(session, institution_id, lock=True)
    if inst.ai_marking_enabled != enabled:
        inst.ai_marking_enabled = enabled
        await record_audit(
            session, "ai.marking_turned_on" if enabled else "ai.marking_turned_off",
            actor_user_id=actor_id, institution_id=institution_id,
        )
    return await settings(session, institution_id)


async def with_written(session: AsyncSession, exam_ids: list[int]) -> set[int]:
    """Those of the exams that have a short-answer or essay question."""
    if not exam_ids:
        return set()
    return set(await session.scalars(
        select(ExamQuestion.exam_id).join(QuestionVersion, ExamQuestion.question_version_id == QuestionVersion.id)
        .where(ExamQuestion.exam_id.in_(exam_ids), QuestionVersion.type.in_(DESCRIPTIVE_TYPES)).distinct()
    ))


# --- The marking page ---------------------------------------------------------

async def _jobs(session: AsyncSession, institution_id: int, exam_id: int) -> dict[int, GenerationJob]:
    """The latest request of each question of this exam."""
    rows = await session.scalars(
        select(GenerationJob).where(
            GenerationJob.institution_id == institution_id, GenerationJob.kind == "marking",
            GenerationJob.params["exam_id"].as_integer() == exam_id,
        ).order_by(GenerationJob.id)
    )
    return {job.params["version_id"]: job for job in rows}


def _why_not(question: QuestionVersion) -> str | None:
    if question.image_id is not None:
        return PICTURE_MSG
    return None if (question.model_answer or "").strip() else NO_MODEL_MSG


async def add_to_queue(session: AsyncSession, institution_id: int, exam_id: int, queue: dict) -> None:
    """What the marking page needs, on top of ``marking_service.marking_queue``."""
    inst = await _college(session, institution_id)
    queue["ai_marking"] = inst.ai_marking_enabled
    if not inst.ai_marking_enabled or not queue["questions"]:
        return
    saved = {
        (attempt_id, version_id): s for s, attempt_id, version_id in (await session.execute(
            select(MarkSuggestion, AttemptAnswer.attempt_id, AttemptAnswer.question_version_id)
            .join(AttemptAnswer, AttemptAnswer.id == MarkSuggestion.answer_id)
            .join(ExamAttempt, ExamAttempt.id == AttemptAnswer.attempt_id)
            .where(ExamAttempt.exam_id == exam_id)
        )).all()
    }
    told = await _told(session, exam_id)
    jobs = await _jobs(session, institution_id, exam_id)
    for q in queue["questions"]:
        version = await session.get(QuestionVersion, q["version_id"])
        waiting = 0
        for a in q["answers"]:
            s = saved.get((a["attempt_id"], q["version_id"]))
            a["suggestion"] = s and {
                "marks": s.marks, "covered": s.covered, "missing": s.missing, "check_closely": s.check_closely,
            }
            waiting += a["marks_awarded"] is None and s is None and not a["corrected"] and a["attempt_id"] in told
        job = jobs.get(q["version_id"])
        reason = _why_not(version)
        if reason is None and not waiting:
            reason = NOT_TOLD_MSG if q["needs_marking"] and not told else NOTHING_MSG
        q["suggest"] = {
            "waiting": 0 if reason else min(waiting, MOST),
            "reason": reason,
            "running": job is not None and job.status == GenerationStatus.running.value,
            "error": job.error if job is not None else None,
        }


async def _told(session: AsyncSession, exam_id: int) -> set[int]:
    return set((await session.scalars(select(ExamAttempt.id).where(
        ExamAttempt.exam_id == exam_id, ExamAttempt.snapshot["ai_marking"].as_boolean().is_(True)
    ))).all())


# --- Asking -------------------------------------------------------------------

async def start(
    session: AsyncSession, institution_id: int, exam_id: int, version_id: int, actor_id: int, provider
) -> tuple[GenerationJob, list[int]]:
    """Hold the cost for the unmarked answers of one question. The caller
    commits and runs ``suggest`` in the background."""
    if not (await _college(session, institution_id)).ai_marking_enabled:
        raise AuthError(OFF_MSG, 403)
    exam = await scoring_service._load_exam(session, institution_id, exam_id)
    if exam.results_published:
        raise AuthError("Results are published", 409)
    question = await session.scalar(
        select(QuestionVersion).join(ExamQuestion, ExamQuestion.question_version_id == QuestionVersion.id)
        .where(ExamQuestion.exam_id == exam_id, QuestionVersion.id == version_id,
               QuestionVersion.type.in_(DESCRIPTIVE_TYPES))
    )
    if question is None:
        raise AuthError("Question not found in this exam", 404)
    if reason := _why_not(question):
        raise AuthError(reason, 409)
    if session.bind.dialect.name == "postgresql":  # two people asking at once pay once
        await session.execute(sql("SELECT pg_advisory_xact_lock(1113, :v)"), {"v": exam_id})
    job = (await _jobs(session, institution_id, exam_id)).get(version_id)
    if job is not None and job.status == GenerationStatus.running.value:
        raise AuthError(BUSY_MSG, 409)
    rows = (await session.execute(
        select(AttemptAnswer.id, AttemptAnswer.answer, AttemptAnswer.attempt_id)
        .join(ExamAttempt, ExamAttempt.id == AttemptAnswer.attempt_id)
        .outerjoin(MarkSuggestion, MarkSuggestion.answer_id == AttemptAnswer.id)
        .where(
            ExamAttempt.exam_id == exam_id, AttemptAnswer.question_version_id == version_id,
            ExamAttempt.status.in_([AttemptStatus.submitted.value, AttemptStatus.expired.value]),
            AttemptAnswer.marks_awarded.is_(None), MarkSuggestion.answer_id.is_(None),
        ).order_by(AttemptAnswer.id)
    )).all()
    rows = [r for r in rows if scoring_service.answer_text(r.answer).strip()]
    corrected = await scoring_service.corrected_attempt_ids(session, [r.attempt_id for r in rows])
    rows = [r for r in rows if r.attempt_id not in corrected]
    told = await _told(session, exam_id)
    allowed = [r for r in rows if r.attempt_id in told][:MOST]
    if not allowed:
        raise AuthError(NOT_TOLD_MSG if rows else NOTHING_MSG, 409)
    offering = await session.get(CourseOffering, exam.course_offering_id) if exam.course_offering_id else None
    job = await ai_job_service.start(
        session, kind="marking", institution_id=institution_id, actor_id=actor_id, provider=provider,
        count=len(allowed), course_id=(offering.course_id if offering else None) or exam.course_id,
        tokens=ai.tokens(question.text, question.model_answer,
                         [scoring_service.answer_text(r.answer) for r in allowed]),
        params={"exam_id": exam_id, "version_id": version_id},
    )
    await record_audit(
        session, "ai.marks_requested", actor_user_id=actor_id, institution_id=institution_id,
        target=f"exam:{exam_id}", detail={"version_id": version_id, "answers": len(allowed)},
    )
    return job, [r.id for r in allowed]


async def suggest(maker: async_sessionmaker[AsyncSession], provider, job_id: int, answer_ids: list[int]) -> None:
    """The background part. Each finished group is kept, whatever follows."""
    usage = {"prompt_tokens": 0, "completion_tokens": 0}
    done, errors = 0, []
    async with maker() as session:
        job = await session.get(GenerationJob, job_id)
        exam_id = job.params["exam_id"]
        question = await session.get(QuestionVersion, job.params["version_id"])
        answers = [
            (i, scoring_service.answer_text(a)) for i, a in (await session.execute(
                select(AttemptAnswer.id, AttemptAnswer.answer).where(AttemptAnswer.id.in_(answer_ids))
                .order_by(AttemptAnswer.id)
            )).all()
        ]

    async def one(client, item: tuple[int, str], used: dict) -> tuple[int, dict]:
        reply = await ai_job_service.ask(
            provider, client, usage=used,
            **ai.request(question.text, question.model_answer, question.marks, item[1]),
        )
        return item[0], ai.parse(reply, question.marks, item[1])

    try:
        async with asyncio.timeout(ai_job_service.TIME_LIMIT_SECONDS):
            for at in range(0, len(answers), _CHUNK):
                results = await ai_job_service.ask_each(provider, answers[at:at + _CHUNK], one, usage)
                bad = [r for r in results if isinstance(r, BaseException)]
                errors += bad
                async with maker() as session:
                    stored = await _store(session, exam_id, [r for r in results if not isinstance(r, BaseException)])
                    await session.commit()
                if stored is None:
                    break  # published or turned off meanwhile
                done += stored
                if len(bad) == len(results):
                    break  # the AI does not work now: ask no more
    except TimeoutError:
        errors.append(ProviderTimeout("The AI took too long"))
    except Exception as exc:
        errors.append(exc if isinstance(exc, ProviderError) else ProviderError("The AI could not be used"))
    async with maker() as session:
        job = await ai_job_service.running(session, job_id)
        if job is None:
            return
        error = None
        if errors:
            missing = len(answers) - done
            error = f"{missing} of {len(answers)} answers got no suggestion. {errors[0]}" if done else str(errors[0])
        await ai_job_service.finish(session, job, usage=usage, error=error, ok=done > 0 or not errors)


async def _store(session: AsyncSession, exam_id: int, found: list[tuple[int, dict]]) -> int | None:
    exam = await session.get(Exam, exam_id, with_for_update=EXAM_LOCK)
    if exam is None or exam.results_published:
        return None
    if not (await _college(session, exam.institution_id)).ai_marking_enabled:
        return None
    open_ids = set((await session.scalars(
        select(AttemptAnswer.id).where(
            AttemptAnswer.id.in_([i for i, _ in found]), AttemptAnswer.marks_awarded.is_(None)
        )
    )).all())
    rows = [MarkSuggestion(answer_id=i, **s) for i, s in found if i in open_ids]
    session.add_all(rows)
    await session.flush()
    return len(rows)


async def suggested_marks(session: AsyncSession, answer_id: int) -> int | None:
    return await session.scalar(select(MarkSuggestion.marks).where(MarkSuggestion.answer_id == answer_id))


async def forget(session: AsyncSession, exam_id: int) -> None:
    """When results are published."""
    answers = select(AttemptAnswer.id).join(ExamAttempt, ExamAttempt.id == AttemptAnswer.attempt_id).where(
        ExamAttempt.exam_id == exam_id)
    await session.execute(delete(MarkSuggestion).where(MarkSuggestion.answer_id.in_(answers))
                          .execution_options(synchronize_session=False))

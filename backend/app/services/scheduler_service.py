"""Clock-driven exam transitions without traffic (US-20).

Exams move scheduled -> live -> closed on the clock, and "after close" exams
publish their results the moment they close (US-01). Request paths already do
this lazily; this tick does it on time even when nobody opens the exam.

Safe to run from several places at once (every API instance's loop and an
external cron calling the tick endpoint): each exam is claimed with
``FOR UPDATE SKIP LOCKED`` in its own transaction and ``release_if_due``
re-checks under the row lock, so a transition and its audit happen once.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db import EXAM_LOCK
from app.models import AttemptStatus, Exam, ExamAttempt, ExamStatus, ResultReleaseRule
from app.services import (
    ai_budget_service, audit_service, chat_budget_service, chat_thread_service, notification_service, paper_import_service,
    practice_service, question_report_service,
)

logger = logging.getLogger("masterminds.scheduler")

# Bounded work per tick; the next tick picks up the rest.
MAX_EXAMS_PER_TICK = 200
MAX_ATTEMPTS_PER_TICK = 1000


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _maker() -> async_sessionmaker[AsyncSession]:
    from app.db import SessionLocal

    return _sessionmaker or SessionLocal


_sessionmaker: async_sessionmaker[AsyncSession] | None = None


def use_sessionmaker(maker: async_sessionmaker[AsyncSession] | None) -> None:
    """Point the scheduler at another database (tests)."""
    global _sessionmaker
    _sessionmaker = maker


async def _candidate_exam_ids(maker, now: datetime) -> list[int]:
    from app.services.exam_service import time_transition_due

    async with maker() as session:
        res = await session.execute(
            select(Exam)
            .where(
                or_(
                    Exam.status.in_([ExamStatus.scheduled.value, ExamStatus.live.value]),
                    # Closed but not yet released (after_close), or released
                    # while open and still to be marked published.
                    (Exam.status == ExamStatus.closed.value)
                    & (
                        (Exam.result_release_rule == ResultReleaseRule.after_close.value)
                        | Exam.results_published.is_(True)
                    ),
                )
            )
            .order_by(Exam.id)
        )
        moves, releases = [], []
        for exam in res.scalars():
            if time_transition_due(exam, now):
                moves.append(exam.id)
            elif (
                exam.status == ExamStatus.closed.value
                and exam.result_release_rule == ResultReleaseRule.after_close.value
                and not exam.results_published
            ):
                # US-11: these may wait days for marking, so clock moves go first.
                releases.append(exam.id)
            if len(moves) >= MAX_EXAMS_PER_TICK:
                break
        return (moves + releases)[:MAX_EXAMS_PER_TICK]


async def _process_exam(maker, exam_id: int, now: datetime) -> bool:
    """Apply due transitions to one exam. False if another worker holds it."""
    from app.services.scoring_service import release_if_due

    async with maker() as session:
        res = await session.execute(
            select(Exam).where(Exam.id == exam_id).with_for_update(skip_locked=True, **EXAM_LOCK)
        )
        exam = res.scalar_one_or_none()
        if exam is None:
            return False
        before = (exam.status, exam.results_published)
        await release_if_due(session, exam, now)
        changed = (exam.status, exam.results_published) != before
        await session.commit()
        return changed


async def _submit_expired_attempts(maker, now: datetime) -> int:
    """Submit in-progress attempts whose own deadline has passed."""
    from app.services.attempt_service import _finalize_if_expired

    async with maker() as session:
        res = await session.execute(
            select(ExamAttempt)
            .where(
                ExamAttempt.status == AttemptStatus.in_progress.value,
                ExamAttempt.deadline_at < now,
            )
            .order_by(ExamAttempt.id)
            .limit(MAX_ATTEMPTS_PER_TICK)
            .with_for_update(skip_locked=True)
        )
        count = 0
        for attempt in res.scalars().all():
            _finalize_if_expired(attempt, now)
            if attempt.status != AttemptStatus.in_progress.value:
                count += 1
        await session.commit()
        return count


async def run_tick(
    now: datetime | None = None,
    maker: async_sessionmaker[AsyncSession] | None = None,
) -> dict:
    """One pass over everything that is due. Never raises for one bad exam."""
    now = now or _utcnow()
    maker = maker or _maker()
    changed = 0
    failed = 0
    for exam_id in await _candidate_exam_ids(maker, now):
        try:
            if await _process_exam(maker, exam_id, now):
                changed += 1
        except Exception:  # keep going; the next tick retries this exam
            failed += 1
            logger.exception("scheduler: exam %s failed", exam_id)
    attempts = await _submit_expired_attempts(maker, now)
    try:
        released = await ai_budget_service.release_stale_reservations(maker, now)
    except Exception:  # never let the AI sweep stop exam processing
        released = 0
        logger.exception("scheduler: releasing stale AI reservations failed")
    try:
        released += await chat_budget_service.sweep(maker, now)
    except Exception:
        logger.exception("scheduler: clearing old chatbot questions failed")
    try:
        await chat_thread_service.sweep(maker, now)
    except Exception:
        logger.exception("scheduler: deleting old chats failed")
    try:
        await paper_import_service.sweep(maker, now)
    except Exception:
        logger.exception("scheduler: deleting old question papers failed")
    try:
        await practice_service.sweep(maker, now)
    except Exception:
        logger.exception("scheduler: deleting old practice failed")
    try:
        await question_report_service.sweep(maker, now)
    except Exception:
        logger.exception("scheduler: deleting old question reports failed")
    try:
        purged = await audit_service.purge_old_events(maker, now)
    except Exception:  # retention must never stop exam processing
        purged = 0
        logger.exception("scheduler: purging old audit events failed")
    if purged:
        logger.info("scheduler: %d audit event(s) older than the retention window deleted", purged)
    try:
        # Notices queued by this tick are stamped after `now`, so send with the later clock.
        emailed = await notification_service.deliver_pending(maker, max(now, datetime.now(timezone.utc)))
        await notification_service.deliver_push(maker, max(now, datetime.now(timezone.utc)))
    except Exception:  # email must never stop exam processing
        emailed = 0
        logger.exception("scheduler: sending notifications failed")
    if changed or attempts or failed or released:
        logger.info(
            "scheduler: %d exam(s) advanced, %d attempt(s) submitted, %d failed, "
            "%d AI reservation(s) released",
            changed, attempts, failed, released,
        )
    return {
        "exams_advanced": changed,
        "attempts_submitted": attempts,
        "exams_failed": failed,
        "ai_reservations_released": released,
        "audit_events_purged": purged,
        "notifications_sent": emailed,
    }


async def run_forever(interval_seconds: float) -> None:
    """Background loop for one API instance; cancelled on shutdown."""
    while True:
        try:
            await run_tick()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("scheduler: tick failed")
        await asyncio.sleep(interval_seconds)

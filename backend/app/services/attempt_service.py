"""Student attempt engine: snapshots, autosave, server-authoritative timing."""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    ANSWER_TEXT_LIMITS,
    DESCRIPTIVE_TYPES,
    AttemptAnswer,
    AttemptStatus,
    Exam,
    ExamAttempt,
    ExamQuestion,
    ExamStatus,
    Institution,
    InstitutionMembership,
    UserStatus,
)
from app.numbers import parse_bounded
from app.schemas import CurrentUser
from app.services import question_image_service
from app.services.exam_audience import student_can_take
from app.services.exam_service import is_practice
from app.services.auth_service import AuthError, record_audit
from app.services.question_service import load_questions, mark_shown


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


async def _eligible(
    session: AsyncSession, current: CurrentUser, exam: Exam
) -> None:
    res = await session.execute(
        select(InstitutionMembership).where(
            InstitutionMembership.user_id == current.id,
            InstitutionMembership.institution_id == exam.institution_id,
            InstitutionMembership.status == UserStatus.active.value,
        )
    )
    if res.scalars().first() is None or exam.institution_id not in current.institution_ids:
        # institution_ids only contains ACTIVE institutions (disabled ones drop out).
        raise AuthError("Not eligible for this exam", 403)
    # US-49: a student in this college, not staff here who studies elsewhere.
    if "student" not in current.roles_by_institution.get(exam.institution_id, []):
        raise AuthError("Not eligible for this exam", 403)
    if not await student_can_take(session, exam, current.id):
        raise AuthError("You are not registered for this exam's course", 403)


def entry_closed(exam: Exam, now: datetime) -> bool:
    """US-03: a new attempt may start only within the late-entry limit after the
    start (0 = any time in the window). Resuming an attempt is not affected."""
    return bool(exam.late_entry_minutes and exam.start_at) and now > (
        _aware(exam.start_at) + timedelta(minutes=exam.late_entry_minutes)
    )


def _available(exam: Exam, now: datetime) -> None:
    if exam.status not in (ExamStatus.scheduled.value, ExamStatus.live.value):
        raise AuthError("Exam is not open", 409)
    if exam.start_at and now < _aware(exam.start_at):
        raise AuthError("Exam has not started", 409)
    if exam.end_at and now > _aware(exam.end_at):
        raise AuthError("Exam window has closed", 409)
    if entry_closed(exam, now):
        raise AuthError(
            f"Late entry closed {exam.late_entry_minutes} minutes after the exam started", 409
        )


def can_start(exam: Exam, now: datetime, attempts_made: int) -> bool:
    """What the student is offered; the same rules as ``start_or_resume``."""
    try:
        _available(exam, now)
    except AuthError:
        return False
    return is_practice(exam) or attempts_made < exam.attempt_limit


async def _build_snapshot(session: AsyncSession, exam: Exam) -> dict:
    res = await session.execute(
        select(ExamQuestion)
        .where(ExamQuestion.exam_id == exam.id)
        .order_by(ExamQuestion.order_index)
    )
    eqs = list(res.scalars().all())
    rng = random.Random()
    if exam.randomize:
        rng.shuffle(eqs)

    loaded = await load_questions(session, [eq.question_version_id for eq in eqs])
    questions = []
    for eq in eqs:
        v, options = loaded[eq.question_version_id]
        option_ids = [o.id for o in options]
        if exam.randomize:
            rng.shuffle(option_ids)
        questions.append(
            {
                "version_id": v.id,
                "type": v.type,
                "marks": v.marks,
                "option_order": option_ids,
            }
        )
    return {
        "randomize": exam.randomize,
        "duration_minutes": exam.duration_minutes,
        "marking": {"negative_marking": exam.negative_marking},
        "questions": questions,
    }


def _finalize_if_expired(attempt, now: datetime) -> None:
    if attempt.status == AttemptStatus.in_progress.value and now > _aware(
        attempt.deadline_at
    ):
        attempt.status = AttemptStatus.submitted.value
        attempt.auto_submitted = True
        attempt.submitted_at = _aware(attempt.deadline_at)


async def start_or_resume(
    session: AsyncSession, current: CurrentUser, exam_id: int
):
    exam = await session.get(Exam, exam_id)
    if exam is None:
        raise AuthError("Exam not found", 404)
    await _eligible(session, current, exam)
    # Serialize concurrent "Start" clicks for the same student + exam so a
    # double-click can never create two attempts.
    await _advisory_lock(session, 7001, exam_id * 1_000_003 + current.id)
    now = _utcnow()

    # Resume an existing in-progress attempt (same snapshot) if present.
    existing = await session.execute(
        select(ExamAttempt)
        .where(
            ExamAttempt.exam_id == exam_id,
            ExamAttempt.student_user_id == current.id,
        )
        .order_by(ExamAttempt.attempt_no.desc())
    )
    attempts = list(existing.scalars().all())
    for a in attempts:
        _finalize_if_expired(a, now)
    in_progress = next(
        (a for a in attempts if a.status == AttemptStatus.in_progress.value), None
    )
    if in_progress is not None:
        return in_progress

    # New attempt — enforce availability and attempt limit.
    _available(exam, now)
    # US-106: practice tests may be taken again as often as the window allows.
    if not is_practice(exam) and len(attempts) >= exam.attempt_limit:
        raise AuthError("Attempt limit reached", 403)

    snapshot = await _build_snapshot(session, exam)
    if is_practice(exam):
        await mark_shown(session, [q["version_id"] for q in snapshot["questions"]])
    # US-17: extra time lengthens this student's attempt and lets it run past
    # the exam's end time by the same number of minutes.
    from app.services.accommodation_service import effective_percent, extra_minutes

    extra = extra_minutes(exam.duration_minutes, await effective_percent(session, exam, current.id))
    if extra:
        snapshot["extra_minutes"] = extra
    institution = await session.get(Institution, exam.institution_id)
    if institution.ai_marking_enabled and not is_practice(exam) and any(
        q["type"] in DESCRIPTIVE_TYPES for q in snapshot["questions"]
    ):
        snapshot["ai_marking"] = True  # US-113: this student was told before starting
    deadline = now + timedelta(minutes=exam.duration_minutes + extra)
    if exam.end_at and _aware(exam.end_at) + timedelta(minutes=extra) < deadline:
        deadline = _aware(exam.end_at) + timedelta(minutes=extra)

    attempt = ExamAttempt(
        exam_id=exam_id,
        institution_id=exam.institution_id,
        student_user_id=current.id,
        attempt_no=len(attempts) + 1,
        status=AttemptStatus.in_progress.value,
        snapshot=snapshot,
        started_at=now,
        deadline_at=deadline,
    )
    session.add(attempt)
    await record_audit(
        session, "attempt.started", actor_user_id=current.id,
        institution_id=exam.institution_id, target=str(exam_id),
    )
    await session.flush()
    return attempt


async def _advisory_lock(session: AsyncSession, key1: int, key2: int) -> None:
    """Transaction-scoped lock (PostgreSQL). No-op on other databases (tests)."""
    if session.bind.dialect.name == "postgresql":
        await session.execute(
            text("SELECT pg_advisory_xact_lock(:a, :b)"),
            {"a": key1, "b": key2 % 2_147_483_647},
        )


async def _load_owned_attempt(
    session: AsyncSession, current: CurrentUser, attempt_id: int, *, lock: bool = False
):
    # lock=True takes a row lock (SELECT ... FOR UPDATE) so concurrent autosaves
    # and submits on one attempt run one at a time instead of racing.
    attempt = await session.get(
        ExamAttempt, attempt_id, with_for_update=lock, populate_existing=lock
    )
    if attempt is None or attempt.student_user_id != current.id:
        raise AuthError("Attempt not found", 404)
    return attempt


async def get_view(session: AsyncSession, current: CurrentUser, attempt_id: int):
    attempt = await _load_owned_attempt(session, current, attempt_id)
    _finalize_if_expired(attempt, _utcnow())
    return attempt


async def save_answer(
    session: AsyncSession,
    current: CurrentUser,
    attempt_id: int,
    question_version_id: int,
    answer_in,
):
    attempt = await _load_owned_attempt(session, current, attempt_id, lock=True)
    _finalize_if_expired(attempt, _utcnow())
    if attempt.status != AttemptStatus.in_progress.value:
        raise AuthError("Attempt is no longer open for answers", 409)

    snap_q = next(
        (q for q in attempt.snapshot["questions"] if q["version_id"] == question_version_id),
        None,
    )
    if snap_q is None:
        raise AuthError("Question not part of this attempt", 400)

    payload = _validate_answer(snap_q, answer_in)

    res = await session.execute(
        select(AttemptAnswer).where(
            AttemptAnswer.attempt_id == attempt_id,
            AttemptAnswer.question_version_id == question_version_id,
        )
    )
    row = res.scalar_one_or_none()
    if row is None:
        row = AttemptAnswer(
            attempt_id=attempt_id,
            question_version_id=question_version_id,
            answer=payload,
            answer_version=1,
        )
        session.add(row)
    else:
        # Idempotent/concurrent-safe: last write wins, version advances.
        row.answer = payload
        row.answer_version += 1
    await session.flush()
    return row


def _validate_answer(snap_q: dict, answer_in) -> dict:
    if snap_q["type"] in DESCRIPTIVE_TYPES:
        # US-11: kept as typed; an empty text clears the answer.
        if answer_in.text is None:
            raise AuthError("text required", 400)
        limit = ANSWER_TEXT_LIMITS[snap_q["type"]]
        if len(answer_in.text) > limit:
            raise AuthError(f"Answers to this question can be up to {limit:,} characters", 400)
        return {"text": answer_in.text}
    if snap_q["type"] == "numerical":
        if answer_in.numerical_value is None:
            raise AuthError("numerical_value required", 400)
        value = str(answer_in.numerical_value).strip()
        if value == "":
            return {"numerical_value": ""}  # student cleared the answer
        if parse_bounded(value) is None:
            raise AuthError("Enter a number (e.g. 3.14)", 400)
        return {"numerical_value": value}
    allowed = set(snap_q["option_order"])
    selected = list(dict.fromkeys(answer_in.selected_option_ids or []))
    for oid in selected:
        if oid not in allowed:
            raise AuthError("Selected option is not part of this question", 400)
    if snap_q["type"] == "single_mcq" and len(selected) > 1:
        raise AuthError("Single-answer question allows one selection", 400)
    return {"selected_option_ids": selected}


async def submit(session: AsyncSession, current: CurrentUser, attempt_id: int):
    attempt = await _load_owned_attempt(session, current, attempt_id, lock=True)
    now = _utcnow()
    _finalize_if_expired(attempt, now)
    # Idempotent: a completed attempt returns unchanged, never duplicated.
    if attempt.status != AttemptStatus.in_progress.value:
        return attempt
    attempt.status = AttemptStatus.submitted.value
    attempt.submitted_at = now
    await record_audit(
        session, "attempt.submitted", actor_user_id=current.id,
        institution_id=attempt.institution_id, target=str(attempt.exam_id),
    )
    exam = await session.get(Exam, attempt.exam_id)
    if exam is not None and is_practice(exam):
        # US-106: a practice attempt is scored at once; its result needs no publishing.
        from app.services.scoring_service import score_attempt

        await score_attempt(session, attempt, actor_id=None)
    return attempt


async def build_output(session: AsyncSession, attempt) -> dict:
    """Assemble the student-facing attempt view. Answer keys are never included."""
    answers_res = await session.execute(
        select(AttemptAnswer).where(AttemptAnswer.attempt_id == attempt.id)
    )
    saved = {a.question_version_id: a.answer for a in answers_res.scalars().all()}

    loaded = await load_questions(session, [q["version_id"] for q in attempt.snapshot["questions"]])
    questions = []
    for q in attempt.snapshot["questions"]:
        v, rows = loaded[q["version_id"]]
        by_id = {o.id: o for o in rows}
        options = [
            question_image_service.with_image({"id": oid, "text": by_id[oid].text}, by_id[oid])
            for oid in q["option_order"]
            if oid in by_id
        ]
        questions.append(
            question_image_service.with_image(
                {
                    "question_version_id": q["version_id"],
                    "type": q["type"],
                    "text": v.text,
                    "marks": q["marks"],
                    "options": options,
                    "answer": saved.get(q["version_id"]),
                },
                v,
            )
        )

    now = _utcnow()
    remaining = max(0, int((_aware(attempt.deadline_at) - now).total_seconds()))
    exam = await session.get(Exam, attempt.exam_id)
    return {
        "id": attempt.id,
        "exam_id": attempt.exam_id,
        # US-106: a practice attempt's result opens straight after submitting.
        "practice": exam is not None and is_practice(exam),
        "status": attempt.status,
        "attempt_no": attempt.attempt_no,
        "started_at": attempt.started_at,
        "deadline_at": attempt.deadline_at,
        "submitted_at": attempt.submitted_at,
        "seconds_remaining": remaining if attempt.status == "in_progress" else 0,
        "questions": questions,
    }

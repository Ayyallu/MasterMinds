"""Deterministic scoring, result release, corrections and reporting."""
from __future__ import annotations

import csv
import io
from datetime import date, datetime, timezone
from decimal import Decimal, DecimalException

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import EXAM_LOCK
from app.models import (
    DESCRIPTIVE_TYPES,
    AttemptAnswer,
    AttemptScore,
    AttemptStatus,
    Enrollment,
    Exam,
    ExamAttempt,
    ExamQuestion,
    Institution,
    ExamStatus,
    InstitutionMembership,
    QuestionVersion,
    ResultReleaseRule,
    ScoreHistory,
    User,
)
from app.services import certificate_service, notification_service, question_image_service
from app.services.question_service import Loaded, load_questions
from app.services.auth_service import AuthError, record_audit


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _numeric_match(student: str, answer: str, tol: str | None) -> bool:
    # Decimal (not float) so a tolerance boundary is exact: 3.13 vs 3.14 ± 0.01
    # must match. Binary floats make |3.13 - 3.14| slightly larger than 0.01.
    try:
        s, a = Decimal(str(student).strip()), Decimal(str(answer).strip())
        t = Decimal(str(tol).strip()) if tol not in (None, "") else Decimal(0)
        if not (s.is_finite() and a.is_finite() and t.is_finite()):
            return False
        return abs(s - a) <= abs(t)
    except (DecimalException, TypeError, ValueError):
        # DecimalException includes Overflow: an extreme stored value must
        # score as wrong, never crash scoring for the whole exam.
        return str(student).strip() == str(answer).strip()


def answer_text(answer: dict | None) -> str:
    """US-11: what a student wrote for a short-answer or essay question."""
    text = (answer or {}).get("text")
    return text if isinstance(text, str) else ""


def _score_descriptive(snap_q: dict, row: AttemptAnswer | None) -> dict:
    """US-11: the staff mark, never negative. A blank answer scores 0 and
    needs no marking; a written one needs a mark before results go out."""
    answered = bool(answer_text(row.answer if row else None).strip())
    mark = row.marks_awarded if (row is not None and answered) else None
    awarded = mark or 0
    return {
        "version_id": snap_q["version_id"],
        "marks": snap_q["marks"],
        "awarded": awarded,
        "correct": mark is not None and awarded == snap_q["marks"],
        "answered": answered,
        "needs_marking": answered and mark is None,
    }


def _score_question(snap_q: dict, question: Loaded, answer: dict | None, negative: bool) -> dict:
    marks = snap_q["marks"]
    qtype = snap_q["type"]
    version = question.version

    if qtype == "numerical":
        student_val = (answer or {}).get("numerical_value")
        answered = student_val is not None and str(student_val) != ""
        correct = answered and _numeric_match(
            student_val, version.numerical_answer or "", version.numerical_tolerance
        )
    else:
        correct_ids = {o.id for o in question.options if o.is_correct}
        selected = set((answer or {}).get("selected_option_ids", []))
        answered = bool(selected)
        # Single/true-false and multi-select all share exact-match semantics;
        # multi-select is all-or-nothing by default.
        correct = answered and selected == correct_ids

    if correct:
        awarded = marks
    elif answered and negative:
        awarded = -marks
    else:
        awarded = 0
    return {
        "version_id": snap_q["version_id"],
        "marks": marks,
        "awarded": awarded,
        "correct": bool(correct),
        "answered": bool(answered),
    }


async def _questions_of(session: AsyncSession, attempts: list[ExamAttempt]) -> dict[int, Loaded]:
    """The questions, with their keys, that these attempts were given."""
    return await load_questions(
        session, {q["version_id"] for a in attempts for q in a.snapshot["questions"]}
    )


async def score_attempt(
    session: AsyncSession,
    attempt: ExamAttempt,
    *,
    actor_id: int | None,
    reason: str | None = None,
    kind: str | None = None,
    questions: dict[int, Loaded] | None = None,
) -> AttemptScore:
    """``questions`` saves loading them again for every attempt of an exam."""
    if questions is None:
        questions = await _questions_of(session, [attempt])
    negative = bool(attempt.snapshot.get("marking", {}).get("negative_marking"))
    answers_res = await session.execute(
        select(AttemptAnswer).where(AttemptAnswer.attempt_id == attempt.id)
    )
    answers = {a.question_version_id: a for a in answers_res.scalars().all()}

    breakdown = []
    total = awarded = 0
    for snap_q in attempt.snapshot["questions"]:
        row = answers.get(snap_q["version_id"])
        if snap_q["type"] in DESCRIPTIVE_TYPES:
            # US-11: staff marks live on the answer, so re-scoring keeps them.
            line = _score_descriptive(snap_q, row)
        else:
            line = _score_question(
                snap_q, questions[snap_q["version_id"]], row.answer if row else None, negative
            )
        breakdown.append(line)
        total += line["marks"]
        awarded += line["awarded"]
    awarded = max(0, awarded)  # never below zero overall

    res = await session.execute(
        select(AttemptScore).where(AttemptScore.attempt_id == attempt.id)
    )
    score = res.scalar_one_or_none()
    if score is None:
        score = AttemptScore(
            attempt_id=attempt.id,
            exam_id=attempt.exam_id,
            institution_id=attempt.institution_id,
            student_user_id=attempt.student_user_id,
            total_marks=total,
            awarded_marks=awarded,
            score_version=1,
            breakdown=breakdown,
            scored_by_user_id=actor_id,
            scored_at=_utcnow(),
        )
        session.add(score)
        # US-125: what went wrong in a practice test joins the student's mistakes.
        from app.services import practice_service

        await practice_service.remember_test(session, attempt, breakdown, questions)
    else:
        score.total_marks = total
        score.awarded_marks = awarded
        score.score_version += 1
        score.breakdown = breakdown
        score.scored_by_user_id = actor_id
        score.scored_at = _utcnow()

    session.add(
        ScoreHistory(
            attempt_id=attempt.id,
            score_version=score.score_version,
            total_marks=total,
            awarded_marks=awarded,
            breakdown=breakdown,
            reason=reason,
            kind=kind,
            scored_by_user_id=actor_id,
        )
    )
    await session.flush()
    return score


async def unmarked_by_attempt(session: AsyncSession, exam_id: int) -> dict[int, int]:
    """US-11: written short-answer and essay answers without a staff mark, per
    finished attempt of the exam."""
    res = await session.execute(
        select(AttemptAnswer.attempt_id, AttemptAnswer.answer)
        .join(ExamAttempt, ExamAttempt.id == AttemptAnswer.attempt_id)
        .join(QuestionVersion, QuestionVersion.id == AttemptAnswer.question_version_id)
        .where(
            ExamAttempt.exam_id == exam_id,
            ExamAttempt.status.in_([AttemptStatus.submitted.value, AttemptStatus.expired.value]),
            QuestionVersion.type.in_(DESCRIPTIVE_TYPES),
            AttemptAnswer.marks_awarded.is_(None),
        )
    )
    out: dict[int, int] = {}
    for attempt_id, answer in res.all():
        if answer_text(answer).strip():
            out[attempt_id] = out.get(attempt_id, 0) + 1
    return out


async def has_descriptive(session: AsyncSession, exam_id: int) -> bool:
    """US-11: the exam's paper has a short-answer or essay question."""
    found = await session.scalar(
        select(ExamQuestion.id)
        .join(QuestionVersion, QuestionVersion.id == ExamQuestion.question_version_id)
        .where(ExamQuestion.exam_id == exam_id, QuestionVersion.type.in_(DESCRIPTIVE_TYPES))
        .limit(1)
    )
    return found is not None


def needs_marking_message(count: int) -> str:
    if count == 1:
        return "1 answer still needs marking. Mark it before publishing the results."
    return f"{count} answers still need marking. Mark them before publishing the results."


async def release_if_due(
    session: AsyncSession, exam: Exam, now: datetime | None = None
) -> bool:
    """Sync the clock-driven status and apply the "after close" release rule.

    For an exam whose rule is ``after_close``, the moment it is closed every
    attempt still open is finalised, all attempts are scored from their frozen
    snapshots, and the results are published — no admin action needed. A
    ``manual`` exam is left for an Institution Admin to publish.
    Returns True when results were published by this call.
    """
    from app.services.attempt_service import _finalize_if_expired
    from app.services.exam_service import sync_time_status, time_transition_due

    now = now or _utcnow()
    if time_transition_due(exam, now):
        # Lock the row and re-read it so that concurrent requests and
        # scheduler instances apply a transition (and its audit) exactly once.
        await _lock_exam(session, exam)
    before = exam.status
    sync_time_status(exam, now)
    if before in (ExamStatus.scheduled.value, ExamStatus.live.value) and exam.status in (
        ExamStatus.closed.value, ExamStatus.published.value,
    ):
        # The window ended on the clock (US-20): submit what is still open.
        res = await session.execute(
            select(ExamAttempt).where(
                ExamAttempt.exam_id == exam.id,
                ExamAttempt.status == AttemptStatus.in_progress.value,
            ).order_by(ExamAttempt.id).with_for_update()
        )
        submitted = 0
        for attempt in res.scalars().all():
            _finalize_if_expired(attempt, now)
            if attempt.status == AttemptStatus.in_progress.value:
                if _aware(attempt.deadline_at) > now:
                    # US-17: a student with extra time keeps writing until their
                    # own deadline; the scheduler submits it then.
                    continue
                attempt.status = AttemptStatus.submitted.value
                attempt.auto_submitted = True
                attempt.submitted_at = now
            submitted += 1
        await record_audit(
            session, "exam.closed", actor_user_id=None,
            institution_id=exam.institution_id, target=str(exam.id),
            detail={"automatic": True, "auto_submitted_attempts": submitted},
        )
    if (
        exam.result_release_rule != ResultReleaseRule.after_close.value
        or exam.results_published
        or exam.status != ExamStatus.closed.value
    ):
        return False
    if await _must_wait(session, exam.id, now):
        return False  # may take days (US-11), so nothing is locked to find out
    # Once more under the lock: only one of several requests releases.
    await _lock_exam(session, exam)
    if exam.results_published or exam.status != ExamStatus.closed.value:
        return False
    res = await session.execute(
        select(ExamAttempt).where(ExamAttempt.exam_id == exam.id)
        .order_by(ExamAttempt.id).with_for_update()
    )
    attempts = list(res.scalars().all())
    for attempt in attempts:
        _finalize_if_expired(attempt, now)
    if any(a.status == AttemptStatus.in_progress.value and _aware(a.deadline_at) > now for a in attempts):
        return False  # US-17: wait for students still writing with extra time
    for attempt in attempts:
        if attempt.status == AttemptStatus.in_progress.value:
            # Every open attempt's deadline is capped at the exam's end time,
            # which has passed; one closed early is submitted as of now.
            attempt.status = AttemptStatus.submitted.value
            attempt.auto_submitted = True
            attempt.submitted_at = now
    if await unmarked_by_attempt(session, exam.id):
        return False  # US-11: wait until staff have marked every written answer
    corrected = await corrected_attempt_ids(session, [a.id for a in attempts])
    questions = await _questions_of(session, attempts)
    scored = 0
    for attempt in attempts:
        if (
            attempt.status in (AttemptStatus.submitted.value, AttemptStatus.expired.value)
            and attempt.id not in corrected  # never undo a manual correction
        ):
            await score_attempt(session, attempt, actor_id=None, questions=questions)
            scored += 1
    exam.status = ExamStatus.published.value
    exam.results_published = True
    exam.results_published_by_user_id = None
    exam.results_published_at = now
    await record_audit(
        session, "results.published", actor_user_id=None,
        institution_id=exam.institution_id, target=str(exam.id),
        detail={"automatic": True, "rule": "after_close", "scored_attempts": scored},
    )
    await _forget_suggestions(session, exam.id)
    await certificate_service.sync(session, exam, actor_id=None)
    await notification_service.results_published(session, exam)
    return True


async def _lock_exam(session: AsyncSession, exam: Exam) -> None:
    """Lock and re-read the exam, keeping what this request has changed."""
    await session.flush()
    await session.refresh(exam, with_for_update=EXAM_LOCK)


async def _must_wait(session: AsyncSession, exam_id: int, now: datetime) -> bool:
    """Somebody is still writing, or a written answer still needs a mark."""
    writing = await session.scalar(
        select(ExamAttempt.id).where(
            ExamAttempt.exam_id == exam_id,
            ExamAttempt.status == AttemptStatus.in_progress.value,
            ExamAttempt.deadline_at > now,
        ).limit(1)
    )
    return writing is not None or bool(await unmarked_by_attempt(session, exam_id))


async def _forget_suggestions(session: AsyncSession, exam_id: int) -> None:
    from app.services.mark_suggestion_service import forget  # imports this module

    await forget(session, exam_id)


async def _load_exam(
    session: AsyncSession, institution_id: int, exam_id: int, *, lock: bool = False
) -> Exam:
    """``lock`` when the exam or its scores are about to change. Always lock
    the exam before its attempts, or two requests can block each other."""
    exam = await session.get(
        Exam, exam_id, with_for_update=EXAM_LOCK if lock else None, populate_existing=lock
    )
    if exam is None or exam.institution_id != institution_id:
        raise AuthError("Exam not in this institution", 404)
    await release_if_due(session, exam)
    return exam


async def score_exam(
    session: AsyncSession, institution_id: int, exam_id: int, actor_id: int
) -> dict:
    exam = await _load_exam(session, institution_id, exam_id, lock=True)
    if exam.results_published:
        raise AuthError(
            "Results already published; use a correction instead of re-scoring", 409
        )
    res = await session.execute(
        select(ExamAttempt).where(
            ExamAttempt.exam_id == exam_id,
            ExamAttempt.status.in_(
                [AttemptStatus.submitted.value, AttemptStatus.expired.value]
            ),
        ).order_by(ExamAttempt.id).with_for_update()
    )
    attempts = list(res.scalars().all())
    # Re-scoring must never silently undo a manual correction (US-09).
    corrected = await corrected_attempt_ids(session, [a.id for a in attempts])
    questions = await _questions_of(session, attempts)
    for a in attempts:
        if a.id not in corrected:
            await score_attempt(session, a, actor_id=actor_id, questions=questions)
    await record_audit(
        session, "exam.scored", actor_user_id=actor_id,
        institution_id=institution_id, target=str(exam_id),
        detail={"attempts": len(attempts) - len(corrected), "kept_corrections": len(corrected)},
    )
    return {"scored_attempts": len(attempts) - len(corrected), "kept_corrections": len(corrected)}


STILL_WRITING = (
    "Some students are still writing with extra time. "
    "Publish the results once their attempts end."
)


async def extended_attempts_open(session: AsyncSession, exam: Exam) -> int:
    """US-17: in-progress attempts still inside their own (extended) deadline."""
    from app.services.attempt_service import _finalize_if_expired

    now = _utcnow()
    rows = (await session.scalars(select(ExamAttempt).where(
        ExamAttempt.exam_id == exam.id, ExamAttempt.status == AttemptStatus.in_progress.value,
    ).order_by(ExamAttempt.id).with_for_update())).all()
    for a in rows:
        _finalize_if_expired(a, now)
    return sum(1 for a in rows if a.status == AttemptStatus.in_progress.value)


async def _score_missing(session: AsyncSession, exam: Exam, actor_id: int) -> int:
    """Score the finished attempts that have no score yet: nobody pressed
    Score, or the attempt ended (extra time) after it was pressed. Without a
    score the student could never see a published result."""
    attempts = list((await session.scalars(
        select(ExamAttempt).where(
            ExamAttempt.exam_id == exam.id,
            ExamAttempt.status.in_(_DONE),
            ~select(AttemptScore.id).where(AttemptScore.attempt_id == ExamAttempt.id).exists(),
        ).order_by(ExamAttempt.id).with_for_update()
    )).all())
    questions = await _questions_of(session, attempts)
    for attempt in attempts:
        await score_attempt(session, attempt, actor_id=actor_id, questions=questions)
    return len(attempts)


async def publish_results(
    session: AsyncSession, institution_id: int, exam_id: int, actor_id: int
) -> Exam:
    exam = await _load_exam(session, institution_id, exam_id, lock=True)
    if exam.results_published:
        return exam  # idempotent
    # Whatever the release rule, results are released only once the exam has
    # closed: publishing while students can still sit it would leak scores and
    # leave the exam's status contradicting its results.
    if exam.status not in (
        ExamStatus.closed.value, ExamStatus.results_pending.value
    ):
        raise AuthError(
            "Results can be published only after the exam closes. "
            "Wait for the end time or close the exam first.",
            409,
        )
    if await extended_attempts_open(session, exam):
        raise AuthError(STILL_WRITING, 409)
    unmarked = sum((await unmarked_by_attempt(session, exam.id)).values())
    if unmarked:
        raise AuthError(needs_marking_message(unmarked), 409)
    scored = await _score_missing(session, exam, actor_id)
    exam.status = ExamStatus.published.value
    exam.results_published = True
    exam.results_published_by_user_id = actor_id
    exam.results_published_at = _utcnow()
    await record_audit(
        session, "results.published", actor_user_id=actor_id,
        institution_id=institution_id, target=str(exam_id),
        detail={"scored_attempts": scored},
    )
    await _forget_suggestions(session, exam.id)
    await certificate_service.sync(session, exam, actor_id=actor_id)
    await notification_service.results_published(session, exam)
    return exam


async def correct_score(
    session: AsyncSession,
    institution_id: int,
    attempt_id: int,
    actor_id: int,
    awarded_marks: int,
    reason: str,
) -> AttemptScore:
    # Locked, the exam first, so that neither scoring nor publishing at the
    # same moment misses the correction.
    found = await session.get(ExamAttempt, attempt_id)
    if found is None or found.institution_id != institution_id:
        raise AuthError("Attempt not found", 404)
    exam = await session.get(Exam, found.exam_id, with_for_update=EXAM_LOCK, populate_existing=True)
    attempt = await session.get(ExamAttempt, attempt_id, with_for_update=True, populate_existing=True)
    res = await session.execute(
        select(AttemptScore).where(AttemptScore.attempt_id == attempt_id)
    )
    score = res.scalar_one_or_none()
    if score is None:
        raise AuthError("Attempt has not been scored yet", 409)
    if (await unmarked_by_attempt(session, attempt.exam_id)).get(attempt_id):
        # US-11: a correction fixes the final score, so marking comes first.
        raise AuthError("Mark every answer of this attempt before correcting its score", 409)
    if not 0 <= awarded_marks <= score.total_marks:
        raise AuthError(
            f"Corrected marks must be between 0 and {score.total_marks}", 400
        )
    previous = score.awarded_marks
    score.awarded_marks = awarded_marks
    score.score_version += 1
    score.scored_by_user_id = actor_id
    score.scored_at = _utcnow()
    session.add(
        ScoreHistory(
            attempt_id=attempt_id,
            score_version=score.score_version,
            total_marks=score.total_marks,
            awarded_marks=awarded_marks,
            breakdown=score.breakdown,
            reason=reason,
            scored_by_user_id=actor_id,
        )
    )
    await record_audit(
        session, "score.corrected", actor_user_id=actor_id,
        institution_id=institution_id, target=str(attempt_id),
        detail={"previous": previous, "awarded": awarded_marks, "reason": reason},
    )
    await session.flush()
    await certificate_service.sync(session, exam, actor_id=actor_id, student_id=attempt.student_user_id)
    return score


async def corrected_attempt_ids(session: AsyncSession, attempt_ids: list[int]) -> set[int]:
    """Attempts with a manual correction. Corrections are the only score
    changes that carry a reason; automatic scoring never sets one."""
    if not attempt_ids:
        return set()
    res = await session.execute(
        select(ScoreHistory.attempt_id)
        .where(ScoreHistory.attempt_id.in_(attempt_ids), ScoreHistory.reason.is_not(None))
        .distinct()
    )
    return set(res.scalars().all())


async def score_history(session: AsyncSession, institution_id: int, attempt_id: int) -> dict:
    """Every score an attempt has had, oldest first, with who and why."""
    attempt = await session.get(ExamAttempt, attempt_id)
    if attempt is None or attempt.institution_id != institution_id:
        raise AuthError("Attempt not found", 404)
    res = await session.execute(
        select(ScoreHistory, User.full_name)
        .outerjoin(User, User.id == ScoreHistory.scored_by_user_id)
        .where(ScoreHistory.attempt_id == attempt_id)
        .order_by(ScoreHistory.score_version, ScoreHistory.id)
    )
    entries, previous = [], None
    for h, by_name in res.all():
        created = h.created_at if h.created_at.tzinfo else h.created_at.replace(tzinfo=timezone.utc)
        entries.append({
            "score_version": h.score_version,
            "kind": "correction" if h.reason else (h.kind or "automatic"),
            "previous_marks": previous,
            "awarded_marks": h.awarded_marks,
            "total_marks": h.total_marks,
            "reason": h.reason,
            "by_user_id": h.scored_by_user_id,
            "by_name": by_name,
            "at": created.isoformat(),
        })
        previous = h.awarded_marks
    inst = await session.get(Institution, institution_id)
    return {
        "attempt_id": attempt_id,
        "exam_id": attempt.exam_id,
        "time_zone": inst.time_zone if inst else "UTC",
        "entries": entries,
    }


PRACTICE_NOT_DONE = "Submit this practice test to see your result"
_DONE = (AttemptStatus.submitted.value, AttemptStatus.expired.value)


async def score_practice_attempts(session: AsyncSession, exam: Exam, attempts: list[ExamAttempt]) -> None:
    """US-106: finish and score a student's practice attempts whose time ran
    out (submit scores at once; an attempt that expired is scored here)."""
    from app.services.attempt_service import _finalize_if_expired
    from app.services.exam_service import is_practice

    if not is_practice(exam) or not attempts:
        return
    now = _utcnow()
    for a in attempts:
        _finalize_if_expired(a, now)
    scored = set((await session.scalars(
        select(AttemptScore.attempt_id).where(AttemptScore.attempt_id.in_([a.id for a in attempts]))
    )).all())
    for a in attempts:
        if a.status in _DONE and a.id not in scored:
            await score_attempt(session, a, actor_id=None)


def answered_question(
    found: Loaded | None, qtype: str, order: list[int], given: dict, outcome: dict, version_id: int, *, with_key: bool,
) -> dict:
    """One question that is scored at once, as its student sees it afterwards.
    ``with_key`` only for practice, once this student's answer is final."""
    version = found.version if found else None
    rows = {o.id: o for o in found.options} if found else {}
    selected = set(given.get("selected_option_ids") or [])
    options = []
    for oid in order:
        if oid not in rows:
            continue
        item = {"id": oid, "text": rows[oid].text, "selected": oid in selected}
        if with_key:
            item["is_correct"] = bool(rows[oid].is_correct)
        options.append(question_image_service.with_image(item, rows[oid]))
    line = {
        "version_id": version_id,
        "type": qtype,
        "text": version.text if version else "",
        "options": options,
        "your_answer": given.get("numerical_value") or None,
        "answered": bool(selected) or bool(given.get("numerical_value")),
        "marks": outcome["marks"],
        "awarded": outcome["awarded"],
        "correct": outcome["correct"],
    }
    if with_key:
        line["correct_answer"] = version.numerical_answer if version else None
        line["tolerance"] = version.numerical_tolerance if version else None
        line["explanation"] = version.explanation if version else None
    return question_image_service.with_image(line, version)


async def student_result(
    session: AsyncSession, student_id: int, attempt_id: int
) -> dict:
    from app.services.exam_service import is_practice

    attempt = await session.get(ExamAttempt, attempt_id)
    if attempt is None or attempt.student_user_id != student_id:
        raise AuthError("Attempt not found", 404)
    exam = await session.get(Exam, attempt.exam_id)
    await release_if_due(session, exam)
    # US-106 (owner decision 2026-12-29): a practice test's result is the
    # student's own straight after they submit, with the correct answers and
    # explanations. This is the only place a key reaches a student, and only
    # for their own finished practice attempt.
    practice = is_practice(exam)
    if practice:
        await score_practice_attempts(session, exam, [attempt])
        if attempt.status not in _DONE:
            raise AuthError(PRACTICE_NOT_DONE, 403)
    elif not exam.results_published:
        raise AuthError("Results are not released yet", 403)
    res = await session.execute(
        select(AttemptScore).where(AttemptScore.attempt_id == attempt_id)
    )
    score = res.scalar_one_or_none()
    if score is None:
        raise AuthError("No score available", 404)
    # Per question: the outcome, the question as the student saw it and their
    # own response (owner decision 2026-12-22). Never the correct answer, the
    # explanation, which options are correct or the numerical key, except for
    # a finished practice attempt (above).
    outcome = {b["version_id"]: b for b in (score.breakdown or [])}
    answers = {
        a.question_version_id: a
        for a in (await session.scalars(
            select(AttemptAnswer).where(AttemptAnswer.attempt_id == attempt_id)
        )).all()
    }
    questions = []
    snap_qs = (attempt.snapshot or {}).get("questions") or [
        {"version_id": vid, "option_order": []} for vid in outcome
    ]
    loaded = await load_questions(session, {sq["version_id"] for sq in snap_qs})
    for sq in snap_qs:
        vid = sq["version_id"]
        b = outcome.get(vid)
        if b is None:
            continue
        found = loaded.get(vid)
        version = found.version if found else None
        row = answers.get(vid)
        given = (row.answer if row else None) or {}
        order = sq.get("option_order") or sorted(o.id for o in found.options) if found else []
        qtype = version.type if version else sq.get("type")
        if qtype in DESCRIPTIVE_TYPES:
            # US-11: their own words, the marks and the comment; never the
            # model answer (not even in a practice test, which has none).
            # US-12: the question's own image, if any.
            written = answer_text(given)
            questions.append(question_image_service.with_image({
                "version_id": vid,
                "type": qtype,
                "text": version.text if version else "",
                "options": [],
                "your_answer": written or None,
                "answered": bool(written.strip()),
                "marks": b["marks"],
                "awarded": b["awarded"],
                "correct": b["correct"],
                "comment": row.mark_comment if row else None,
            }, version))
            continue
        questions.append(answered_question(found, qtype, order, given, b, vid, with_key=practice))
    from app.services.question_report_service import with_reports  # US-129

    questions = await with_reports(session, student_id, attempt.institution_id, questions)
    return {
        "attempt_id": attempt_id,
        "exam_id": attempt.exam_id,
        "exam_title": exam.title,
        "practice": practice,
        "attempt_no": attempt.attempt_no,
        "total_marks": score.total_marks,
        "awarded_marks": score.awarded_marks,
        # US-130: only for a skill test.
        "skill_test": await certificate_service.for_result(session, exam, score),
        "questions": questions,
    }


async def exam_report(
    session: AsyncSession, institution_id: int, exam_id: int
) -> dict:
    exam = await _load_exam(session, institution_id, exam_id)
    att_res = await session.execute(
        select(ExamAttempt, User.full_name, InstitutionMembership.register_number)
        .join(User, User.id == ExamAttempt.student_user_id)
        .outerjoin(
            InstitutionMembership,
            (InstitutionMembership.user_id == ExamAttempt.student_user_id)
            & (InstitutionMembership.institution_id == institution_id),
        )
        .where(ExamAttempt.exam_id == exam_id)
        .order_by(User.full_name, ExamAttempt.attempt_no)
    )
    att_rows = att_res.all()
    attempts = [a for a, _, _ in att_rows]
    names = {a.id: (n, r) for a, n, r in att_rows}
    score_res = await session.execute(
        select(AttemptScore).where(AttemptScore.exam_id == exam_id)
    )
    scores = {s.attempt_id: s for s in score_res.scalars().all()}
    corrected = await corrected_attempt_ids(session, list(scores))
    unmarked = await unmarked_by_attempt(session, exam_id)

    rows = []
    for a in attempts:
        s = scores.get(a.id)
        rows.append(
            {
                "student_user_id": a.student_user_id,
                "student_name": names[a.id][0],
                "register_number": names[a.id][1],
                "attempt_id": a.id,
                "attempt_no": a.attempt_no,
                "status": a.status,
                "awarded_marks": s.awarded_marks if s else None,
                "total_marks": s.total_marks if s else None,
                "corrected": a.id in corrected,
                # US-11: written answers still to mark; the score is provisional.
                "needs_marking": unmarked.get(a.id, 0),
            }
        )
    completed = sum(
        1 for a in attempts
        if a.status in (AttemptStatus.submitted.value, AttemptStatus.expired.value)
    )
    distribution = [r["awarded_marks"] for r in rows if r["awarded_marks"] is not None]
    absentees = await _absentees(session, exam, {a.student_user_id for a in attempts})
    held = exam.status in HELD_STATUSES
    return {
        "exam_id": exam_id,
        "exam_title": exam.title,
        "exam_status": exam.status,
        "results_published": exam.results_published,
        "participants": len(attempts),
        "completed": completed,
        "needs_marking": sum(unmarked.values()),
        "has_descriptive": await has_descriptive(session, exam_id),
        "score_distribution": distribution,
        "rows": rows,
        # Gap #8: students the exam is aimed at who never started it. Before the
        # exam is held they are "not started yet", afterwards "absent".
        "held": held,
        "expected": len({a.student_user_id for a in attempts}) + len(absentees),
        "absentees": absentees,
        "marksheet": await _marksheet(session, exam, rows, absentees),
    }


HELD_STATUSES = (
    ExamStatus.closed.value,
    ExamStatus.results_pending.value,
    ExamStatus.published.value,
    ExamStatus.archived.value,
)


async def _absentees(session: AsyncSession, exam: Exam, attempted: set[int]) -> list[dict]:
    """Students the exam is aimed at (same rule as the scheduled-exam email) with no attempt."""
    missing = await notification_service.exam_student_ids(session, exam) - attempted
    if not missing:
        return []
    res = await session.execute(
        select(User.id, User.full_name, InstitutionMembership.register_number)
        .outerjoin(
            InstitutionMembership,
            (InstitutionMembership.user_id == User.id)
            & (InstitutionMembership.institution_id == exam.institution_id),
        )
        .where(User.id.in_(missing))
    )
    out = [{"student_user_id": uid, "student_name": name, "register_number": roll} for uid, name, roll in res.all()]
    return sorted(out, key=lambda r: ((r["register_number"] or "").lower(), (r["student_name"] or "").lower()))


async def _marksheet(session: AsyncSession, exam: Exam, rows: list[dict], absentees: list[dict]) -> dict:
    """Gap #8: one line per student (best scored attempt, ties to the latest), by roll number."""
    from app.models import Course, CourseOffering

    offering = await session.get(CourseOffering, exam.course_offering_id) if exam.course_offering_id else None
    course_id = (offering.course_id if offering else None) or getattr(exam, "course_id", None)
    course = await session.get(Course, course_id) if course_id else None
    college = await session.get(Institution, exam.institution_id)
    best: dict[int, dict] = {}
    for r in rows:
        cur = best.get(r["student_user_id"])
        if cur is None:
            best[r["student_user_id"]] = r
            continue
        if r["awarded_marks"] is not None and (
            cur["awarded_marks"] is None or r["awarded_marks"] >= cur["awarded_marks"]
        ):
            best[r["student_user_id"]] = r
    lines = []
    for r in best.values():
        if r["awarded_marks"] is not None:
            status = "present"
        elif r["status"] == AttemptStatus.in_progress.value:
            status = "writing"
        else:
            status = "not_scored"
        lines.append({"student_user_id": r["student_user_id"], "student_name": r["student_name"],
                      "register_number": r["register_number"], "awarded_marks": r["awarded_marks"],
                      "status": status})
    lines += [{**a, "awarded_marks": None, "status": "absent"} for a in absentees]
    lines.sort(key=lambda r: ((r["register_number"] or "").lower(), (r["student_name"] or "").lower()))
    total = (exam.frozen_snapshot or {}).get("total_marks")
    return {
        "college_name": college.name if college else None,
        "course_code": course.code if course else None,
        "course_name": course.name if course else None,
        "offering_name": offering.name if offering else None,
        "exam_type": exam.exam_type,
        "start_at": exam.start_at.isoformat() if exam.start_at else None,
        "time_zone": exam.timezone,
        "total_marks": total,
        "rows": lines,
    }


def report_to_csv(report: dict) -> str:
    # Names and roll numbers are chosen by students at self-registration, so
    # guard them against spreadsheet formula injection like the audit export.
    from app.services.audit_service import _cell

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        ["student_name", "register_number", "attempt_no", "status",
         "awarded_marks", "total_marks", "student_user_id"]
    )
    for r in report["rows"]:
        writer.writerow(
            [_cell(r["student_name"]), _cell(r["register_number"]), r["attempt_no"], _cell(r["status"]),
             r["awarded_marks"], r["total_marks"], r["student_user_id"]]
        )
    # Gap #8: students who never started are listed too.
    label = "absent" if report.get("held") else "not_started"
    for a in report.get("absentees", []):
        writer.writerow(
            [_cell(a["student_name"]), _cell(a["register_number"]), "", label, "", "", a["student_user_id"]]
        )
    return buf.getvalue()


async def enrollment_census(
    session: AsyncSession, institution_id: int, census: date
) -> dict:
    """Census rule: an enrollment counts if it began on/before the census date
    and had not ended before it (ended_at is null or after the census date)."""
    res = await session.execute(
        select(Enrollment).where(Enrollment.institution_id == institution_id)
    )
    count = 0
    for e in res.scalars().all():
        started = _aware(e.created_at).date()
        ended = _aware(e.ended_at).date() if e.ended_at else None
        if started <= census and (ended is None or ended > census):
            count += 1
    return {"institution_id": institution_id, "census_date": census.isoformat(),
            "active_enrollments": count}

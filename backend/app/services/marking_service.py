"""US-11: staff mark short-answer and essay answers.

A mark lives on the answer row (`attempt_answers.marks_awarded`), so scoring
again keeps it. Each mark change scores the attempt again and adds a
`score_history` row of kind "marking". Results wait until every written answer
has a mark (`scoring_service.unmarked_by_attempt`).
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models import (
    DESCRIPTIVE_TYPES,
    AttemptAnswer,
    AttemptScore,
    AttemptStatus,
    ExamAttempt,
    ExamQuestion,
    InstitutionMembership,
    QuestionVersion,
    User,
)
from app.services import mark_suggestion_service, question_image_service, scoring_service
from app.services.auth_service import AuthError, record_audit

PUBLISHED = "Results are published. Change the score with a correction instead."
CORRECTED = "This attempt's score was corrected. Change it with another correction."
NOT_ANSWERED = "The student did not answer this question, so it scores 0."
NOT_DESCRIPTIVE = "Only short-answer and essay answers are marked by hand"
STILL_OPEN = "The student is still writing this attempt"


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).isoformat()


async def marking_queue(session: AsyncSession, institution_id: int, exam_id: int) -> dict:
    """Written answers of finished attempts, grouped by question in paper order,
    with the model answer (staff only) and the student as the report shows them."""
    exam = await scoring_service._load_exam(session, institution_id, exam_id)
    pinned = (await session.execute(
        select(QuestionVersion)
        .join(ExamQuestion, ExamQuestion.question_version_id == QuestionVersion.id)
        .where(ExamQuestion.exam_id == exam_id)
        .order_by(ExamQuestion.order_index, ExamQuestion.id)
    )).scalars().all()
    numbered = [(no, v) for no, v in enumerate(pinned, start=1) if v.type in DESCRIPTIVE_TYPES]
    corrected: set[int] = set()
    by_version: dict[int, list[dict]] = {v.id: [] for _, v in numbered}
    if numbered:
        marker = aliased(User)
        res = await session.execute(
            select(AttemptAnswer, ExamAttempt, User.full_name, InstitutionMembership.register_number,
                   marker.full_name)
            .join(ExamAttempt, ExamAttempt.id == AttemptAnswer.attempt_id)
            .join(User, User.id == ExamAttempt.student_user_id)
            .outerjoin(
                InstitutionMembership,
                (InstitutionMembership.user_id == ExamAttempt.student_user_id)
                & (InstitutionMembership.institution_id == institution_id),
            )
            .outerjoin(marker, marker.id == AttemptAnswer.marked_by_user_id)
            .where(
                ExamAttempt.exam_id == exam_id,
                ExamAttempt.status.in_([AttemptStatus.submitted.value, AttemptStatus.expired.value]),
                AttemptAnswer.question_version_id.in_(list(by_version)),
            )
        )
        rows = res.all()
        corrected = await scoring_service.corrected_attempt_ids(session, list({a.id for _, a, _, _, _ in rows}))
        for ans, attempt, name, roll, marked_by in rows:
            written = scoring_service.answer_text(ans.answer)
            if not written.strip():
                continue  # blank: scores 0, nothing to mark
            by_version[ans.question_version_id].append({
                "attempt_id": attempt.id,
                "attempt_no": attempt.attempt_no,
                "student_user_id": attempt.student_user_id,
                "student_name": name,
                "register_number": roll,
                "answer": written,
                "marks_awarded": ans.marks_awarded,
                "comment": ans.mark_comment,
                "marked_by_name": marked_by,
                "marked_at": _iso(ans.marked_at),
                "corrected": attempt.id in corrected,
            })
    questions = []
    for no, v in numbered:
        answers = sorted(by_version[v.id], key=lambda r: (
            (r["register_number"] or "").lower(), (r["student_name"] or "").lower(), r["attempt_no"],
        ))
        questions.append({
            "no": no,
            "version_id": v.id,
            "type": v.type,
            "text": v.text,
            "marks": v.marks,
            "model_answer": v.model_answer,
            # US-12: the question's image, as the students saw it.
            "image": question_image_service.image_out(v.image_id, v.image_alt),
            "needs_marking": sum(1 for r in answers if r["marks_awarded"] is None),
            "answers": answers,
        })
    return {
        "exam_id": exam.id,
        "exam_title": exam.title,
        "exam_status": exam.status,
        "results_published": exam.results_published,
        "needs_marking": sum(q["needs_marking"] for q in questions),
        "questions": questions,
    }


async def mark_answer(
    session: AsyncSession,
    institution_id: int,
    attempt_id: int,
    version_id: int,
    actor_id: int,
    marks: int,
    comment: str | None,
) -> dict:
    from app.services.attempt_service import _finalize_if_expired

    attempt = await session.get(ExamAttempt, attempt_id)
    if attempt is None or attempt.institution_id != institution_id:
        raise AuthError("Attempt not found", 404)
    # The exam before the attempt, as releasing the results does. Publishing
    # waits for this mark; other markers do not.
    exam = await scoring_service._load_exam(session, institution_id, attempt.exam_id)
    await session.flush()
    await session.refresh(exam, with_for_update={"read": True})
    if exam.results_published:
        raise AuthError(PUBLISHED, 409)
    # Two markers on one attempt score it one after the other.
    await session.refresh(attempt, with_for_update=True)
    _finalize_if_expired(attempt, datetime.now(timezone.utc))
    if attempt.status == AttemptStatus.in_progress.value:
        raise AuthError(STILL_OPEN, 409)
    snap_q = next(
        (q for q in (attempt.snapshot or {}).get("questions", []) if q["version_id"] == version_id), None
    )
    if snap_q is None:
        raise AuthError("Question not part of this attempt", 404)
    if snap_q["type"] not in DESCRIPTIVE_TYPES:
        raise AuthError(NOT_DESCRIPTIVE, 400)
    if not 0 <= marks <= snap_q["marks"]:
        raise AuthError(f"Marks must be between 0 and {snap_q['marks']}", 400)
    row = await session.scalar(select(AttemptAnswer).where(
        AttemptAnswer.attempt_id == attempt_id, AttemptAnswer.question_version_id == version_id,
    ))
    if row is None or not scoring_service.answer_text(row.answer).strip():
        raise AuthError(NOT_ANSWERED, 409)
    if await scoring_service.corrected_attempt_ids(session, [attempt_id]):
        raise AuthError(CORRECTED, 409)

    changed = row.marks_awarded != marks or row.mark_comment != comment
    if changed:
        previous = row.marks_awarded
        suggested = await mark_suggestion_service.suggested_marks(session, row.id)
        row.marks_awarded = marks
        row.mark_comment = comment
        row.marked_by_user_id = actor_id
        row.marked_at = datetime.now(timezone.utc)
        await session.flush()
        score = await scoring_service.score_attempt(session, attempt, actor_id=actor_id, kind="marking")
        await record_audit(
            session, "answer.marked", actor_user_id=actor_id,
            institution_id=institution_id, target=str(attempt_id),
            detail={"version_id": version_id, "previous": previous, "marks": marks,
                    **({"suggested": suggested} if suggested is not None else {})},
        )
    else:  # same mark again (a repeated request): nothing to record
        score = await session.scalar(select(AttemptScore).where(AttemptScore.attempt_id == attempt_id))
    left = (await scoring_service.unmarked_by_attempt(session, attempt.exam_id)).get(attempt_id, 0)
    return {
        "attempt_id": attempt_id,
        "version_id": version_id,
        "marks_awarded": row.marks_awarded,
        "comment": row.mark_comment,
        "changed": changed,
        "awarded_marks": score.awarded_marks,
        "total_marks": score.total_marks,
        "score_version": score.score_version,
        "needs_marking": left,
    }

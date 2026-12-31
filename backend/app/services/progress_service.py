"""US-123: a student's results over time, and what they are weak in.

Only marked exams with published results. Of several attempts the best one
counts, as in the reports. Practice is given apart, so that it does not make
the picture look better than it is. Never a comparison with other students.
"""
from __future__ import annotations

from collections import Counter

from sqlalchemy import Integer, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AttemptScore, Course, CourseOffering, CourseRegistration, Exam, PracticeItem, PracticeSession, QuestionVersion,
)
from app.schemas import CurrentUser
from app.schemas_exams import PRACTICE
from app.services import outcome_service, practice_service
from app.services.practice_service import _iso
from app.services.question_service import topics_from_key

MIN_QUESTIONS = 3
WEAK, STRONG = 50, 75  # percent


def _percent(got: int, of: int) -> float:
    return round(got * 100 / of, 1)


async def my_progress(session: AsyncSession, current: CurrentUser, institution_id: int) -> dict:
    courses = await practice_service.my_courses(session, current, institution_id)
    ids = [c.id for c in courses]
    best: dict[int, AttemptScore] = {}  # by exam
    exams: dict[int, tuple[Exam, int]] = {}
    for exam, course_id, score in await session.execute(
        select(Exam, CourseOffering.course_id, AttemptScore)
        .join(CourseOffering, CourseOffering.id == Exam.course_offering_id)
        .join(CourseRegistration, (CourseRegistration.offering_id == CourseOffering.id)
              & (CourseRegistration.student_user_id == current.id) & (CourseRegistration.status == "active"))
        .join(AttemptScore, (AttemptScore.exam_id == Exam.id) & (AttemptScore.student_user_id == current.id))
        .where(Exam.institution_id == institution_id, CourseOffering.course_id.in_(ids),
               Exam.results_published.is_(True) | (Exam.exam_type == PRACTICE), AttemptScore.total_marks > 0)
        .order_by(AttemptScore.attempt_id)
    ):
        exams[exam.id] = (exam, course_id)
        if exam.id not in best or score.awarded_marks >= best[exam.id].awarded_marks:
            best[exam.id] = score

    version_ids = {b["version_id"] for i, s in best.items() if exams[i][0].exam_type != PRACTICE
                   for b in (s.breakdown or [])}
    versions = {vid: (qid, topics_from_key(key), co) for vid, qid, key, co in await session.execute(
        select(QuestionVersion.id, QuestionVersion.question_id, QuestionVersion.topics_key, QuestionVersion.co_id)
        .where(QuestionVersion.id.in_(version_ids)))} if version_ids else {}
    codes = await outcome_service.codes_for(session, {co for _, _, co in versions.values()})
    practised = {cid: (n, right or 0) for cid, n, right in await session.execute(
        select(PracticeSession.course_id, func.count(PracticeItem.id), func.sum(cast(PracticeItem.correct, Integer)))
        .join(PracticeItem, PracticeItem.session_id == PracticeSession.id)
        .where(PracticeSession.user_id == current.id, PracticeSession.institution_id == institution_id,
               PracticeItem.answered_at.is_not(None))
        .group_by(PracticeSession.course_id))}

    out = []
    for c in courses:
        mine = sorted((e for e, cid in exams.values() if cid == c.id),
                      key=lambda e: (_iso(e.start_at) or "", e.id))
        marked = [e for e in mine if e.exam_type != PRACTICE]
        answered, right = practised.get(c.id, (0, 0))
        out.append({
            "course_id": c.id, "course_code": c.code, "course_name": c.name,
            "exams": [_line(e, best[e.id]) for e in marked],
            "practice_tests": [_line(e, best[e.id]) for e in mine if e.exam_type == PRACTICE],
            "practice": {"answered": answered, "right": right},
            **await _areas(session, institution_id, c, [best[e.id] for e in marked], versions, codes),
        })
    return {"courses": out, "min_questions": MIN_QUESTIONS, "weak_below": WEAK, "strong_from": STRONG}


def _line(exam: Exam, score: AttemptScore) -> dict:
    return {
        "exam_id": exam.id, "attempt_id": score.attempt_id, "title": exam.title, "exam_type": exam.exam_type,
        "date": _iso(exam.start_at), "time_zone": exam.timezone,
        "marks": score.awarded_marks, "out_of": score.total_marks,
        "percent": _percent(score.awarded_marks, score.total_marks),
    }


async def _areas(session, institution_id: int, course: Course, scores: list[AttemptScore], versions, codes) -> dict:
    """Marks earned out of marks available per outcome and topic, the weakest
    first; those with too few questions to judge come last."""
    outcomes: dict[int, list] = {}  # marks, out of, questions
    topics: dict[str, list] = {}
    for score in scores:
        for b in score.breakdown or []:
            if b["version_id"] not in versions:
                continue
            question_id, names, co_id = versions[b["version_id"]]
            groups = [topics.setdefault(t, [0, 0, set()]) for t in names]
            if co_id in codes:
                groups.append(outcomes.setdefault(co_id, [0, 0, set()]))
            for g in groups:
                g[0] += max(0, b["awarded"])
                g[1] += b["marks"]
                g[2].add(question_id)
    if not outcomes and not topics:
        return {"outcomes": [], "topics": []}
    found = await practice_service.catalogue(session, institution_id, course.id)
    by_topic = Counter(t for r in found for t in r.topics)
    by_outcome = Counter(r.co_id for r in found)

    def area(group, practice: int, **names) -> dict:
        got, of, questions = group
        percent = _percent(got, of) if of else None
        level = None
        if percent is not None and len(questions) >= MIN_QUESTIONS:
            level = "weak" if percent < WEAK else "strong" if percent >= STRONG else "fair"
        return {**names, "marks": got, "out_of": of, "percent": percent, "questions": len(questions),
                "level": level, "practice": practice}

    def ordered(rows: list[dict]) -> list[dict]:
        return sorted(rows, key=lambda r: (r["level"] is None, r["percent"] if r["percent"] is not None else 0))

    return {
        "outcomes": ordered([area(g, by_outcome[i], co_id=i, code=codes[i].code, description=codes[i].description)
                             for i, g in sorted(outcomes.items(),
                                                key=lambda kv: outcome_service._code_key(codes[kv[0]].code))]),
        "topics": ordered([area(g, by_topic[t], name=t) for t, g in sorted(topics.items())]),
    }

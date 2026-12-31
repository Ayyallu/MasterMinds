"""US-124 and US-125: students practise by themselves, and try their mistakes again.

``practisable`` is the only rule for which questions a student may practise. The
key of a question leaves the server only after this student's answer to it is
final. The exam lock of the chatbot (``chat_lock_service``) closes a course's
practice, also an old one, and is checked for every question and answer.

Nothing here counts for marks, is in an exam report or sends a message.
"""
from __future__ import annotations

import random
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from typing import NamedTuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import Integer, Select, cast, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Course,
    CourseOffering,
    CourseRegistration,
    Exam,
    ExamAttempt,
    ExamQuestion,
    ExamStatus,
    Institution,
    PracticeItem,
    PracticeMistake,
    PracticeSession,
    QuestionVersion,
    RoleName,
)
from app.schemas import CurrentUser
from app.schemas_exams import PRACTICE
from app.services import chat_lock_service, exam_choice_service, outcome_service, question_image_service
from app.services.attempt_service import _advisory_lock, _validate_answer
from app.services.auth_service import AuthError
from app.services.question_service import Loaded, load_questions, normalize_label, topics_from_key
from app.services.scoring_service import _score_question, answered_question

LOCKED_MSG = "Practice is closed while you have an exam"
NOT_FOUND_MSG = "Practice not found"
NOTHING_MSG = "No practice question fits this choice"
NO_MISTAKES_MSG = "You have no mistakes to practise in this course"
DAILY_MSG = "You have answered {n} practice questions today. Go on tomorrow."
DAILY_LIMIT = 200
LIST_SIZE = 10
MOST_WRONG = 10
KEEP_FOR = timedelta(days=90)  # after the registration for the course has ended
# From approval until its results are out, a marked exam's questions cannot be practised.
_EXAM_AHEAD = (ExamStatus.approved.value, ExamStatus.scheduled.value, ExamStatus.live.value,
               ExamStatus.closed.value, ExamStatus.results_pending.value)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).isoformat()


async def _zone(session: AsyncSession, institution_id: int) -> ZoneInfo:
    college = await session.get(Institution, institution_id)
    try:
        return ZoneInfo(college.time_zone if college else "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


# --- Which questions -------------------------------------------------------
def practisable(institution_id: int, course_id: int) -> Select:
    """The newest approved version of each question of the course that staff
    allowed in practice, except those a marked exam is about to ask or has
    asked without publishing its results yet."""
    pinned = QuestionVersion.__table__.alias("pinned")
    in_exam = (
        select(pinned.c.question_id)
        .join(ExamQuestion, ExamQuestion.question_version_id == pinned.c.id)
        .join(Exam, Exam.id == ExamQuestion.exam_id)
        .where(Exam.institution_id == institution_id, Exam.status.in_(_EXAM_AHEAD),
               or_(Exam.exam_type.is_(None), Exam.exam_type != PRACTICE))
    )
    return exam_choice_service.pool(institution_id, course_id=course_id, practice=True).where(
        QuestionVersion.question_id.not_in(in_exam)
    )


class Found(NamedTuple):
    question_id: int
    version_id: int
    topics: list[str]
    co_id: int | None


async def catalogue(session: AsyncSession, institution_id: int, course_id: int) -> list[Found]:
    rows = await session.execute(practisable(institution_id, course_id).with_only_columns(
        QuestionVersion.question_id, QuestionVersion.id, QuestionVersion.topics_key, QuestionVersion.co_id
    ).order_by(QuestionVersion.question_id))
    return [Found(q, v, topics_from_key(key), co) for q, v, key, co in rows]


# --- Who and when ----------------------------------------------------------
def check_student(current: CurrentUser, institution_id: int) -> None:
    if RoleName.student.value not in current.roles_by_institution.get(institution_id, []):
        raise AuthError("Student access required", 403)


async def my_courses(session: AsyncSession, current: CurrentUser, institution_id: int) -> list[Course]:
    check_student(current, institution_id)
    return list((await session.scalars(
        select(Course).where(Course.institution_id == institution_id, Course.id.in_(
            select(CourseOffering.course_id)
            .join(CourseRegistration, CourseRegistration.offering_id == CourseOffering.id)
            .where(CourseOffering.institution_id == institution_id,
                   CourseRegistration.student_user_id == current.id,
                   CourseRegistration.status == "active")
        )).order_by(Course.code, Course.id)
    )).all())


async def _require(session: AsyncSession, current: CurrentUser, institution_id: int, course_id: int) -> Course:
    """The student's own course, and no exam that closes it."""
    course = next((c for c in await my_courses(session, current, institution_id) if c.id == course_id), None)
    if course is None:
        raise AuthError("Course not found", 404)
    await chat_lock_service.require_open(session, current, course_id, LOCKED_MSG)
    return course


async def midnight(session: AsyncSession, institution_id: int) -> datetime:
    """When today began in the college's time zone."""
    zone = await _zone(session, institution_id)
    return datetime.combine(_now().astimezone(zone).date(), time(), zone).astimezone(timezone.utc)


async def _answered_today(session: AsyncSession, user_id: int, institution_id: int) -> int:
    return int(await session.scalar(
        select(func.count(PracticeItem.id))
        .join(PracticeSession, PracticeSession.id == PracticeItem.session_id)
        .where(PracticeSession.user_id == user_id, PracticeItem.answered_at >= await midnight(session, institution_id))
    ) or 0)


async def _check_daily(session: AsyncSession, user_id: int, institution_id: int) -> None:
    if await _answered_today(session, user_id, institution_id) >= DAILY_LIMIT:
        raise AuthError(DAILY_MSG.format(n=DAILY_LIMIT), 429)


# --- The student's pages ---------------------------------------------------
async def overview(session: AsyncSession, current: CurrentUser, institution_id: int) -> dict:
    """The student's courses with what they can practise, and their latest practices."""
    courses = await my_courses(session, current, institution_id)
    lock = await chat_lock_service.current_lock(session, current)
    wrong: dict[int, set[int]] = {}
    for course_id, question_id in await session.execute(
        select(PracticeMistake.course_id, PracticeMistake.question_id).where(
            PracticeMistake.user_id == current.id, PracticeMistake.institution_id == institution_id)
    ):
        wrong.setdefault(course_id, set()).add(question_id)
    out = []
    for c in courses:
        rows = await catalogue(session, institution_id, c.id)
        codes = await outcome_service.codes_for(session, {r.co_id for r in rows})
        topics = Counter(t for r in rows for t in r.topics)
        outcomes = Counter(r.co_id for r in rows if r.co_id in codes)
        locked, until = lock.of(c.id)
        out.append({
            "id": c.id, "code": c.code, "name": c.name, "available": len(rows),
            "topics": [{"name": t, "count": n} for t, n in sorted(topics.items())],
            "outcomes": [{"id": o.id, "code": o.code, "description": o.description, "count": outcomes[o.id]}
                         for o in sorted(codes.values(), key=lambda o: outcome_service._code_key(o.code))],
            "mistakes": len(wrong.get(c.id, set()) & {r.question_id for r in rows}),
            "locked": locked, "locked_until": _iso(until),
        })
    known = {c.id for c in courses}
    sessions = list((await session.scalars(
        select(PracticeSession).where(
            PracticeSession.user_id == current.id, PracticeSession.institution_id == institution_id,
            PracticeSession.course_id.in_(known),
        ).order_by(PracticeSession.finished_at.is_not(None), PracticeSession.id.desc()).limit(LIST_SIZE)
    )).all())
    counts = {
        sid: (total, answered, right or 0) for sid, total, answered, right in await session.execute(
            select(PracticeItem.session_id, func.count(PracticeItem.id), func.count(PracticeItem.answered_at),
                   func.sum(cast(PracticeItem.correct, Integer)))
            .where(PracticeItem.session_id.in_([p.id for p in sessions])).group_by(PracticeItem.session_id)
        )
    }
    by_id = {c.id: c for c in courses}
    codes = await outcome_service.codes_for(session, {p.co_id for p in sessions})
    return {
        "courses": out,
        "sessions": [_head(p, by_id[p.course_id], codes.get(p.co_id)) | dict(
            zip(("total", "answered", "right"), counts.get(p.id, (0, 0, 0)))) for p in sessions],
        "left_today": max(0, DAILY_LIMIT - await _answered_today(session, current.id, institution_id)),
    }


def _head(p: PracticeSession, course: Course, outcome) -> dict:
    return {
        "id": p.id, "course_id": course.id, "course_code": course.code, "course_name": course.name,
        "mistakes": p.mistakes, "topic": p.topic, "co_code": outcome.code if outcome else None,
        "created_at": _iso(p.created_at), "finished": p.finished_at is not None,
    }


async def mistakes(session: AsyncSession, current: CurrentUser, institution_id: int, course_id: int) -> dict:
    """US-125: the questions of one course to try again, the oldest first. Never an answer."""
    course = await _require(session, current, institution_id, course_id)
    rows = (await session.execute(_mistakes(current.id, institution_id, course_id).with_only_columns(
        QuestionVersion.question_id, QuestionVersion.text, PracticeMistake.added_at, PracticeMistake.right_on
    ))).all()
    return {
        "course_id": course.id, "course_code": course.code, "course_name": course.name,
        "questions": [{"question_id": q, "text": t, "added_at": _iso(at), "right_once": on is not None}
                      for q, t, at, on in rows],
    }


def _mistakes(user_id: int, institution_id: int, course_id: int) -> Select:
    return (
        practisable(institution_id, course_id)
        .join(PracticeMistake, PracticeMistake.question_id == QuestionVersion.question_id)
        .where(PracticeMistake.user_id == user_id)
        .order_by(PracticeMistake.added_at, PracticeMistake.question_id)
    )


async def start(
    session: AsyncSession, current: CurrentUser, *, institution_id: int, course_id: int, client_id: str,
    count: int, topic: str | None = None, co_id: int | None = None, from_mistakes: bool = False,
) -> dict:
    """A new practice; with fewer questions than asked for when no more fit.
    The same ``client_id`` again gives the same practice."""
    course = await _require(session, current, institution_id, course_id)
    await _advisory_lock(session, 7002, current.id)
    existing = await session.scalar(select(PracticeSession).where(
        PracticeSession.user_id == current.id, PracticeSession.client_id == client_id))
    if existing is not None:
        return await read(session, current, existing.id)
    await _check_daily(session, current.id, institution_id)

    if from_mistakes:
        topic = co_id = None
        rows = await session.execute(_mistakes(current.id, institution_id, course_id).with_only_columns(
            QuestionVersion.id).limit(count))
        version_ids = [vid for (vid,) in rows]
    else:
        topic = normalize_label(topic)
        found = [r for r in await catalogue(session, institution_id, course_id)
                 if (topic is None or topic in r.topics) and (co_id is None or r.co_id == co_id)]
        seen = dict((await session.execute(
            select(PracticeItem.question_id, func.max(PracticeItem.answered_at))
            .join(PracticeSession, PracticeSession.id == PracticeItem.session_id)
            .where(PracticeSession.user_id == current.id, PracticeSession.course_id == course_id,
                   PracticeItem.answered_at.is_not(None))
            .group_by(PracticeItem.question_id)
        )).all())
        random.shuffle(found)
        # New ones first, then those seen longest ago.
        found.sort(key=lambda r: _iso(seen.get(r.question_id)) or "")
        version_ids = [r.version_id for r in found[:count]]
        random.shuffle(version_ids)
    if not version_ids:
        raise AuthError(NO_MISTAKES_MSG if from_mistakes else NOTHING_MSG, 409)

    # One unfinished practice per course: a new one ends the old one.
    for old in (await session.scalars(select(PracticeSession).where(
        PracticeSession.user_id == current.id, PracticeSession.course_id == course_id,
        PracticeSession.finished_at.is_(None),
    ))).all():
        await _end(session, old)
    practice = PracticeSession(
        institution_id=institution_id, user_id=current.id, course_id=course.id, client_id=client_id,
        mistakes=from_mistakes, topic=topic, co_id=co_id, created_at=_now(),
    )
    session.add(practice)
    await session.flush()
    loaded = await load_questions(session, version_ids)
    for i, vid in enumerate(version_ids):
        options = [o.id for o in loaded[vid].options]
        random.shuffle(options)
        session.add(PracticeItem(
            session_id=practice.id, question_id=loaded[vid].version.question_id, question_version_id=vid,
            order_index=i, option_order=options,
        ))
    await session.flush()
    return await read(session, current, practice.id)


async def _end(session: AsyncSession, practice: PracticeSession) -> None:
    """Keep what was answered; a practice without an answer goes."""
    await session.execute(delete(PracticeItem).where(
        PracticeItem.session_id == practice.id, PracticeItem.answered_at.is_(None)))
    if await session.scalar(select(PracticeItem.id).where(PracticeItem.session_id == practice.id).limit(1)) is None:
        await session.delete(practice)
    else:
        practice.finished_at = _now()
    await session.flush()


async def _own(session: AsyncSession, current: CurrentUser, session_id: int) -> tuple[PracticeSession, Course]:
    practice = await session.get(PracticeSession, session_id)
    if practice is None or practice.user_id != current.id:
        raise AuthError(NOT_FOUND_MSG, 404)
    return practice, await _require(session, current, practice.institution_id, practice.course_id)


async def _items(session: AsyncSession, practice: PracticeSession) -> list[PracticeItem]:
    """The practice's questions. Those not answered yet that may no longer be
    practised (retired, not allowed any more, in a coming exam) are left out."""
    items = list((await session.scalars(
        select(PracticeItem).where(PracticeItem.session_id == practice.id).order_by(PracticeItem.order_index)
    )).all())
    waiting = [i.question_id for i in items if i.answered_at is None]
    if waiting:
        still = set((await session.scalars(
            practisable(practice.institution_id, practice.course_id)
            .where(QuestionVersion.question_id.in_(waiting)).with_only_columns(QuestionVersion.question_id)
        )).all())
        for i in [i for i in items if i.answered_at is None and i.question_id not in still]:
            await session.delete(i)
            items.remove(i)
        await session.flush()
    if practice.finished_at is None and all(i.answered_at is not None for i in items):
        practice.finished_at = _now()
    return items


def _asked(item: PracticeItem, found: Loaded, number: int) -> dict:
    """A question before it is answered: never a key, nor whether there is an explanation."""
    rows = {o.id: o for o in found.options}
    return question_image_service.with_image({
        "item_id": item.id, "number": number, "type": found.version.type, "text": found.version.text,
        "options": [question_image_service.with_image({"id": o, "text": rows[o].text}, rows[o])
                    for o in item.option_order if o in rows],
    }, found.version)


def _checked(item: PracticeItem, found: Loaded, number: int) -> dict:
    outcome = {"marks": 1, "awarded": int(bool(item.correct)), "correct": bool(item.correct)}
    return {"item_id": item.id, "number": number} | answered_question(
        found, found.version.type, item.option_order, item.answer or {}, outcome, item.question_version_id,
        with_key=True,
    )


async def _with_reports(session: AsyncSession, practice: PracticeSession, lines: list[dict]) -> list[dict]:
    from app.services.question_report_service import with_reports  # US-129

    return await with_reports(session, practice.user_id, practice.institution_id, lines)


async def _state(session: AsyncSession, practice: PracticeSession, items: list[PracticeItem]) -> dict:
    """How far the practice is, with the next question only."""
    answered = [i for i in items if i.answered_at is not None]
    following = next((i for i in items if i.answered_at is None), None)
    question = None
    if following is not None:
        found = (await load_questions(session, [following.question_version_id]))[following.question_version_id]
        question = _asked(following, found, items.index(following) + 1)
    return {"total": len(items), "answered": len(answered), "right": sum(1 for i in answered if i.correct),
            "finished": practice.finished_at is not None, "question": question}


async def read(session: AsyncSession, current: CurrentUser, session_id: int) -> dict:
    practice, course = await _own(session, current, session_id)
    items = await _items(session, practice)
    state = await _state(session, practice, items)
    review = []
    if state["finished"]:
        loaded = await load_questions(session, [i.question_version_id for i in items])
        review = await _with_reports(session, practice, [
            _checked(i, loaded[i.question_version_id], n) for n, i in enumerate(items, 1)])
    outcome = (await outcome_service.codes_for(session, [practice.co_id])).get(practice.co_id)
    return _head(practice, course, outcome) | state | {"questions": review}


async def check(session: AsyncSession, current: CurrentUser, session_id: int, item_id: int, answer_in) -> dict:
    """The student's final answer to one question: whether it is right, the
    correct answer and the explanation, and the next question. An answer that
    was already checked is returned as it is and never changed."""
    practice, _ = await _own(session, current, session_id)
    await _advisory_lock(session, 7002, current.id)
    item = await session.get(PracticeItem, item_id, populate_existing=True)
    if item is None or item.session_id != practice.id:
        raise AuthError("Question not part of this practice", 404)
    items = await _items(session, practice)
    if item not in items:
        raise AuthError("This question can no longer be practised. Load the practice again.", 409)
    found = (await load_questions(session, [item.question_version_id]))[item.question_version_id]
    if item.answered_at is None:
        await _check_daily(session, current.id, practice.institution_id)
        asked = {"version_id": item.question_version_id, "type": found.version.type, "marks": 1,
                 "option_order": item.option_order}
        given = _validate_answer(asked, answer_in)
        line = _score_question(asked, found, given, False)
        if not line["answered"]:
            raise AuthError("Answer the question first", 422)
        item.answer, item.correct, item.answered_at = given, line["correct"], _now()
        today = item.answered_at.astimezone(await _zone(session, practice.institution_id)).date()
        await _remember(session, current.id, practice.institution_id,
                        [(item.question_id, practice.course_id, line["correct"])], today)
        if all(i.answered_at is not None for i in items):
            practice.finished_at = item.answered_at
        await session.flush()
    checked, = await _with_reports(session, practice, [_checked(item, found, items.index(item) + 1)])
    return {"checked": checked} | await _state(session, practice, items)


# --- US-125: what went wrong ------------------------------------------------
async def _remember(
    session: AsyncSession, user_id: int, institution_id: int, results: list[tuple[int, int, bool]], today: date,
) -> None:
    """``results``: question, course, right. Wrong joins the list, or starts
    again there; right on a second day leaves it. Call under the student's lock."""
    known = {m.question_id: m for m in (await session.scalars(select(PracticeMistake).where(
        PracticeMistake.user_id == user_id, PracticeMistake.question_id.in_([q for q, _, _ in results])
    ))).all()}
    for question_id, course_id, right in results:
        row = known.get(question_id)
        if not right:
            if row is None:
                session.add(PracticeMistake(user_id=user_id, question_id=question_id, course_id=course_id,
                                            institution_id=institution_id, added_at=_now()))
            else:
                row.right_on = None
        elif row is not None and row.right_on is None:
            row.right_on = today
        elif row is not None and row.right_on != today:
            await session.delete(row)
    await session.flush()


async def remember_test(
    session: AsyncSession, attempt: ExamAttempt, breakdown: list[dict], questions: dict[int, Loaded]
) -> None:
    """The answers of a practice test (US-106), once, when it is first scored.
    Questions of marked exams never get here: the list would give away their key."""
    exam = await session.get(Exam, attempt.exam_id)
    if exam is None or exam.exam_type != PRACTICE:
        return
    results = []
    for line in breakdown:
        version = questions[line["version_id"]].version
        if line["answered"] and version.course_id is not None:
            results.append((version.question_id, version.course_id, line["correct"]))
    if results:
        await _advisory_lock(session, 7002, attempt.student_user_id)
        done = attempt.submitted_at or _now()
        done = done if done.tzinfo else done.replace(tzinfo=timezone.utc)
        await _remember(session, attempt.student_user_id, attempt.institution_id, results,
                        done.astimezone(await _zone(session, attempt.institution_id)).date())


# --- For the course's faculty -------------------------------------------------
async def offering_use(session: AsyncSession, institution_id: int, offering_id: int, current: CurrentUser) -> dict:
    """How much the offering's students practise by themselves. Only numbers, never who."""
    from app.services.internal_marks_service import _offering_for

    off, _ = await _offering_for(session, institution_id, offering_id, current)
    students = select(CourseRegistration.student_user_id).where(
        CourseRegistration.offering_id == off.id, CourseRegistration.status == "active")
    answered = (
        PracticeSession.course_id == off.course_id, PracticeSession.institution_id == institution_id,
        PracticeSession.user_id.in_(students), PracticeItem.answered_at.is_not(None),
    )
    wrong = func.count(PracticeItem.id) - func.sum(cast(PracticeItem.correct, Integer))
    people, count, right = (await session.execute(
        select(func.count(PracticeSession.user_id.distinct()), func.count(PracticeItem.id),
               func.sum(cast(PracticeItem.correct, Integer)))
        .join(PracticeItem, PracticeItem.session_id == PracticeSession.id).where(*answered)
    )).one()
    rows = (await session.execute(
        select(PracticeItem.question_id, func.max(PracticeItem.question_version_id), func.count(PracticeItem.id), wrong)
        .join(PracticeSession, PracticeSession.id == PracticeItem.session_id).where(*answered)
        .group_by(PracticeItem.question_id).having(wrong > 0)
        .order_by(wrong.desc(), PracticeItem.question_id).limit(MOST_WRONG)
    )).all()
    texts = dict((await session.execute(
        select(QuestionVersion.id, QuestionVersion.text).where(QuestionVersion.id.in_([v for _, v, _, _ in rows]))
    )).all())
    return {
        "available": len(await catalogue(session, institution_id, off.course_id)),
        "students": people, "answered": count, "right": right or 0,
        "most_wrong": [{"question_id": q, "text": texts[v], "answered": n, "wrong": w} for q, v, n, w in rows],
    }


# --- Clearing up ----------------------------------------------------------------
_last_sweep: datetime | None = None


async def sweep(maker, now: datetime, *, force: bool = False) -> int:
    """At most once a day: practices and mistakes of courses whose registration
    ended more than 90 days ago. Returns practices deleted."""
    global _last_sweep
    if not force and _last_sweep is not None and now - _last_sweep < timedelta(days=1):
        return 0
    _last_sweep = now

    def left(model):
        """No registration for the course that is active or ended recently."""
        return ~(
            select(CourseRegistration.id)
            .join(CourseOffering, CourseOffering.id == CourseRegistration.offering_id)
            .where(
                CourseRegistration.student_user_id == model.user_id, CourseOffering.course_id == model.course_id,
                or_(CourseRegistration.status == "active", CourseRegistration.ended_at >= now - KEEP_FOR),
            ).exists()
        )

    async with maker() as session:
        ids = list((await session.scalars(select(PracticeSession.id).where(left(PracticeSession)))).all())
        for statement in (
            delete(PracticeItem).where(PracticeItem.session_id.in_(ids)),
            delete(PracticeSession).where(PracticeSession.id.in_(ids)),
            delete(PracticeMistake).where(left(PracticeMistake)),
        ):
            await session.execute(statement.execution_options(synchronize_session=False))
        await session.commit()
    return len(ids)

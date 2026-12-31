"""Which questions an exam may use (US-114), and choosing them by hand (US-115).

``pool`` is the single rule. A blueprint rule draws only questions of the
exam's own course. A person may also choose questions that have no course yet,
because they look at each one.
"""
from __future__ import annotations

import random
from collections import Counter

from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models import (
    DESCRIPTIVE_TYPES,
    CourseOffering,
    Difficulty,
    Exam,
    ExamQuestion,
    ExamStatus,
    GlobalAdoption,
    Question,
    QuestionOption,
    QuestionStatus,
    QuestionVersion,
)
from app.services.auth_service import AuthError
from app.services.question_service import normalize_label, topics_from_key

PAGE_SIZE = 20


async def exam_course_id(session: AsyncSession, exam: Exam) -> int | None:
    """The offering's course first, as for the exam's department."""
    if exam.course_offering_id is not None:
        off = await session.get(CourseOffering, exam.course_offering_id)
        if off is not None and off.course_id is not None:
            return off.course_id
    return exam.course_id


def pool(
    institution_id: int, *, course_id: int | None, practice: bool, by_hand: bool = False,
) -> Select:
    """Approved versions this exam may use: the college's own and the shared
    ones it adopted. ``course_id`` None (old exams without a course) means any.
    US-132: practice questions are for practice only; a marked exam never gets
    one, not even by hand (owner decision 2026-12-31)."""
    stmt = _approved(institution_id, course_id=course_id, by_hand=by_hand)
    if not practice:
        return stmt.where(Question.allowed_in_practice.is_(False))
    # US-106: students see a practice test's answers after submitting, so only
    # questions staff allowed in practice are used, and never a short-answer or
    # essay one (US-11), which would need marking, or a hard one (US-133).
    return stmt.where(
        Question.allowed_in_practice.is_(True),
        QuestionVersion.type.not_in(DESCRIPTIVE_TYPES),
        QuestionVersion.difficulty != Difficulty.hard.value,
    )


def _approved(institution_id: int, *, course_id: int | None, by_hand: bool = False) -> Select:
    newer = aliased(QuestionVersion)
    latest_approved = (
        select(func.max(newer.id))
        .where(newer.question_id == QuestionVersion.question_id,
               newer.status == QuestionStatus.approved.value)
        .correlate(QuestionVersion).scalar_subquery()
    )
    own = and_(
        Question.institution_id == institution_id,
        # An edited question is approved again as a new version: use only that
        # one, or a paper could hold the same question twice.
        QuestionVersion.id == latest_approved,
    )
    # Shared questions only when this college explicitly adopted them.
    adopted = and_(Question.is_global.is_(True), GlobalAdoption.id.is_not(None))
    if course_id is not None:
        own_course, shared_course = QuestionVersion.course_id, GlobalAdoption.course_id
        own = and_(own, or_(own_course == course_id, own_course.is_(None)) if by_hand
                   else own_course == course_id)
        adopted = and_(adopted, or_(shared_course == course_id, shared_course.is_(None)) if by_hand
                       else shared_course == course_id)
    return (
        select(QuestionVersion)
        .join(Question, Question.id == QuestionVersion.question_id)
        .outerjoin(GlobalAdoption, and_(
            GlobalAdoption.question_version_id == QuestionVersion.id,
            GlobalAdoption.institution_id == institution_id,
        ))
        .where(
            QuestionVersion.status == QuestionStatus.approved.value,
            Question.withdrawn.is_(False),
            or_(own, adopted),
        )
    )


def matching(stmt: Select, rule: dict) -> Select:
    """Narrow the pool to a blueprint rule's filters."""
    for key in ("type", "difficulty", "bloom_level", "co_id"):
        if rule.get(key):
            stmt = stmt.where(getattr(QuestionVersion, key) == rule[key])
    if rule.get("topic_id"):
        # Global questions carry no institution topic; use the adopter's mapping.
        stmt = stmt.where(
            (QuestionVersion.topic_id == rule["topic_id"])
            | (GlobalAdoption.topic_id == rule["topic_id"])
        )
    if rule.get("topic"):
        stmt = stmt.where(QuestionVersion.topics_key.contains(
            f",{normalize_label(rule['topic'])},", autoescape=True))
    return stmt


async def draw(
    session: AsyncSession, exam: Exam, *, chosen: set[int]
) -> tuple[list[list[QuestionVersion]], list[dict]]:
    """US-137: the questions of each rule, at random, and the rules that cannot
    be filled. ``chosen`` holds the version ids chosen by hand. Questions that
    no other exam of the course has used come first, so that repeats come only
    when those run out; among equals the college's own before shared ones."""
    rules = exam.distribution or []
    course_id = await exam_course_id(session, exam)
    used = set((await session.scalars(_used_questions(exam, course_id))).all()) if rules else set()
    practice = exam.exam_type == "Practice"
    found: dict[int, QuestionVersion] = {}
    wanted: list[list[int]] = []
    for rule in rules:
        stmt = matching(pool(exam.institution_id, course_id=course_id, practice=practice), rule)
        rows = [(v, shared) for v, shared in (await session.execute(
            stmt.add_columns(Question.is_global))).all() if v.id not in chosen]
        random.shuffle(rows)
        rows.sort(key=lambda r: (r[0].question_id in used, r[1]))
        found.update({v.id: v for v, _ in rows})
        wanted.append([v.id for v, _ in rows])
    held, short = share_out(wanted, [r["count"] for r in rules])
    return (
        [[found[i] for i in ids] for ids in held],
        [{"rule": rules[n], "needed": rules[n]["count"], "available": got} for n, got in short],
    )


def share_out(wanted: list[list[int]], counts: list[int]) -> tuple[list[list[int]], list[tuple[int, int]]]:
    """Give every rule its number of questions from its list, the first ones
    first and each question once. A rule gives a question up to another rule
    when it can take a different one: otherwise a wide rule ("any question")
    could by chance take the only one that a narrow rule can use. Returns what
    each rule got, and (rule, how many it could get) for those left short."""
    holder: dict[int, int] = {}
    held: list[list[int]] = [[] for _ in wanted]
    short: list[tuple[int, int]] = []

    def take(rule: int, asked: set[int]) -> bool:
        asked.add(rule)
        for q in wanted[rule]:
            if q not in holder:
                holder[q] = rule
                held[rule].append(q)
                return True
        for q in wanted[rule]:
            other = holder[q]
            if other not in asked and take(other, asked):
                held[other].remove(q)
                holder[q] = rule
                held[rule].append(q)
                return True
        return False

    for rule, count in enumerate(counts):
        while len(held[rule]) < count and take(rule, set()):
            pass
        if len(held[rule]) < count:
            short.append((rule, len(held[rule])))
            for q in held[rule]:
                del holder[q]
            held[rule] = []
    return held, short


def _used_questions(exam: Exam, course_id: int | None) -> Select:
    """Questions, whichever version, of the other exams of this course."""
    stmt = (
        select(QuestionVersion.question_id)
        .join(ExamQuestion, ExamQuestion.question_version_id == QuestionVersion.id)
        .join(Exam, Exam.id == ExamQuestion.exam_id)
        .where(Exam.institution_id == exam.institution_id, Exam.id != exam.id,
               Exam.status != ExamStatus.cancelled.value)
    )
    if course_id is not None:
        stmt = stmt.outerjoin(CourseOffering, CourseOffering.id == Exam.course_offering_id).where(
            func.coalesce(CourseOffering.course_id, Exam.course_id) == course_id)
    return stmt.distinct()


async def without_course(
    session: AsyncSession, institution_id: int, rule: dict, *, practice: bool
) -> int:
    """How many more would match a rule if their course were set."""
    stmt = matching(pool(institution_id, course_id=None, practice=practice), rule).where(
        QuestionVersion.course_id.is_(None), GlobalAdoption.course_id.is_(None)
    )
    return await session.scalar(select(func.count()).select_from(stmt.subquery())) or 0


async def left_for_practice(
    session: AsyncSession, institution_id: int, rule: dict, *, course_id: int | None
) -> int:
    """How many more a marked exam's rule would match if they were not kept for practice."""
    stmt = matching(_approved(institution_id, course_id=course_id), rule).where(
        Question.allowed_in_practice.is_(True)
    )
    return await session.scalar(select(func.count()).select_from(stmt.subquery())) or 0


async def resolve(
    session: AsyncSession, exam: Exam
) -> tuple[list[QuestionVersion], list[QuestionVersion]]:
    """(usable, not usable) versions of the questions chosen for an exam, in
    their order. A question that was retired, removed from the pool or is no
    longer approved is given with its latest version, so that it can be named."""
    ids = list(exam.chosen_question_ids or [])
    if not ids:
        return [], []
    stmt = pool(
        exam.institution_id, course_id=await exam_course_id(session, exam),
        practice=exam.exam_type == "Practice", by_hand=True,
    ).where(QuestionVersion.question_id.in_(ids))
    found = {v.question_id: v for v in (
        await session.scalars(stmt.order_by(QuestionVersion.id))).all()}
    missing = [i for i in ids if i not in found]
    lost: dict[int, QuestionVersion] = {}
    if missing:
        # Never the text of another college's question.
        lost = {v.question_id: v for v in (await session.scalars(
            select(QuestionVersion).join(Question, Question.id == QuestionVersion.question_id)
            .where(Question.id.in_(missing), or_(
                Question.institution_id == exam.institution_id,
                and_(Question.is_global.is_(True),
                     QuestionVersion.status == QuestionStatus.approved.value),
            )).order_by(QuestionVersion.id)
        )).all()}
    return [found[i] for i in ids if i in found], [lost[i] for i in missing if i in lost]


async def check(session: AsyncSession, exam: Exam) -> None:
    """Refuse a choice that the exam may not use, naming the question."""
    ids = list(dict.fromkeys(exam.chosen_question_ids or []))
    exam.chosen_question_ids = ids or None
    usable, lost = await resolve(session, exam)
    if lost:
        names = "; ".join(f'"{_short(v.text)}"' for v in lost[:3])
        more = f" and {len(lost) - 3} more" if len(lost) > 3 else ""
        kind = "are not allowed in practice, or are hard" if exam.exam_type == "Practice" else "are kept for practice"
        raise AuthError(
            f"These chosen questions cannot be used in this exam: {names}{more}. They are not "
            f"approved, are retired, belong to another course, or {kind}. "
            "Remove them and choose others.", 422,
        )
    if len(usable) != len(ids):
        raise AuthError("Choose questions of this college", 422)


async def topics(session: AsyncSession, institution_id: int, current, offering_id: int, *, practice: bool) -> list[dict]:
    """US-15: the topics on the questions that this offering's exams may draw."""
    from app.services import exam_service

    off = await session.get(CourseOffering, offering_id)
    if off is None or off.institution_id != institution_id:
        raise AuthError("Course offering not found in this college", 404)
    await exam_service._check_author_scope(
        session, current, institution_id, off.id, off.legacy_class_group_id)
    keys = (await session.scalars(
        pool(institution_id, course_id=off.course_id, practice=practice)
        .where(QuestionVersion.topics_key.is_not(None))
        .with_only_columns(QuestionVersion.topics_key)
    )).all()
    found = Counter(t for key in keys for t in topics_from_key(key))
    return [{"name": t, "questions": n} for t, n in sorted(found.items())]


def _short(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= 60 else f"{text[:60]}..."


async def options_by_version(
    session: AsyncSession, version_ids: list[int]
) -> dict[int, list[QuestionOption]]:
    out: dict[int, list[QuestionOption]] = {i: [] for i in version_ids}
    if version_ids:
        for o in (await session.scalars(
            select(QuestionOption).where(QuestionOption.question_version_id.in_(version_ids))
            .order_by(QuestionOption.order_index)
        )).all():
            out[o.question_version_id].append(o)
    return out


async def search(session: AsyncSession, institution_id: int, current, data) -> dict:
    """One page of questions to choose from, newest first, with the exams of
    this course that already used each of them."""
    from app.services import exam_service, outcome_service, question_service

    off = await session.get(CourseOffering, data.course_offering_id)
    if off is None or off.institution_id != institution_id:
        raise AuthError("Course offering not found in this college", 404)
    await exam_service._check_author_scope(
        session, current, institution_id, off.id, off.legacy_class_group_id)
    stmt = matching(
        pool(institution_id, course_id=off.course_id, practice=data.practice, by_hand=True),
        data.model_dump(mode="json", include={"type", "difficulty", "bloom_level", "co_id"}),
    )
    words = " ".join((data.text or "").split())
    if words:
        stmt = stmt.where(func.lower(QuestionVersion.text).contains(words.lower(), autoescape=True))
    pinned = aliased(QuestionVersion)
    uses = (
        select(pinned.question_id, Exam.title, Exam.course_id, Exam.course_offering_id)
        .join(ExamQuestion, ExamQuestion.question_version_id == pinned.id)
        .join(Exam, Exam.id == ExamQuestion.exam_id)
        .where(Exam.institution_id == institution_id, Exam.status != ExamStatus.cancelled.value,
               Exam.id != (data.exam_id or 0))
    )
    if data.unused:
        stmt = stmt.where(QuestionVersion.question_id.not_in(
            uses.with_only_columns(pinned.question_id)))
    total = await session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list((await session.scalars(
        stmt.order_by(Question.is_global, QuestionVersion.id.desc())
        .limit(PAGE_SIZE).offset((data.page - 1) * PAGE_SIZE)
    )).all())
    used: dict[int, list[str]] = {}
    if rows:
        same_course = select(CourseOffering.id).where(CourseOffering.course_id == off.course_id)
        for question_id, title, _, _ in (await session.execute(
            uses.where(pinned.question_id.in_([v.question_id for v in rows]),
                       or_(Exam.course_id == off.course_id, Exam.course_offering_id.in_(same_course)))
            .order_by(Exam.id.desc())
        )).all():
            used.setdefault(question_id, []).append(title)
    options = await options_by_version(session, [v.id for v in rows])
    practised = await question_service.practice_flags(session, [v.question_id for v in rows])
    own = set((await session.scalars(select(Question.id).where(
        Question.id.in_([v.question_id for v in rows]),
        Question.institution_id == institution_id))).all()) if rows else set()
    out = []
    for v in rows:
        item = question_service.serialize(v, options[v.id], include_keys=True)
        item["used_in"] = used.get(v.question_id, [])
        item["shared"] = v.question_id not in own
        item["allowed_in_practice"] = practised.get(v.question_id, False)
        out.append(item)
    return {"total": total, "page_size": PAGE_SIZE,
            "questions": await outcome_service.attach_codes(session, out)}

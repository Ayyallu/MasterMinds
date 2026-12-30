"""Cross-institution question reuse through the global library.

Flow:
1. An Institution Admin contributes (opt-in, per question) an approved
   AI-generated private question. A detached, anonymous copy lands in the
   global library as ``in_review``; nothing about the source institution is
   copied (no course/topic/grade ids, creator or generation job).
2. A Central Academic Reviewer approves or rejects it (existing gate).
3. Before generating with AI, any institution's staff can look up approved
   global questions matching the same subject/grade/topics and *adopt* them,
   so only the shortfall needs to be generated.
4. Only adopted global questions are eligible for that institution's exam
   pools (see ``exam_choice_service.pool``).
"""
from __future__ import annotations

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Course,
    Exam,
    ExamQuestion,
    ExamStatus,
    GlobalAdoption,
    Question,
    QuestionOption,
    QuestionStatus,
    QuestionVersion,
    SyllabusTopic,
)
from app.services import question_image_service, question_service, tenant_refs
from app.services.auth_service import AuthError, record_audit
from app.services.question_service import (
    MAX_SEARCH_ROWS,
    normalize_label,
    normalize_text,
    topics_key,
)

# Exams in these states have a frozen pool that has not finished being
# delivered; their questions must not be published to other institutions yet.
_ACTIVE_EXAM_STATUSES = (
    ExamStatus.approved.value,
    ExamStatus.scheduled.value,
    ExamStatus.live.value,
)


async def _institution_texts(session: AsyncSession, institution_id: int) -> set[str]:
    res = await session.execute(
        select(QuestionVersion.text)
        .join(Question, Question.id == QuestionVersion.question_id)
        .where(Question.institution_id == institution_id)
    )
    return {normalize_text(t) for (t,) in res.all()}


async def share_to_global(
    session: AsyncSession,
    institution_id: int,
    version_id: int,
    actor_id: int,
    overrides,
) -> QuestionVersion:
    """Contribute an approved AI-generated private version to the global library."""
    v = await question_service._get_version(session, institution_id, version_id)
    q = await session.get(Question, v.question_id)
    if q is None or q.withdrawn:
        raise AuthError("Withdrawn questions cannot be shared", 400)
    if v.status != QuestionStatus.approved.value:
        raise AuthError("Only approved versions can be shared", 400)
    if v.generation_job_id is None:
        raise AuthError("Only AI-generated questions can be shared", 400)
    # US-12: images belong to the college's private storage and the global
    # library has no image access rules yet, so such questions stay private.
    if await question_image_service.has_images(session, v):
        raise AuthError(question_image_service.SHARE_MSG, 409)

    active = await session.execute(
        select(Exam.id)
        .join(ExamQuestion, ExamQuestion.exam_id == Exam.id)
        .where(
            ExamQuestion.question_version_id == v.id,
            Exam.status.in_(_ACTIVE_EXAM_STATUSES),
        )
        .limit(1)
    )
    if active.scalar_one_or_none() is not None:
        raise AuthError(
            "This question is in an approved, scheduled or live exam; "
            "share it after that exam closes",
            409,
        )

    subject = normalize_label(
        overrides.subject if overrides and overrides.subject else v.subject
    )
    if not subject:
        raise AuthError("A subject is required to share a question", 400)
    grade = normalize_label(
        overrides.grade if overrides and overrides.grade else v.grade_label, 64
    )
    tkey = (
        topics_key(overrides.topics)
        if overrides and overrides.topics is not None
        else v.topics_key
    )

    already = await session.execute(
        select(Question.id).where(Question.shared_from_version_id == v.id).limit(1)
    )
    if already.scalar_one_or_none() is not None:
        raise AuthError("This version has already been shared", 409)

    # Do not create a second global copy of a question already in the library.
    existing = await session.execute(
        select(QuestionVersion.text)
        .join(Question, Question.id == QuestionVersion.question_id)
        .where(
            Question.is_global.is_(True),
            Question.withdrawn.is_(False),
            QuestionVersion.status != QuestionStatus.rejected.value,
            QuestionVersion.subject == subject,
        )
    )
    norm = normalize_text(v.text)
    if any(normalize_text(t) == norm for (t,) in existing.all()):
        raise AuthError("An identical question already exists in the global library", 409)

    gq = Question(
        institution_id=None,
        is_global=True,
        created_by_user_id=None,  # anonymous: no link to the contributing user
        shared_from_version_id=v.id,
    )
    session.add(gq)
    await session.flush()
    gv = QuestionVersion(
        question_id=gq.id,
        version_no=1,
        type=v.type,
        text=v.text,
        explanation=v.explanation,
        difficulty=v.difficulty,
        # US-42: the Bloom's level travels; the CO belongs to the source course.
        bloom_level=v.bloom_level,
        marks=v.marks,
        numerical_answer=v.numerical_answer,
        numerical_tolerance=v.numerical_tolerance,
        subject=subject,
        grade_label=grade,
        topics_key=tkey,
        source="shared",
        # Central Academic Reviewer gate before anyone else can see/use it.
        status=QuestionStatus.in_review.value,
    )
    session.add(gv)
    await session.flush()
    for opt in await question_service.load_options(session, v.id):
        session.add(
            QuestionOption(
                question_version_id=gv.id,
                text=opt.text,
                is_correct=opt.is_correct,
                order_index=opt.order_index,
            )
        )
    await record_audit(
        session,
        "question.shared_to_global",
        actor_user_id=actor_id,
        institution_id=institution_id,
        target=str(v.question_id),
        detail={"version_id": v.id, "global_question_id": gq.id},
    )
    await session.flush()
    return gv


def _match_stmt(req):
    subject = normalize_label(req.subject)
    stmt = (
        select(QuestionVersion)
        .join(Question, Question.id == QuestionVersion.question_id)
        .where(
            Question.is_global.is_(True),
            Question.withdrawn.is_(False),
            QuestionVersion.status == QuestionStatus.approved.value,
            QuestionVersion.subject == subject,
        )
    )
    if req.question_type is not None:
        stmt = stmt.where(QuestionVersion.type == req.question_type.value)
    if req.difficulty is not None:
        stmt = stmt.where(QuestionVersion.difficulty == req.difficulty.value)
    grade = normalize_label(req.grade, 64)
    if grade:
        stmt = stmt.where(QuestionVersion.grade_label == grade)
    topics = [t for t in (normalize_label(x) for x in req.topics) if t]
    if topics:
        stmt = stmt.where(
            or_(*[QuestionVersion.topics_key.contains(f",{t},") for t in topics])
        )
    return stmt


async def find_matches(
    session: AsyncSession, institution_id: int, req
) -> tuple[list[QuestionVersion], int]:
    """Approved global questions matching the request that this institution
    has not adopted yet and does not already hold. Returns (available,
    already_adopted_count)."""
    adopted_ids = select(GlobalAdoption.question_version_id).where(
        GlobalAdoption.institution_id == institution_id
    )
    base = _match_stmt(req)
    adopted_count = (
        await session.execute(
            select(func.count()).select_from(
                base.where(QuestionVersion.id.in_(adopted_ids)).subquery()
            )
        )
    ).scalar_one()
    res = await session.execute(
        base.where(QuestionVersion.id.not_in(adopted_ids))
        .order_by(QuestionVersion.id)
        .limit(MAX_SEARCH_ROWS)
    )
    own = await _institution_texts(session, institution_id)
    available = [v for v in res.scalars().all() if normalize_text(v.text) not in own]
    return available, adopted_count


async def adopt(
    session: AsyncSession,
    institution_id: int,
    actor_id: int,
    version_ids: list[int],
    topic_id: int | None = None,
    course_id: int | None = None,
) -> dict:
    if course_id is not None:
        await tenant_refs.check_same_college(session, institution_id, [(Course, course_id)])
    if topic_id is not None:
        topic = await session.get(SyllabusTopic, topic_id)
        if topic is None or topic.institution_id != institution_id:
            raise AuthError("Topic not in this institution", 404)
        course_id = course_id or topic.course_id

    ids = list(dict.fromkeys(version_ids))
    res = await session.execute(
        select(QuestionVersion, Question)
        .join(Question, Question.id == QuestionVersion.question_id)
        .where(QuestionVersion.id.in_(ids))
    )
    found = {v.id: (v, q) for v, q in res.all()}
    for vid in ids:
        pair = found.get(vid)
        if (
            pair is None
            or not pair[1].is_global
            or pair[1].withdrawn
            or pair[0].status != QuestionStatus.approved.value
        ):
            raise AuthError(f"Version {vid} is not an approved global question", 400)

    existing = await session.execute(
        select(GlobalAdoption).where(
            GlobalAdoption.institution_id == institution_id,
            GlobalAdoption.question_version_id.in_(ids),
        )
    )
    in_use = list(existing.scalars().all())
    already = {a.question_version_id for a in in_use}
    # US-114: asked for again with a course, a question in use moves to it.
    moved = [a for a in in_use if course_id is not None and a.course_id != course_id]
    for a in moved:
        a.course_id = course_id
    if moved:
        await record_audit(
            session, "global_question.course_set", actor_user_id=actor_id,
            institution_id=institution_id,
            detail={"version_ids": [a.question_version_id for a in moved], "course_id": course_id},
        )
    new_ids = [vid for vid in ids if vid not in already]
    for vid in new_ids:
        session.add(
            GlobalAdoption(
                institution_id=institution_id,
                question_version_id=vid,
                topic_id=topic_id,
                course_id=course_id,
                adopted_by_user_id=actor_id,
            )
        )
    if new_ids:
        await record_audit(
            session,
            "global_question.adopted",
            actor_user_id=actor_id,
            institution_id=institution_id,
            detail={"version_ids": new_ids, "topic_id": topic_id, "course_id": course_id},
        )
    await session.flush()
    return {"adopted": len(new_ids), "already_adopted": len(already)}


async def unadopt(
    session: AsyncSession, institution_id: int, actor_id: int, version_id: int
) -> None:
    """Stop using a global question in future exam pools. Exams that already
    pinned it keep their frozen snapshot."""
    res = await session.execute(
        delete(GlobalAdoption).where(
            GlobalAdoption.institution_id == institution_id,
            GlobalAdoption.question_version_id == version_id,
        )
    )
    if res.rowcount == 0:
        raise AuthError("Question is not adopted", 404)
    await record_audit(
        session,
        "global_question.unadopted",
        actor_user_id=actor_id,
        institution_id=institution_id,
        detail={"version_id": version_id},
    )


async def list_adopted(
    session: AsyncSession, institution_id: int
) -> list[tuple[QuestionVersion, int | None]]:
    """The adopted versions, each with the course it is used for (US-114)."""
    res = await session.execute(
        select(QuestionVersion, GlobalAdoption.course_id)
        .join(GlobalAdoption, GlobalAdoption.question_version_id == QuestionVersion.id)
        .where(GlobalAdoption.institution_id == institution_id)
        .order_by(GlobalAdoption.id)
        .limit(MAX_SEARCH_ROWS)
    )
    return [(v, course_id) for v, course_id in res.all()]


async def stats(session: AsyncSession, institution_id: int) -> dict:
    adopted = (
        await session.execute(
            select(func.count(GlobalAdoption.id)).where(
                GlobalAdoption.institution_id == institution_id
            )
        )
    ).scalar_one()
    own_versions = (
        select(QuestionVersion.id)
        .join(Question, Question.id == QuestionVersion.question_id)
        .where(Question.institution_id == institution_id)
    )
    ai_generated = (
        await session.execute(
            select(func.count(QuestionVersion.id))
            .join(Question, Question.id == QuestionVersion.question_id)
            .where(
                Question.institution_id == institution_id,
                QuestionVersion.generation_job_id.is_not(None),
            )
        )
    ).scalar_one()
    shared = (
        await session.execute(
            select(func.count(Question.id)).where(
                Question.shared_from_version_id.in_(own_versions)
            )
        )
    ).scalar_one()
    return {
        # Each adopted question is one question that did not need generating.
        "reused_from_library": adopted,
        "ai_generated": ai_generated,
        "shared_to_library": shared,
    }

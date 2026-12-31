"""Question-bank domain: immutable versions, review gates, answer-key secrecy."""
from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timezone
from typing import NamedTuple

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    DESCRIPTIVE_TYPES,
    Difficulty,
    Exam,
    ExamQuestion,
    ExamStatus,
    Question,
    QuestionOption,
    QuestionStatus,
    QuestionVersion,
    RoleName,
)
from app.services import notification_service, outcome_service, question_image_service, tenant_refs
from app.schemas_exams import PRACTICE, PRACTICE_LEVEL_MSG, PRACTICE_OBJECTIVE_MSG
from app.services.auth_service import AuthError, record_audit

# Upper bound on rows returned by a single search call (hardening).
MAX_SEARCH_ROWS = 2000

# A marked exam in one of these is about to ask its questions, or has asked them
# without publishing the results yet.
EXAM_AHEAD = (ExamStatus.approved.value, ExamStatus.scheduled.value, ExamStatus.live.value,
              ExamStatus.closed.value, ExamStatus.results_pending.value)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# --- Institution-independent classification (cross-institution reuse) ---
def normalize_label(value: str | None, max_len: int = 128) -> str | None:
    """Lower-case, whitespace-collapsed label; None when blank."""
    if value is None:
        return None
    norm = " ".join(value.strip().lower().split())
    return norm[:max_len] or None


def topics_key(topics: list[str] | None) -> str | None:
    """Encode topics as ",a,b," so a single topic matches portably via LIKE."""
    cleaned: list[str] = []
    for t in topics or []:
        n = normalize_label(t.replace(",", " "))
        if n and n not in cleaned:
            cleaned.append(n)
    if not cleaned:
        return None
    key = "," + ",".join(cleaned) + ","
    return key if len(key) <= 1000 else None


def topics_from_key(key: str | None) -> list[str]:
    return [t for t in (key or "").split(",") if t]


def normalize_text(text: str) -> str:
    return " ".join(text.strip().lower().split())


def apply_classification_filters(stmt, filters):
    """Subject / grade / topic filters shared by private and global search."""
    subject = normalize_label(getattr(filters, "subject", None))
    if subject:
        stmt = stmt.where(QuestionVersion.subject == subject)
    grade = normalize_label(getattr(filters, "grade", None), 64)
    if grade:
        stmt = stmt.where(QuestionVersion.grade_label == grade)
    topic = normalize_label(getattr(filters, "topic", None))
    if topic:
        stmt = stmt.where(QuestionVersion.topics_key.contains(f",{topic},"))
    return stmt


_INHERITED_FIELDS = (
    "course_id", "topic_id", "objective_id", "grade_level_id", "term_id",
    "source", "subject", "grade_label", "topics_key", "bloom_level",
    "source_document_id", "source_section",
)


def _apply_version_fields(v: QuestionVersion, data) -> None:
    v.type = data.type.value
    v.text = data.text
    v.explanation = data.explanation
    v.difficulty = data.difficulty.value
    v.marks = data.marks
    v.bloom_level = data.bloom_level.value if data.bloom_level else None
    v.co_id = data.co_id
    v.course_id = data.course_id
    v.topic_id = data.topic_id
    v.objective_id = data.objective_id
    v.grade_level_id = data.grade_level_id
    v.term_id = data.term_id
    v.source = data.source
    v.numerical_answer = data.numerical_answer
    v.numerical_tolerance = data.numerical_tolerance
    v.model_answer = getattr(data, "model_answer", None)
    v.subject = normalize_label(data.subject)
    v.grade_label = normalize_label(data.grade, 64)
    v.topics_key = topics_key(data.topics)


def _set_image(target, ref) -> None:
    """US-12: point a version or option at an uploaded image (checked by
    question_image_service.check_refs) with its alt text."""
    target.image_id = ref.id if ref is not None else None
    target.image_alt = question_image_service.clean_alt(ref.alt) if ref is not None else None


def _add_options(
    session: AsyncSession, v: QuestionVersion, data, previous: list[QuestionOption] | None = None
) -> None:
    # An option sent without an "image" field keeps the image of the previous
    # version's option with the same text (clients that do not know images).
    kept = {normalize_text(o.text): o for o in previous or [] if o.image_id is not None}
    for idx, opt in enumerate(data.options):
        row = QuestionOption(
            version=v,
            text=opt.text,
            is_correct=opt.is_correct,
            order_index=idx,
        )
        if "image" in opt.model_fields_set:
            _set_image(row, opt.image)
        elif (old := kept.get(normalize_text(opt.text))) is not None:
            row.image_id, row.image_alt = old.image_id, old.image_alt
        session.add(row)


async def create_question(
    session: AsyncSession, institution_id: int, actor_id: int, data
) -> QuestionVersion:
    await tenant_refs.check_same_college(session, institution_id, tenant_refs.question_refs(data))
    await outcome_service.check_tags(session, institution_id, data.course_id, data.co_id)
    await question_image_service.check_refs(
        session, institution_id, question_image_service.payload_refs(data)
    )
    question = Question(
        institution_id=institution_id,
        is_global=False,
        created_by_user_id=actor_id,
        allowed_in_practice=data.for_practice,
    )
    session.add(question)
    await session.flush()

    version = QuestionVersion(
        question_id=question.id,
        version_no=1,
        status=QuestionStatus.draft.value,
        created_by_user_id=actor_id,
    )
    _apply_version_fields(version, data)
    _set_image(version, data.image)
    session.add(version)
    await session.flush()
    _add_options(session, version, data)
    await record_audit(
        session,
        "question.created",
        actor_user_id=actor_id,
        institution_id=institution_id,
        target=str(question.id),
    )
    await session.flush()
    return version


RETIRED_LOCKED = "This question is retired. Restore it before changing it."


async def set_retired(
    session: AsyncSession, institution_id: int, question_id: int, actor_id: int, retired: bool
) -> tuple[Question, bool]:
    """US-13: retire or restore a private question. Retired questions are left
    out of the default search and of future exam pools; exams that already
    pinned a version keep it. Idempotent: returns (question, changed)."""
    q = await _load_question(session, institution_id, question_id)
    if q.withdrawn == retired:
        return q, False
    q.withdrawn = retired
    await record_audit(
        session,
        "question.retired" if retired else "question.restored",
        actor_user_id=actor_id,
        institution_id=institution_id,
        target=str(q.id),
    )
    return q, True


async def set_practice(
    session: AsyncSession, institution_id: int, question_id: int, actor_id: int, allowed: bool
) -> tuple[Question, bool]:
    """US-106: keep a private question for practice (or stop). The flag is on the
    logical question, so no new version is made. US-132: it is then never in a
    marked exam, and stays that way once a student may have seen its answer.
    Idempotent: returns (question, changed)."""
    q = await _load_question(session, institution_id, question_id)
    await session.refresh(q, with_for_update=True)  # a student may be getting it right now
    if q.withdrawn:
        raise AuthError(RETIRED_LOCKED, 409)
    if q.allowed_in_practice == allowed:
        return q, False
    if allowed:
        # US-11: a short-answer or essay question needs marking, and a practice
        # result is instant, so it is never allowed (judged by its latest version).
        latest = (await session.execute(
            select(QuestionVersion.type, QuestionVersion.difficulty)
            .where(QuestionVersion.question_id == q.id)
            .order_by(QuestionVersion.version_no.desc())
            .limit(1)
        )).first()
        if latest is not None and latest.type in DESCRIPTIVE_TYPES:
            raise AuthError(PRACTICE_OBJECTIVE_MSG, 409)
        if latest is not None and latest.difficulty == Difficulty.hard.value:
            raise AuthError(PRACTICE_LEVEL_MSG, 409)
        if await _pinned(session, q.id, Exam.status.in_(EXAM_AHEAD),
                         or_(Exam.exam_type.is_(None), Exam.exam_type != PRACTICE)):
            raise AuthError(
                "This question is in an exam whose results are not published yet. "
                "Allow it in practice after that.", 409)
    elif q.practice_shown:
        raise AuthError("Students have already seen this question in practice, so it stays a practice question", 409)
    elif await _pinned(session, q.id, Exam.exam_type == PRACTICE,
                       Exam.status.not_in((ExamStatus.draft.value, ExamStatus.cancelled.value))):
        raise AuthError("This question is in a practice test, so it stays a practice question", 409)
    q.allowed_in_practice = allowed
    await record_audit(
        session,
        "question.practice_changed",
        actor_user_id=actor_id,
        institution_id=institution_id,
        target=str(q.id),
        detail={"allowed_in_practice": allowed},
    )
    return q, True


async def _pinned(session: AsyncSession, question_id: int, *exams) -> bool:
    """Whether an exam that meets the conditions has a version of the question."""
    return await session.scalar(
        select(ExamQuestion.id)
        .join(QuestionVersion, QuestionVersion.id == ExamQuestion.question_version_id)
        .join(Exam, Exam.id == ExamQuestion.exam_id)
        .where(QuestionVersion.question_id == question_id, *exams).limit(1)
    ) is not None


async def mark_shown(session: AsyncSession, version_ids: Iterable[int]) -> None:
    """US-132: a student gets these in practice, so they stay practice questions.
    Only the first time writes. Locked in order of id, so that students who
    start together never wait for each other in a circle."""
    ids = list(await session.scalars(
        select(Question.id).where(
            Question.practice_shown.is_(False),
            Question.id.in_(select(QuestionVersion.question_id).where(QuestionVersion.id.in_(list(version_ids)))),
        ).order_by(Question.id).with_for_update(key_share=True)
    ))
    if ids:
        await session.execute(update(Question).where(Question.id.in_(ids)).values(practice_shown=True, allowed_in_practice=True))


async def practice_flags(session: AsyncSession, question_ids: list[int]) -> dict[int, bool]:
    """US-106: question id -> allowed in practice, for search results."""
    if not question_ids:
        return {}
    rows = await session.execute(
        select(Question.id, Question.allowed_in_practice).where(Question.id.in_(question_ids))
    )
    return {qid: bool(flag) for qid, flag in rows.all()}


async def _load_question(
    session: AsyncSession, institution_id: int, question_id: int
) -> Question:
    q = await session.get(Question, question_id)
    if q is None or q.institution_id != institution_id:
        raise AuthError("Question not in this institution", 404)
    return q


async def add_version(
    session: AsyncSession, institution_id: int, question_id: int, actor_id: int, data
) -> QuestionVersion:
    """Editing creates a new immutable version; prior versions are untouched."""
    q = await _load_question(session, institution_id, question_id)
    if q.withdrawn:
        raise AuthError(RETIRED_LOCKED, 409)
    if q.allowed_in_practice and data.type.value in DESCRIPTIVE_TYPES:
        raise AuthError(PRACTICE_OBJECTIVE_MSG, 409)
    if q.allowed_in_practice and data.difficulty == Difficulty.hard:
        raise AuthError(PRACTICE_LEVEL_MSG, 409)
    await tenant_refs.check_same_college(session, institution_id, tenant_refs.question_refs(data))
    await question_image_service.check_refs(
        session, institution_id, question_image_service.payload_refs(data)
    )
    res = await session.execute(
        select(QuestionVersion)
        .where(QuestionVersion.question_id == question_id)
        .order_by(QuestionVersion.version_no.desc())
        .limit(1)
    )
    previous = res.scalars().first()
    version = QuestionVersion(
        question_id=question_id,
        version_no=(previous.version_no if previous else 0) + 1,
        status=QuestionStatus.draft.value,
        created_by_user_id=actor_id,
    )
    _apply_version_fields(version, data)
    # US-12: a new image (or null) replaces the old one; left out, it is kept.
    if "image" in data.model_fields_set:
        _set_image(version, data.image)
    elif previous is not None:
        version.image_id, version.image_alt = previous.image_id, previous.image_alt
    # An edit form that only shows the question content must not silently drop
    # its curriculum links or library classification: inherit what was omitted.
    if previous is not None:
        for field in _INHERITED_FIELDS:
            if getattr(version, field) is None and getattr(previous, field) is not None:
                setattr(version, field, getattr(previous, field))
        # The CO is kept only while the version stays on the same course.
        if version.co_id is None and previous.co_id is not None and data.co_id is None:
            if version.course_id == previous.course_id:
                version.co_id = previous.co_id
    if data.course_id is not None or data.co_id is not None:
        await outcome_service.check_tags(
            session, institution_id, version.course_id, data.co_id
        )
    session.add(version)
    await session.flush()
    previous_options = await load_options(session, previous.id) if previous is not None else None
    _add_options(session, version, data, previous_options)
    await record_audit(
        session,
        "question.version_added",
        actor_user_id=actor_id,
        institution_id=institution_id,
        target=str(question_id),
        detail={"version_no": version.version_no},
    )
    await session.flush()
    return version


async def _get_version(
    session: AsyncSession, institution_id: int, version_id: int, *, lock: bool = False
) -> QuestionVersion:
    # Locked when its status is about to change, so that two reviewers cannot
    # both decide the same version.
    v = await session.get(
        QuestionVersion, version_id, with_for_update=lock or None, populate_existing=lock
    )
    if v is None:
        raise AuthError("Version not found", 404)
    await _load_question(session, institution_id, v.question_id)
    return v


async def submit_for_review(
    session: AsyncSession, institution_id: int, version_id: int, actor_id: int
) -> QuestionVersion:
    v = await _get_version(session, institution_id, version_id, lock=True)
    q = await session.get(Question, v.question_id)
    if q is not None and q.withdrawn:
        raise AuthError(RETIRED_LOCKED, 409)
    if v.status not in (QuestionStatus.draft.value, QuestionStatus.rejected.value):
        raise AuthError("Only draft/rejected versions can be submitted", 400)
    v.status = QuestionStatus.in_review.value
    return v


async def review_version(
    session: AsyncSession,
    institution_id: int,
    version_id: int,
    reviewer_id: int,
    approve: bool,
    *,
    reason: str | None = None,
) -> QuestionVersion:
    v = await _get_version(session, institution_id, version_id, lock=True)
    if v.status != QuestionStatus.in_review.value:
        raise AuthError("Version is not awaiting review", 400)
    if approve:
        v.status = QuestionStatus.approved.value
        v.approved_by_user_id = reviewer_id
        v.approved_at = _utcnow()
        v.review_note = None
    else:
        v.status = QuestionStatus.rejected.value
        v.review_note = reason
    await record_audit(
        session,
        "question.reviewed",
        actor_user_id=reviewer_id,
        institution_id=institution_id,
        target=str(v.question_id),
        detail={"version_id": version_id, "approved": approve, "reason": None if approve else reason},
    )
    await notification_service.question_reviewed(
        session, institution_id=institution_id, version_id=version_id,
        author_id=v.created_by_user_id, approved=approve, reviewer_id=reviewer_id,
    )
    return v


async def hod_may_review(
    session: AsyncSession, institution_id: int, version_id: int, current
) -> bool:
    """Owner decision 2026-12-22: an HoD reviews questions of courses in a
    department they head in this college. A refusal is audited; the caller
    commits it and returns 403."""
    from app.models import Course, Department

    v = await _get_version(session, institution_id, version_id)
    dept_id = None
    if v.course_id is not None:
        course = await session.get(Course, v.course_id)
        if course is not None and course.institution_id == institution_id:
            dept_id = course.department_id
    own = set()
    if current.hod_department_ids:
        own = set((await session.scalars(select(Department.id).where(
            Department.id.in_(current.hod_department_ids),
            Department.institution_id == institution_id,
        ))).all())
    if dept_id is not None and dept_id in own:
        return True
    await record_audit(
        session, "question.review_denied", actor_user_id=current.id,
        institution_id=institution_id, target=str(v.question_id),
        detail={"version_id": version_id, "course_department_id": dept_id,
                "reason": "outside_hod_department"},
    )
    return False


HOD_REVIEW_MSG = "You can only review questions of courses in the department you head"
_STATUS_REASON = {
    QuestionStatus.draft.value: "Not submitted for review yet",
    QuestionStatus.in_review.value: "Already in review",
    QuestionStatus.approved.value: "Already approved",
    QuestionStatus.rejected.value: "Already sent back",
}


async def _one_by_one(session: AsyncSession, institution_id: int, version_ids: list[int], expected: set[str], act) -> dict:
    """US-110: ``act`` on each version; one that cannot be changed is reported
    and does not stop the others. In id order, so that two people working on
    the same questions wait for each other instead of deadlocking."""
    done: list[int] = []
    refused: list[dict] = []
    for version_id in sorted(set(version_ids)):
        try:
            v = await _get_version(session, institution_id, version_id, lock=True)
            if v.status not in expected:
                raise AuthError(_STATUS_REASON.get(v.status, "This question cannot be changed now"), 409)
            await act(version_id)
            done.append(version_id)
        except AuthError as exc:
            refused.append({"version_id": version_id, "reason": exc.message})
    return {"done": done, "refused": refused}


async def approve_many(
    session: AsyncSession, institution_id: int, version_ids: list[int], current, *, any_department: bool
) -> dict:
    """The rules, audit events and emails are those of a single approval."""
    async def approve(version_id: int) -> None:
        if not any_department and not await hod_may_review(session, institution_id, version_id, current):
            raise AuthError(HOD_REVIEW_MSG, 403)
        await review_version(session, institution_id, version_id, current.id, True)

    return await _one_by_one(session, institution_id, version_ids, {QuestionStatus.in_review.value}, approve)


async def submit_many(
    session: AsyncSession, institution_id: int, version_ids: list[int], actor_id: int
) -> dict:
    async def submit(version_id: int) -> None:
        await submit_for_review(session, institution_id, version_id, actor_id)

    return await _one_by_one(
        session, institution_id, version_ids,
        {QuestionStatus.draft.value, QuestionStatus.rejected.value}, submit,
    )


async def set_course(
    session: AsyncSession, institution_id: int, version_ids: list[int], course_id: int, current
) -> dict:
    """US-114: an exam draws only questions of its course, so older questions
    without one can get it afterwards. Only an empty course is filled, by a
    College Admin or the author; nothing the students see changes, so the
    version keeps its review and stays pinned where it is."""
    course = await outcome_service.teachable_course(session, current, institution_id, course_id)
    is_admin = current.is_super_admin or RoleName.institution_admin.value in current.roles
    done: list[int] = []
    refused: list[dict] = []
    for version_id in sorted(set(version_ids)):
        try:
            v = await _get_version(session, institution_id, version_id, lock=True)
            if v.course_id is not None:
                raise AuthError("This question already has a course", 409)
            if not is_admin and v.created_by_user_id != current.id:
                raise AuthError("Only its author or a College Admin can set the course", 403)
        except AuthError as exc:
            refused.append({"version_id": version_id, "reason": exc.message})
            continue
        v.course_id = course.id
        done.append(version_id)
    if done:
        await record_audit(
            session, "question.course_set", actor_user_id=current.id,
            institution_id=institution_id, target=f"course:{course.id}",
            detail={"course_id": course.id, "version_ids": done},
        )
    return {"done": done, "refused": refused}


async def review_global_version(
    session: AsyncSession, version_id: int, reviewer_id: int, approve: bool,
    *, reason: str | None = None,
) -> QuestionVersion:
    """Central Academic Reviewer gate for the platform-global shared library."""
    # Locked, so that two reviewers cannot both decide it.
    v = await session.get(QuestionVersion, version_id, with_for_update=True, populate_existing=True)
    if v is None:
        raise AuthError("Version not found", 404)
    q = await session.get(Question, v.question_id)
    if q is None or not q.is_global:
        raise AuthError("Not a global question", 400)
    if v.status != QuestionStatus.in_review.value:
        raise AuthError("Version is not awaiting review", 400)
    if approve:
        v.status = QuestionStatus.approved.value
        v.approved_by_user_id = reviewer_id
        v.approved_at = _utcnow()
        v.review_note = None
    else:
        v.status = QuestionStatus.rejected.value
        v.review_note = reason
    await record_audit(
        session,
        "global_question.reviewed",
        actor_user_id=reviewer_id,
        target=str(v.question_id),
        detail={"version_id": version_id, "approved": approve, "reason": None if approve else reason},
    )
    return v


async def search_global(
    session: AsyncSession, filters, *, can_review: bool = False
) -> list[QuestionVersion]:
    """Search global questions without exposing tenant-private content.

    Only central reviewers may select non-approved workflow states. All other
    callers are restricted to approved versions, regardless of the status
    submitted in their request.
    """
    stmt = (
        select(QuestionVersion)
        .join(Question, Question.id == QuestionVersion.question_id)
        .where(
            Question.is_global.is_(True),
            Question.withdrawn.is_(False),
        )
    )
    if can_review:
        if filters.status is not None:
            stmt = stmt.where(QuestionVersion.status == filters.status)
    else:
        stmt = stmt.where(QuestionVersion.status == QuestionStatus.approved.value)
    if filters.type is not None:
        stmt = stmt.where(QuestionVersion.type == filters.type.value)
    if filters.difficulty is not None:
        stmt = stmt.where(QuestionVersion.difficulty == filters.difficulty.value)
    if getattr(filters, "bloom_level", None) is not None:
        stmt = stmt.where(QuestionVersion.bloom_level == filters.bloom_level.value)
    stmt = apply_classification_filters(stmt, filters)
    res = await session.execute(
        stmt.order_by(QuestionVersion.id).limit(MAX_SEARCH_ROWS)
    )
    return list(res.scalars().all())


async def list_versions(
    session: AsyncSession, institution_id: int, question_id: int
) -> list[QuestionVersion]:
    await _load_question(session, institution_id, question_id)
    res = await session.execute(
        select(QuestionVersion)
        .where(QuestionVersion.question_id == question_id)
        .order_by(QuestionVersion.version_no)
    )
    return list(res.scalars().all())


async def search(
    session: AsyncSession, institution_id: int, filters, *, author_id: int | None = None
) -> list[QuestionVersion]:
    stmt = (
        select(QuestionVersion)
        .join(Question, Question.id == QuestionVersion.question_id)
        .where(
            Question.institution_id == institution_id,
            # US-13: retired questions only when asked for, and then only them.
            Question.withdrawn.is_(bool(getattr(filters, "retired", False))),
        )
    )
    if author_id is not None:
        stmt = stmt.where(QuestionVersion.created_by_user_id == author_id)
    if filters.course_id is not None:
        stmt = stmt.where(QuestionVersion.course_id == filters.course_id)
    if filters.grade_level_id is not None:
        stmt = stmt.where(QuestionVersion.grade_level_id == filters.grade_level_id)
    if filters.term_id is not None:
        stmt = stmt.where(QuestionVersion.term_id == filters.term_id)
    if filters.topic_id is not None:
        stmt = stmt.where(QuestionVersion.topic_id == filters.topic_id)
    if filters.objective_id is not None:
        stmt = stmt.where(QuestionVersion.objective_id == filters.objective_id)
    if filters.type is not None:
        stmt = stmt.where(QuestionVersion.type == filters.type.value)
    if filters.difficulty is not None:
        stmt = stmt.where(QuestionVersion.difficulty == filters.difficulty.value)
    if filters.status is not None:
        stmt = stmt.where(QuestionVersion.status == filters.status)
    if getattr(filters, "co_id", None) is not None:
        stmt = stmt.where(QuestionVersion.co_id == filters.co_id)
    if getattr(filters, "bloom_level", None) is not None:
        stmt = stmt.where(QuestionVersion.bloom_level == filters.bloom_level.value)
    if getattr(filters, "practice", None) is not None:
        stmt = stmt.where(Question.allowed_in_practice.is_(bool(filters.practice)))
    if getattr(filters, "no_course", False):
        stmt = stmt.where(QuestionVersion.course_id.is_(None))
    if getattr(filters, "job_id", None) is not None:
        stmt = stmt.where(QuestionVersion.generation_job_id == filters.job_id)
    if getattr(filters, "question_id", None) is not None:
        stmt = stmt.where(QuestionVersion.question_id == filters.question_id)
    stmt = apply_classification_filters(stmt, filters)
    # Bound result sets so a large question bank cannot be dumped in one call.
    res = await session.execute(stmt.order_by(QuestionVersion.id).limit(MAX_SEARCH_ROWS))
    return list(res.scalars().all())


class Loaded(NamedTuple):
    """A question version with its options in order."""
    version: QuestionVersion
    options: list[QuestionOption]


async def load_questions(session: AsyncSession, version_ids: Iterable[int]) -> dict[int, Loaded]:
    """Many versions in two queries, by id. With their keys, so never return
    them to a student as they are."""
    ids = set(version_ids)
    if not ids:
        return {}
    versions = await session.scalars(select(QuestionVersion).where(QuestionVersion.id.in_(ids)))
    found = {v.id: Loaded(v, []) for v in versions}
    for option in await session.scalars(
        select(QuestionOption).where(QuestionOption.question_version_id.in_(ids))
        .order_by(QuestionOption.order_index, QuestionOption.id)
    ):
        found[option.question_version_id].options.append(option)
    return found


async def load_options(
    session: AsyncSession, version_id: int
) -> list[QuestionOption]:
    res = await session.execute(
        select(QuestionOption)
        .where(QuestionOption.question_version_id == version_id)
        .order_by(QuestionOption.order_index)
    )
    return list(res.scalars().all())


def serialize(
    version: QuestionVersion, options: list[QuestionOption], *, include_keys: bool
) -> dict:
    """Serialize a version. With include_keys=False (student-facing) the answer
    key is omitted entirely — correct flags and numerical answers never leak."""
    data = {
        "question_id": version.question_id,
        "version_id": version.id,
        "version_no": version.version_no,
        "type": version.type,
        "text": version.text,
        "explanation": version.explanation if include_keys else None,
        "difficulty": version.difficulty,
        "marks": version.marks,
        "status": version.status,
        # Tags and course links are staff metadata; students never see them.
        "bloom_level": getattr(version, "bloom_level", None) if include_keys else None,
        "co_id": getattr(version, "co_id", None) if include_keys else None,
        "course_id": getattr(version, "course_id", None) if include_keys else None,
        # US-43: the syllabus section an AI question came from (staff only).
        "source_document_id": getattr(version, "source_document_id", None) if include_keys else None,
        "source_section": getattr(version, "source_section", None) if include_keys else None,
        "review_note": getattr(version, "review_note", None) if include_keys else None,
        "options": [
            {
                "id": o.id,
                "text": o.text,
                "order_index": o.order_index,
                "is_correct": o.is_correct if include_keys else None,
                "image": question_image_service.image_out(
                    getattr(o, "image_id", None), getattr(o, "image_alt", None)
                ),
            }
            for o in options
        ],
        # US-12: the question's image (link and alt text), for staff and students.
        "image": question_image_service.image_out(
            getattr(version, "image_id", None), getattr(version, "image_alt", None)
        ),
        "numerical_answer": version.numerical_answer if include_keys else None,
        "numerical_tolerance": version.numerical_tolerance if include_keys else None,
        # US-11: staff only, like the answer key.
        "model_answer": getattr(version, "model_answer", None) if include_keys else None,
        "subject": getattr(version, "subject", None),
        "grade": getattr(version, "grade_label", None),
        "topics": topics_from_key(getattr(version, "topics_key", None)),
        "ai_generated": getattr(version, "generation_job_id", None) is not None,
    }
    return data


TAGS_FROZEN_MSG = (
    "This question is in an approved exam; edit it to save a new version instead"
)
TAGS_REVIEW_MSG = "Only the College Admin can change tags once a question is in review"


async def set_tags(
    session: AsyncSession, institution_id: int, version_id: int, current, data
) -> QuestionVersion:
    """US-42: change Bloom's level and CO without a new version. Authors may
    retag drafts; the reviewer (College Admin) may retag at any stage, except
    on versions pinned in an exam that is past draft (its coverage is fixed)."""
    from app.models import Exam, ExamQuestion, ExamStatus, RoleName

    v = await _get_version(session, institution_id, version_id)
    is_admin = current.is_super_admin or RoleName.institution_admin.value in current.roles
    if v.status in (QuestionStatus.in_review.value, QuestionStatus.approved.value) and not is_admin:
        raise AuthError(TAGS_REVIEW_MSG, 403)
    pinned = await session.scalar(
        select(Exam.id)
        .join(ExamQuestion, ExamQuestion.exam_id == Exam.id)
        .where(
            ExamQuestion.question_version_id == v.id,
            Exam.status.not_in([ExamStatus.draft.value, ExamStatus.cancelled.value]),
        )
        .limit(1)
    )
    if pinned is not None:
        raise AuthError(TAGS_FROZEN_MSG, 409)
    await outcome_service.check_tags(session, institution_id, v.course_id, data.co_id)
    new_bloom = data.bloom_level.value if data.bloom_level else None
    previous = {"bloom_level": v.bloom_level, "co_id": v.co_id}
    v.bloom_level = new_bloom
    v.co_id = data.co_id
    await record_audit(
        session,
        "question.tags_changed",
        actor_user_id=current.id,
        institution_id=institution_id,
        target=str(v.question_id),
        detail={
            "version_id": v.id,
            "previous": previous,
            "bloom_level": new_bloom,
            "co_id": data.co_id,
        },
    )
    return v

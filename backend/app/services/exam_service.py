"""Exam authoring: lifecycle state machine, selection, approval freeze."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import NamedTuple

from sqlalchemy import Select, and_, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import EXAM_LOCK
from app.models import (
    AttemptStatus,
    ClassGroup,
    Course,
    CourseOffering,
    Department,
    Exam,
    ExamAttempt,
    ExamQuestion,
    ExamStatus,
    GradeLevel,
    Institution,
    QuestionVersion,
    ResultReleaseRule,
    RoleName,
    Term,
)
from app.paging import PAGE_SIZE, page_of
from app.schemas import CurrentUser
from app.schemas_exams import PRACTICE, SKILL_TEST
from app.services.auth_service import AuthError, record_audit
from app.services import exam_choice_service, notification_service, tenant_refs
from app.services.exam_audience import faculty_exam_filter, faculty_teaches

# Server-enforced lifecycle transitions.
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    ExamStatus.draft.value: {ExamStatus.awaiting_approval.value, ExamStatus.cancelled.value},
    ExamStatus.awaiting_approval.value: {
        ExamStatus.approved.value,
        ExamStatus.draft.value,
        ExamStatus.cancelled.value,
    },
    ExamStatus.approved.value: {
        ExamStatus.scheduled.value,
        ExamStatus.draft.value,
        ExamStatus.cancelled.value,
    },
    ExamStatus.scheduled.value: {
        ExamStatus.draft.value,
        ExamStatus.live.value,
        ExamStatus.cancelled.value,
    },
    ExamStatus.live.value: {ExamStatus.closed.value},
    ExamStatus.closed.value: {ExamStatus.results_pending.value},
    ExamStatus.results_pending.value: {ExamStatus.published.value},
    ExamStatus.published.value: {ExamStatus.archived.value},
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _require_transition(exam: Exam, new_status: str) -> None:
    allowed = ALLOWED_TRANSITIONS.get(exam.status, set())
    if new_status not in allowed:
        current = exam.status.replace("_", " ")
        raise AuthError(
            f"This action isn't available while the exam is {current}. "
            "Refresh the page to see its latest status.",
            409,
        )


def _is_admin(current: CurrentUser) -> bool:
    return current.is_super_admin or RoleName.institution_admin.value in current.roles


HOD_OUTSIDE_DEPARTMENT = "You can only approve or reject exams of the department you head"


class ExamRow(NamedTuple):
    exam: Exam
    class_group: str | None
    offering: str | None
    department_id: int | None


async def exam_department_id(session: AsyncSession, exam: Exam) -> int | None:
    """The exam's department: its course's department (offering course first)."""
    course_id = exam.course_id
    if exam.course_offering_id is not None:
        off = await session.get(CourseOffering, exam.course_offering_id)
        if off is not None:
            course_id = off.course_id
    if course_id is None:
        return None
    course = await session.get(Course, course_id)
    return course.department_id if course else None


async def hod_may_decide(
    session: AsyncSession, institution_id: int, exam_id: int, current: CurrentUser, action: str
) -> bool:
    """US-33: an HoD may approve/reject only exams of a department they head in
    this college. A refusal is audited; the caller commits it and returns 403."""
    exam = await _load_exam(session, institution_id, exam_id)
    dept_id = await exam_department_id(session, exam)
    own = set()
    if current.hod_department_ids:
        own = set((await session.scalars(select(Department.id).where(
            Department.id.in_(current.hod_department_ids),
            Department.institution_id == institution_id,
        ))).all())
    if dept_id is not None and dept_id in own:
        return True
    await record_audit(
        session, "exam.approval_denied", actor_user_id=current.id,
        institution_id=institution_id, target=str(exam_id),
        detail={"action": action, "exam_department_id": dept_id, "reason": "outside_hod_department"},
    )
    return False


def hod_exam_filter(current: CurrentUser):
    """Exams whose course belongs to a department the user heads."""
    courses = select(Course.id).where(Course.department_id.in_(current.hod_department_ids))
    offerings = select(CourseOffering.id).where(CourseOffering.course_id.in_(courses))
    return or_(Exam.course_offering_id.in_(offerings),
               and_(Exam.course_offering_id.is_(None), Exam.course_id.in_(courses)))


async def _check_author_scope(
    session: AsyncSession,
    current: CurrentUser,
    institution_id: int,
    offering_id: int | None,
    class_group_id: int | None,
) -> None:
    """Faculty may author only for course offerings they teach (US-32)."""
    if _is_admin(current):
        return
    if RoleName.teacher.value not in current.roles:
        raise AuthError("Not permitted to author exams", 403)
    if offering_id is None and class_group_id is None:
        raise AuthError("Choose a course offering you teach", 400)
    if not await faculty_teaches(session, institution_id, current.id, offering_id, class_group_id):
        raise AuthError("You do not teach this course offering", 403)


async def _resolve_target(
    session: AsyncSession, institution_id: int, data
) -> tuple[CourseOffering | None, int | None]:
    """Work out (offering, class_group_id) for a create/update payload.

    A course offering is the US-32 target. A payload that still names only a
    class group (pre-US-32 clients) is linked to that group's migrated offering.
    """
    if data.course_offering_id is not None:
        off = await session.get(CourseOffering, data.course_offering_id)
        if off is None or off.institution_id != institution_id:
            raise AuthError("Course offering not found in this college", 404)
        return off, off.legacy_class_group_id
    if data.class_group_id is not None:
        cg = await session.get(ClassGroup, data.class_group_id)
        if cg is None or cg.institution_id != institution_id:
            raise AuthError("Section not found in this college", 404)
        off = await session.scalar(
            select(CourseOffering).where(
                CourseOffering.institution_id == institution_id,
                CourseOffering.legacy_class_group_id == data.class_group_id,
            ).limit(1)
        )
        return off, data.class_group_id
    return None, None


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


_TYPE_LABELS = {
    "single_mcq": "single-choice",
    "multi_mcq": "multi-select",
    "true_false": "true/false",
    "numerical": "numerical",
    "short_answer": "short-answer",
    "essay": "essay",
}


def _describe_rule(rule: dict) -> str:
    """Human wording for a blueprint rule, e.g. 'easy single-choice questions'."""
    words = []
    if rule.get("difficulty"):
        words.append(str(rule["difficulty"]))
    words.append(_TYPE_LABELS.get(rule.get("type") or "", "any-type"))
    text = " ".join(words) + " questions"
    if rule.get("topic_id"):
        text += " on the chosen topic"
    text = text.capitalize()
    if rule.get("topic"):
        text += f' on "{rule["topic"]}"'
    if rule.get("bloom_level"):
        text += f" at Bloom's level {str(rule['bloom_level']).capitalize()}"
    if rule.get("co_code"):
        text += f" for {rule['co_code']}"
    elif rule.get("co_id"):
        text += " for the chosen course outcome"
    return text


RULE_CO_MSG = "Choose a course outcome of this exam's course"


async def _check_rule_outcomes(
    session: AsyncSession, institution_id: int, exam: Exam
) -> None:
    """US-42: a blueprint rule's CO must belong to the exam's course. The code
    is stored on the rule so messages can name it."""
    from app.models import CourseOutcome

    for rule in exam.distribution or []:
        co_id = rule.get("co_id")
        if not co_id:
            rule.pop("co_code", None)
            continue
        o = await session.get(CourseOutcome, co_id)
        if (
            o is None or o.institution_id != institution_id
            or exam.course_id is None or o.course_id != exam.course_id
        ):
            raise AuthError(RULE_CO_MSG, 422)
        rule["co_code"] = o.code


async def _institution_zone(session: AsyncSession, institution_id: int) -> str:
    inst = await session.get(Institution, institution_id)
    return (inst.time_zone if inst and inst.time_zone else "UTC")


def time_transition_due(exam: Exam, now: datetime) -> bool:
    """True when the clock alone would move this exam forward (no side effects)."""
    if exam.status == ExamStatus.scheduled.value:
        return exam.start_at is not None and now >= _aware(exam.start_at)
    if exam.status == ExamStatus.live.value:
        return exam.end_at is not None and now > _aware(exam.end_at)
    return exam.status == ExamStatus.closed.value and exam.results_published


def sync_time_status(exam: Exam, now: datetime | None = None) -> bool:
    """Advance scheduled -> live -> closed from the clock.

    Nothing else moves an exam through its window, so every read/mutation
    path calls this; it is idempotent and only ever moves forward.
    Returns True when the status changed.
    """
    now = now or _utcnow()
    before = exam.status
    if (
        exam.status == ExamStatus.scheduled.value
        and exam.start_at is not None
        and now >= _aware(exam.start_at)
    ):
        exam.status = ExamStatus.live.value
    if (
        exam.status == ExamStatus.live.value
        and exam.end_at is not None
        and now > _aware(exam.end_at)
    ):
        exam.status = ExamStatus.closed.value
    # Exams whose results were released before this rule existed (while still
    # open) land on "published" once they close, matching their results.
    if exam.status == ExamStatus.closed.value and exam.results_published:
        exam.status = ExamStatus.published.value
    return exam.status != before


async def _sync_and_release(session: AsyncSession, exam: Exam) -> None:
    """Clock-driven status plus the "after close" auto-release (US-01)."""
    from app.services.scoring_service import release_if_due

    await release_if_due(session, exam)


async def _load_exam(
    session: AsyncSession, institution_id: int, exam_id: int, *, lock: bool = False
) -> Exam:
    """``lock`` when the exam is about to change, so that two people deciding
    at once are taken one after the other."""
    exam = await session.get(
        Exam, exam_id, with_for_update=EXAM_LOCK if lock else None, populate_existing=lock
    )
    if exam is None or exam.institution_id != institution_id:
        raise AuthError("Exam not in this institution", 404)
    await _sync_and_release(session, exam)
    return exam


async def _visible_exams(
    session: AsyncSession, institution_id: int, current: CurrentUser, course_offering_id: int | None = None
) -> Select:
    """`ExamRow`s of the exams this person sees, newest first: admins every
    exam, faculty their own and those of offerings they teach."""
    stmt = (
        select(Exam, ClassGroup.name, CourseOffering.name, Course.department_id)
        .outerjoin(ClassGroup, ClassGroup.id == Exam.class_group_id)
        .outerjoin(CourseOffering, CourseOffering.id == Exam.course_offering_id)
        # The offering's course first, as in exam_department_id.
        .outerjoin(Course, Course.id == func.coalesce(CourseOffering.course_id, Exam.course_id))
        .where(Exam.institution_id == institution_id)
        .order_by(Exam.id.desc())
    )
    if not _is_admin(current):
        scope = faculty_exam_filter(institution_id, current.id)
        if current.hod_department_ids:
            scope = or_(scope, hod_exam_filter(current))
        stmt = stmt.where(scope)
    if course_offering_id is not None:
        stmt = stmt.where(Exam.course_offering_id == course_offering_id)
    # The clock may have moved exams on since they were last read, and the
    # filter below goes by status. In one order everywhere, because each may
    # lock its exam.
    now = _utcnow()
    for exam in (await session.scalars(
        stmt.with_only_columns(Exam).order_by(None).order_by(Exam.id).where(or_(
            and_(Exam.status == ExamStatus.scheduled.value, Exam.start_at <= now),
            and_(Exam.status == ExamStatus.live.value, Exam.end_at <= now),
            and_(Exam.status == ExamStatus.closed.value, or_(
                Exam.result_release_rule == ResultReleaseRule.after_close.value,
                Exam.results_published.is_(True))),
        ))
    )).all():
        await _sync_and_release(session, exam)
    await session.flush()
    return stmt


async def all_exams(session: AsyncSession, institution_id: int, current: CurrentUser) -> list[ExamRow]:
    """For counting; a list for a person goes in pages (`list_exams`)."""
    stmt = await _visible_exams(session, institution_id, current)
    return [ExamRow(*row) for row in (await session.execute(stmt)).all()]


async def list_exams(
    session: AsyncSession, institution_id: int, current: CurrentUser, *,
    q: str | None = None, status: str | None = None, archived: bool = True,
    course_offering_id: int | None = None, page: int | None = None, page_size: int = PAGE_SIZE,
) -> tuple[list[ExamRow], dict | None]:
    """``q`` looks in the title and the names of the offering and section;
    ``archived`` False leaves archived exams out unless ``status`` asks for them."""
    stmt = await _visible_exams(session, institution_id, current, course_offering_id)
    if status:
        stmt = stmt.where(Exam.status == status)
    elif not archived:
        stmt = stmt.where(Exam.status != ExamStatus.archived.value)
    words = " ".join((q or "").split()).lower()
    if words:
        stmt = stmt.where(or_(*[
            func.lower(column).contains(words, autoescape=True)
            for column in (Exam.title, CourseOffering.name, ClassGroup.name)
        ]))
    stmt, pages = await page_of(session, stmt, page, page_size)
    return [ExamRow(*row) for row in (await session.execute(stmt)).all()], pages


async def ensure_can_view(
    session: AsyncSession, institution_id: int, exam_id: int, current: CurrentUser
) -> None:
    """Faculty may open only the exams they could list (author, teaches the
    offering or class group, HoD of its department); others get 404."""
    if _is_admin(current):
        return
    scope = faculty_exam_filter(institution_id, current.id)
    if current.hod_department_ids:
        scope = or_(scope, hod_exam_filter(current))
    found = await session.scalar(
        select(Exam.id).where(
            Exam.id == exam_id, Exam.institution_id == institution_id, scope
        )
    )
    if found is None:
        raise AuthError("Exam not found", 404)


async def target_names(session: AsyncSession, exam: Exam) -> tuple[str | None, str | None]:
    """(class group name, offering name) for a single exam response."""
    cg = await session.get(ClassGroup, exam.class_group_id) if exam.class_group_id else None
    off = await session.get(CourseOffering, exam.course_offering_id) if exam.course_offering_id else None
    return (cg.name if cg else None, off.name if off else None)


async def close_now(
    session: AsyncSession, institution_id: int, exam_id: int, admin: CurrentUser
) -> Exam:
    """End the exam window early. In-progress attempts are submitted with what was saved."""
    exam = await _load_exam(session, institution_id, exam_id, lock=True)
    if exam.status == ExamStatus.closed.value:
        return exam  # idempotent
    if exam.status not in (ExamStatus.scheduled.value, ExamStatus.live.value):
        raise AuthError("Only a scheduled or live exam can be closed", 409)
    now = _utcnow()
    if exam.end_at is None or _aware(exam.end_at) > now:
        exam.end_at = now
    if exam.start_at is not None and _aware(exam.start_at) > now:
        exam.start_at = now
    exam.status = ExamStatus.closed.value
    res = await session.execute(
        select(ExamAttempt).where(
            ExamAttempt.exam_id == exam_id,
            ExamAttempt.status == AttemptStatus.in_progress.value,
        ).order_by(ExamAttempt.id).with_for_update()
    )
    finalized = 0
    for attempt in res.scalars().all():
        attempt.status = AttemptStatus.submitted.value
        attempt.auto_submitted = True
        attempt.submitted_at = now
        finalized += 1
    await record_audit(
        session, "exam.closed", actor_user_id=admin.id,
        institution_id=institution_id, target=str(exam_id),
        detail={"auto_submitted_attempts": finalized},
    )
    await _sync_and_release(session, exam)  # "after close" exams publish now
    return exam


_CANCELLABLE = (
    ExamStatus.draft.value,
    ExamStatus.awaiting_approval.value,
    ExamStatus.approved.value,
    ExamStatus.scheduled.value,
)


async def cancel(
    session: AsyncSession, institution_id: int, exam_id: int, admin: CurrentUser, reason: str
) -> Exam:
    """Call off an exam before it goes live. Students never see a cancelled exam."""
    exam = await _load_exam(session, institution_id, exam_id, lock=True)
    if exam.status == ExamStatus.cancelled.value:
        return exam  # idempotent
    if exam.status == ExamStatus.live.value:
        raise AuthError(
            "This exam is live, so it can't be cancelled. Close the exam instead.", 409
        )
    if exam.status not in _CANCELLABLE:
        current = exam.status.replace("_", " ")
        raise AuthError(f"An exam that is {current} can't be cancelled.", 409)
    _require_transition(exam, ExamStatus.cancelled.value)
    previous = exam.status
    exam.status = ExamStatus.cancelled.value
    await record_audit(
        session, "exam.cancelled", actor_user_id=admin.id,
        institution_id=institution_id, target=str(exam_id),
        detail={"reason": reason, "previous_status": previous},
    )
    return exam


async def archive(
    session: AsyncSession, institution_id: int, exam_id: int, admin: CurrentUser
) -> Exam:
    """Retire an exam whose results are out. Students keep their released results."""
    exam = await _load_exam(session, institution_id, exam_id, lock=True)
    if exam.status == ExamStatus.archived.value:
        return exam  # idempotent
    if exam.status != ExamStatus.published.value or not exam.results_published:
        raise AuthError("Only an exam whose results are published can be archived.", 409)
    _require_transition(exam, ExamStatus.archived.value)
    exam.status = ExamStatus.archived.value
    await record_audit(
        session, "exam.archived", actor_user_id=admin.id,
        institution_id=institution_id, target=str(exam_id),
    )
    return exam


def _apply(exam: Exam, data, offering: CourseOffering | None, class_group_id: int | None) -> None:
    exam.title = data.title
    exam.course_id = offering.course_id if offering and offering.course_id else data.course_id
    exam.grade_level_id = data.grade_level_id
    exam.term_id = offering.term_id if offering and offering.term_id else data.term_id
    exam.class_group_id = class_group_id
    exam.course_offering_id = offering.id if offering else None
    exam.exam_type = data.exam_type
    exam.weightage = data.weightage
    exam.original_exam_id = data.original_exam_id
    exam.pass_mark = data.pass_mark
    exam.skill_name = data.skill_name
    exam.pass_percent = data.pass_percent
    exam.duration_minutes = data.duration_minutes
    exam.attempt_limit = data.attempt_limit
    exam.distribution = [r.model_dump(mode="json") for r in data.distribution]
    exam.randomize = data.randomize
    exam.late_entry_minutes = data.late_entry_minutes
    exam.negative_marking = data.negative_marking
    exam.result_release_rule = data.result_release_rule.value
    exam.timezone = data.timezone
    exam.start_at = data.start_at
    exam.end_at = data.end_at


REGULAR_ORIGINAL_MSG = "Choose a regular exam as the original"
_HELD = (ExamStatus.closed.value, ExamStatus.results_pending.value,
         ExamStatus.published.value, ExamStatus.archived.value)


async def _check_supplementary(session: AsyncSession, institution_id: int, exam: Exam) -> None:
    """US-108: a supplementary exam's original is a held, regular exam (not a
    practice test, US-106) of the same college and course offering; the pass
    mark is within its total marks.
    Other exam types carry no original or pass mark."""
    from app.schemas_exams import PASS_MARK_MSG, SUPPLEMENTARY

    if exam.exam_type != SUPPLEMENTARY:
        exam.original_exam_id = None
        exam.pass_mark = None
        return
    exam.weightage = None  # it counts in the original's slot
    original = await session.get(Exam, exam.original_exam_id)
    if original is None or original.institution_id != institution_id:
        raise AuthError("Original exam not found in this college", 404)
    if (original.exam_type in (SUPPLEMENTARY, PRACTICE, SKILL_TEST)
            or original.original_exam_id is not None):
        # US-106, US-130: what never counts cannot be an original.
        raise AuthError(REGULAR_ORIGINAL_MSG, 422)
    if exam.course_offering_id is None or original.course_offering_id != exam.course_offering_id:
        raise AuthError("Choose an original exam of the same course offering", 422)
    if original.status not in _HELD:
        raise AuthError("The original exam has not been held yet", 422)
    total = int((original.frozen_snapshot or {}).get("total_marks") or 0)
    if exam.pass_mark is None or exam.pass_mark > total:
        raise AuthError(f"{PASS_MARK_MSG} ({total})", 422)


async def create_exam(
    session: AsyncSession, institution_id: int, current: CurrentUser, data
) -> Exam:
    offering, class_group_id = await _resolve_target(session, institution_id, data)
    await _check_author_scope(
        session, current, institution_id, offering.id if offering else None, class_group_id
    )
    exam = Exam(
        institution_id=institution_id,
        created_by_user_id=current.id,
        status=ExamStatus.draft.value,
    )
    zone = data.timezone or await _institution_zone(session, institution_id)
    _apply(exam, data, offering, class_group_id)
    exam.timezone = zone  # before any query, which would write the exam
    await tenant_refs.check_same_college(session, institution_id, [
        (Course, exam.course_id), (GradeLevel, exam.grade_level_id), (Term, exam.term_id),
    ])
    await _check_rule_outcomes(session, institution_id, exam)
    exam.chosen_question_ids = data.chosen_question_ids
    await exam_choice_service.check(session, exam)
    await _check_supplementary(session, institution_id, exam)
    session.add(exam)
    await record_audit(
        session, "exam.created", actor_user_id=current.id,
        institution_id=institution_id, target=data.title,
        detail={
            "course_offering_id": exam.course_offering_id,
            "exam_type": exam.exam_type,
            "weightage": str(exam.weightage) if exam.weightage is not None else None,
            "original_exam_id": exam.original_exam_id,
            "pass_mark": str(exam.pass_mark) if exam.pass_mark is not None else None,
        },
    )
    await session.flush()
    return exam


async def update_exam(
    session: AsyncSession, institution_id: int, exam_id: int, current: CurrentUser, data
) -> Exam:
    exam = await _load_exam(session, institution_id, exam_id, lock=True)
    if exam.status != ExamStatus.draft.value:
        raise AuthError("Only draft exams can be edited; reopen to change", 409)
    # Faculty must teach both the exam's current offering and the new one.
    if exam.course_offering_id is not None or exam.class_group_id is not None:
        await _check_author_scope(
            session, current, institution_id, exam.course_offering_id, exam.class_group_id
        )
    elif not _is_admin(current) and exam.created_by_user_id != current.id:
        raise AuthError("Exam not found", 404)  # a College Admin's exam for the whole college
    offering, class_group_id = await _resolve_target(session, institution_id, data)
    await _check_author_scope(
        session, current, institution_id, offering.id if offering else None, class_group_id
    )
    zone = data.timezone or exam.timezone or await _institution_zone(session, institution_id)
    course_before = await exam_choice_service.exam_course_id(session, exam)
    _apply(exam, data, offering, class_group_id)
    exam.timezone = zone  # before any query, which would write the exam
    await tenant_refs.check_same_college(session, institution_id, [
        (Course, exam.course_id), (GradeLevel, exam.grade_level_id), (Term, exam.term_id),
    ])
    await _check_rule_outcomes(session, institution_id, exam)
    if "chosen_question_ids" in data.model_fields_set:
        exam.chosen_question_ids = data.chosen_question_ids
    elif await exam_choice_service.exam_course_id(session, exam) != course_before:
        exam.chosen_question_ids = None  # they belong to the other course
    await exam_choice_service.check(session, exam)
    await _check_supplementary(session, institution_id, exam)
    await record_audit(
        session, "exam.updated", actor_user_id=current.id,
        institution_id=institution_id, target=str(exam_id),
    )
    return exam


async def submit_for_approval(
    session: AsyncSession, institution_id: int, exam_id: int, current: CurrentUser
) -> Exam:
    exam = await _load_exam(session, institution_id, exam_id, lock=True)
    await _check_author_scope(
        session, current, institution_id, exam.course_offering_id, exam.class_group_id
    )
    _require_transition(exam, ExamStatus.awaiting_approval.value)
    if not exam.distribution and not exam.chosen_question_ids:
        raise AuthError("Choose questions or add a blueprint rule before submission", 400)
    exam.status = ExamStatus.awaiting_approval.value
    await notification_service.exam_waiting(
        session, exam, department_id=await exam_department_id(session, exam), actor_id=current.id,
    )
    await record_audit(
        session, "exam.submitted", actor_user_id=current.id,
        institution_id=institution_id, target=str(exam_id),
    )
    return exam


def is_practice(exam: Exam) -> bool:
    """US-106: a practice test (unmarked, unlimited tries, answers shown after submit)."""
    return exam.exam_type == PRACTICE


async def approve(
    session: AsyncSession, institution_id: int, exam_id: int, admin: CurrentUser
) -> Exam:
    exam = await _load_exam(session, institution_id, exam_id, lock=True)
    _require_transition(exam, ExamStatus.approved.value)

    # Select an approved pool satisfying the blueprint; block on insufficiency.
    # US-115: the questions chosen by hand come first; the rules fill the rest.
    await exam_choice_service.check(session, exam)
    chosen, _ = await exam_choice_service.resolve(session, exam)
    selected: list[int] = [v.id for v in chosen]
    total_marks = sum(v.marks for v in chosen)
    practice = is_practice(exam)
    course_id = await exam_choice_service.exam_course_id(session, exam)
    drawn, shortfalls = await exam_choice_service.draw(session, exam, chosen=set(selected))
    for versions in drawn:
        selected += [v.id for v in versions]
        total_marks += sum(v.marks for v in versions)

    no_course = 0
    if shortfalls and course_id is not None:
        # US-114: the likely reason in colleges with older questions.
        no_course = max([
            await exam_choice_service.without_course(session, institution_id, s["rule"], practice=practice)
            for s in shortfalls
        ])
    hint = (
        " Some matching questions have no course, so no exam draws them: set their course in "
        "the question bank, or choose them by hand."
    ) if no_course else ""
    if shortfalls and not practice and any([
        await exam_choice_service.left_for_practice(session, institution_id, s["rule"], course_id=course_id)
        for s in shortfalls
    ]):
        hint += (
            " Some matching questions are kept for practice, so students may have seen their answers "
            "and no marked exam can use them."
        )
    if shortfalls and practice:
        lines = "; ".join(
            f"{_describe_rule(s['rule'])}: needs {s['needed']}, "
            f"only {s['available']} approved and allowed in practice"
            for s in shortfalls
        )
        raise AuthError(
            "Not enough approved questions allowed in practice for this practice test. "
            f"{lines}. Mark more approved questions \"Practice only\" in the "
            f"question bank, or reduce the counts in the blueprint.{hint}",
            400,
        )
    if shortfalls:
        lines = "; ".join(
            f"{_describe_rule(s['rule'])}: needs {s['needed']}, only {s['available']} approved"
            for s in shortfalls
        )
        raise AuthError(
            f"Not enough approved questions {'of this course ' if course_id else ''}for this exam. "
            f"{lines}. Approve more questions in the question bank (or adopt them "
            f"from the shared library), or reduce the counts in the blueprint.{hint}",
            400,
        )

    # Pin the selected versions.
    await session.execute(delete(ExamQuestion).where(ExamQuestion.exam_id == exam_id))
    for idx, vid in enumerate(selected):
        session.add(
            ExamQuestion(exam_id=exam_id, question_version_id=vid, order_index=idx)
        )

    exam.num_questions = len(selected)
    exam.status = ExamStatus.approved.value
    exam.frozen = True
    exam.approved_by_user_id = admin.id
    exam.rejection_reason = None
    exam.rejected_at = None
    exam.approved_at = _utcnow()
    exam.frozen_snapshot = {
        "title": exam.title,
        "distribution": exam.distribution,
        "duration_minutes": exam.duration_minutes,
        "attempt_limit": exam.attempt_limit,
        "randomize": exam.randomize,
        "negative_marking": exam.negative_marking,
        "result_release_rule": exam.result_release_rule,
        "total_marks": total_marks,
        "question_version_ids": selected,
        "chosen": len(chosen),
    }
    await record_audit(
        session, "exam.approved", actor_user_id=admin.id,
        institution_id=institution_id, target=str(exam_id),
        detail={"num_questions": len(selected), "chosen_by_hand": len(chosen), "total_marks": total_marks},
    )
    await notification_service.exam_decided(session, exam, approved=True, actor_id=admin.id)
    return exam


async def reject(
    session: AsyncSession, institution_id: int, exam_id: int, admin: CurrentUser, reason: str
) -> Exam:
    exam = await _load_exam(session, institution_id, exam_id, lock=True)
    _require_transition(exam, ExamStatus.draft.value)
    exam.status = ExamStatus.draft.value
    exam.rejection_reason = reason
    exam.rejected_at = datetime.now(timezone.utc)
    await record_audit(
        session, "exam.rejected", actor_user_id=admin.id,
        institution_id=institution_id, target=str(exam_id), detail={"reason": reason},
    )
    await notification_service.exam_decided(session, exam, approved=False, actor_id=admin.id)
    return exam


async def schedule(
    session: AsyncSession, institution_id: int, exam_id: int, admin: CurrentUser, data
) -> Exam:
    exam = await _load_exam(session, institution_id, exam_id, lock=True)
    _require_transition(exam, ExamStatus.scheduled.value)
    zone = data.timezone or await _institution_zone(session, institution_id)
    exam.start_at = data.start_at
    exam.end_at = data.end_at
    exam.timezone = zone
    exam.status = ExamStatus.scheduled.value
    await record_audit(
        session, "exam.scheduled", actor_user_id=admin.id,
        institution_id=institution_id, target=str(exam_id),
    )
    await notification_service.exam_scheduled(session, exam)
    return exam


async def reopen(
    session: AsyncSession, institution_id: int, exam_id: int, admin: CurrentUser
) -> Exam:
    """Material change after approval requires renewed approval."""
    exam = await _load_exam(session, institution_id, exam_id, lock=True)
    if exam.status not in (ExamStatus.approved.value, ExamStatus.scheduled.value):
        raise AuthError("Only approved/scheduled exams can be reopened", 409)
    await session.execute(delete(ExamQuestion).where(ExamQuestion.exam_id == exam_id))
    exam.status = ExamStatus.draft.value
    exam.frozen = False
    exam.frozen_snapshot = None
    exam.approved_by_user_id = None
    exam.approved_at = None
    exam.num_questions = 0
    await record_audit(
        session, "exam.reopened", actor_user_id=admin.id,
        institution_id=institution_id, target=str(exam_id),
    )
    return exam


async def get_exam(
    session: AsyncSession, institution_id: int, exam_id: int
) -> Exam:
    return await _load_exam(session, institution_id, exam_id)


async def preview_questions(
    session: AsyncSession, institution_id: int, exam_id: int
) -> list[dict]:
    """Staff preview — answer keys are NOT included (student-safe)."""
    from app.services import question_service

    exam = await _load_exam(session, institution_id, exam_id)
    versions = list((await session.scalars(
        select(QuestionVersion)
        .join(ExamQuestion, ExamQuestion.question_version_id == QuestionVersion.id)
        .where(ExamQuestion.exam_id == exam_id)
        .order_by(ExamQuestion.order_index)
    )).all())
    lost: list[QuestionVersion] = []
    if not versions:
        # US-115: before approval, the questions chosen by hand so far.
        versions, lost = await exam_choice_service.resolve(session, exam)
    options = await exam_choice_service.options_by_version(session, [v.id for v in versions + lost])
    practised = await question_service.practice_flags(session, [v.question_id for v in versions + lost])
    out = []
    for v in versions + lost:
        item = question_service.serialize(v, options[v.id], include_keys=False)
        item["allowed_in_practice"] = practised.get(v.question_id, False)  # US-132: must be removed from a marked exam
        # US-42: staff see the tags (never the answer key).
        item["bloom_level"] = v.bloom_level
        item["co_id"] = v.co_id
        if v in lost:
            item["unavailable"] = True
        out.append(item)
    from app.services import outcome_service

    return await outcome_service.attach_codes(session, out)

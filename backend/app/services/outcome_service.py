"""US-42: Course Outcomes, Bloom's levels and CO/Bloom coverage of an exam."""
from __future__ import annotations

import re

from sqlalchemy import false, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    BloomLevel,
    Course,
    CourseOffering,
    CourseOutcome,
    Department,
    Exam,
    ExamQuestion,
    OfferingFaculty,
    QuestionVersion,
    RoleName,
)
from app.schemas import CurrentUser
from app.services.auth_service import AuthError, record_audit

MAX_OUTCOMES = 20
BLOOM_ORDER = [b.value for b in BloomLevel]
BLOOM_LABELS = {b: b.capitalize() for b in BLOOM_ORDER}

COURSE_MSG = "Choose a course of this college"
NOT_TAUGHT_MSG = "Choose a course you teach"
CODE_MSG = "Enter a code like CO1 (letters and numbers, up to 16 characters)"
MANAGE_MSG = (
    "Only the College Admin, the Head of Department or faculty who teach this "
    "course can change its outcomes"
)
NOT_FOUND_MSG = "Course outcome not found"
MAX_MSG = f"A course can have up to {MAX_OUTCOMES} outcomes"
CO_COURSE_MSG = "Choose a course outcome of this question's course"
CO_NEEDS_COURSE_MSG = "Choose the course before its course outcome"

_CODE_RE = re.compile(r"^[A-Z0-9][A-Z0-9._-]{0,15}$")

# Variants an AI model (or a spreadsheet) may use for a Bloom's level.
_BLOOM_ALIASES = {
    "remember": "remember", "remembering": "remember", "recall": "remember",
    "knowledge": "remember", "l1": "remember", "k1": "remember",
    "understand": "understand", "understanding": "understand",
    "comprehension": "understand", "l2": "understand", "k2": "understand",
    "apply": "apply", "applying": "apply", "application": "apply",
    "l3": "apply", "k3": "apply",
    "analyze": "analyze", "analyse": "analyze", "analyzing": "analyze",
    "analysing": "analyze", "analysis": "analyze", "l4": "analyze", "k4": "analyze",
    "evaluate": "evaluate", "evaluating": "evaluate", "evaluation": "evaluate",
    "l5": "evaluate", "k5": "evaluate",
    "create": "create", "creating": "create", "synthesis": "create",
    "l6": "create", "k6": "create",
}


def normalize_code(value: str | None) -> str | None:
    """'co 1' -> 'CO1'; None when it is not a valid code."""
    if value is None:
        return None
    code = "".join(str(value).split()).upper()
    return code if _CODE_RE.match(code) else None


def normalize_bloom(value) -> str | None:
    if value is None:
        return None
    key = "".join(str(value).split()).lower().rstrip(".")
    return _BLOOM_ALIASES.get(key)


def outcome_out(o: CourseOutcome, used: int = 0) -> dict:
    return {
        "id": o.id,
        "course_id": o.course_id,
        "code": o.code,
        "description": o.description,
        "question_count": used,
    }


def _code_key(code: str) -> tuple:
    """Natural order: CO2 before CO10."""
    m = re.match(r"^(.*?)(\d+)$", code)
    return (m.group(1), int(m.group(2)), code) if m else (code, -1, code)


async def course_of(session: AsyncSession, institution_id: int, course_id: int) -> Course:
    course = await session.get(Course, course_id)
    if course is None or course.institution_id != institution_id:
        raise AuthError(COURSE_MSG, 422)
    return course


async def teachable_course(
    session: AsyncSession, current: CurrentUser, institution_id: int, course_id: int
) -> Course:
    """A course this person may write questions for in bulk (AI, import): any
    for College Admins, else one they teach an offering of (US-40, US-109)."""
    course = await course_of(session, institution_id, course_id)
    if current.is_super_admin or RoleName.institution_admin.value in current.roles:
        return course
    teaches = await session.scalar(
        select(OfferingFaculty.id)
        .join(CourseOffering, CourseOffering.id == OfferingFaculty.offering_id)
        .where(
            OfferingFaculty.user_id == current.id,
            CourseOffering.institution_id == institution_id,
            CourseOffering.course_id == course_id,
        )
        .limit(1)
    )
    if teaches is None:
        raise AuthError(NOT_TAUGHT_MSG, 422)
    return course


async def list_outcomes(
    session: AsyncSession, institution_id: int, course_id: int
) -> list[CourseOutcome]:
    res = await session.execute(
        select(CourseOutcome).where(
            CourseOutcome.institution_id == institution_id,
            CourseOutcome.course_id == course_id,
        )
    )
    return sorted(res.scalars().all(), key=lambda o: _code_key(o.code))


async def usage_counts(session: AsyncSession, outcome_ids: list[int]) -> dict[int, int]:
    if not outcome_ids:
        return {}
    res = await session.execute(
        select(QuestionVersion.co_id, func.count(QuestionVersion.id))
        .where(QuestionVersion.co_id.in_(outcome_ids))
        .group_by(QuestionVersion.co_id)
    )
    return {cid: n for cid, n in res.all()}


async def can_manage(
    session: AsyncSession, current: CurrentUser, institution_id: int, course: Course
) -> bool:
    if current.is_super_admin or RoleName.institution_admin.value in current.roles:
        return True
    if course.department_id is not None and course.department_id in current.hod_department_ids:
        dept = await session.get(Department, course.department_id)
        if dept is not None and dept.institution_id == institution_id:
            return True
    teaches = await session.scalar(
        select(OfferingFaculty.id)
        .join(CourseOffering, CourseOffering.id == OfferingFaculty.offering_id)
        .where(
            OfferingFaculty.user_id == current.id,
            CourseOffering.institution_id == institution_id,
            CourseOffering.course_id == course.id,
        )
        .limit(1)
    )
    return teaches is not None


def managed_filter(current: CurrentUser, institution_id: int, institution_column, course_column):
    """``can_manage`` as a WHERE clause on rows that carry a course; keep the two
    the same. Rows without a course are for College Admins only."""
    if current.is_super_admin or RoleName.institution_admin.value in current.roles:
        return institution_column == institution_id
    teaches = select(CourseOffering.course_id).join(
        OfferingFaculty, OfferingFaculty.offering_id == CourseOffering.id
    ).where(OfferingFaculty.user_id == current.id, CourseOffering.institution_id == institution_id)
    heads = select(Course.id).where(
        Course.institution_id == institution_id, Course.department_id.in_(current.hod_department_ids)
    ) if current.hod_department_ids else None
    return (institution_column == institution_id) & or_(
        course_column.in_(teaches), course_column.in_(heads) if heads is not None else false()
    )


async def _managed_course(
    session: AsyncSession, current: CurrentUser, institution_id: int, course_id: int
) -> Course:
    course = await course_of(session, institution_id, course_id)
    if not await can_manage(session, current, institution_id, course):
        raise AuthError(MANAGE_MSG, 403)
    return course


async def _clean(
    session: AsyncSession, course_id: int, code: str, exclude_id: int | None = None
) -> str:
    norm = normalize_code(code)
    if norm is None:
        raise AuthError(CODE_MSG, 422)
    clash = await session.scalar(
        select(CourseOutcome.id).where(
            CourseOutcome.course_id == course_id,
            CourseOutcome.code == norm,
            *( [CourseOutcome.id != exclude_id] if exclude_id else [] ),
        )
    )
    if clash is not None:
        raise AuthError(f"This course already has {norm}", 409)
    return norm


async def create_outcome(
    session: AsyncSession, current: CurrentUser, institution_id: int, course_id: int,
    code: str, description: str,
) -> CourseOutcome:
    await _managed_course(session, current, institution_id, course_id)
    norm = await _clean(session, course_id, code)
    count = await session.scalar(
        select(func.count(CourseOutcome.id)).where(CourseOutcome.course_id == course_id)
    )
    if (count or 0) >= MAX_OUTCOMES:
        raise AuthError(MAX_MSG, 422)
    outcome = CourseOutcome(
        institution_id=institution_id, course_id=course_id, code=norm, description=description
    )
    session.add(outcome)
    await session.flush()
    await record_audit(
        session, "course_outcome.created", actor_user_id=current.id,
        institution_id=institution_id, target=str(outcome.id),
        detail={"course_id": course_id, "code": norm},
    )
    return outcome


async def _load(
    session: AsyncSession, institution_id: int, course_id: int, outcome_id: int
) -> CourseOutcome:
    o = await session.get(CourseOutcome, outcome_id)
    if o is None or o.institution_id != institution_id or o.course_id != course_id:
        raise AuthError(NOT_FOUND_MSG, 404)
    return o


async def update_outcome(
    session: AsyncSession, current: CurrentUser, institution_id: int, course_id: int,
    outcome_id: int, code: str, description: str,
) -> CourseOutcome:
    await _managed_course(session, current, institution_id, course_id)
    o = await _load(session, institution_id, course_id, outcome_id)
    previous = {"code": o.code}
    o.code = await _clean(session, course_id, code, exclude_id=o.id)
    o.description = description
    await record_audit(
        session, "course_outcome.updated", actor_user_id=current.id,
        institution_id=institution_id, target=str(o.id),
        detail={"course_id": course_id, "previous": previous, "code": o.code},
    )
    return o


async def delete_outcome(
    session: AsyncSession, current: CurrentUser, institution_id: int, course_id: int,
    outcome_id: int,
) -> None:
    await _managed_course(session, current, institution_id, course_id)
    o = await _load(session, institution_id, course_id, outcome_id)
    used = (await usage_counts(session, [o.id])).get(o.id, 0)
    if used:
        noun = "question" if used == 1 else "questions"
        raise AuthError(
            f"{o.code} is used by {used} {noun}; tag them with another outcome first", 409
        )
    # Blueprint rules that name the outcome would silently stop matching.
    res = await session.execute(
        select(Exam.distribution).where(
            Exam.institution_id == institution_id, Exam.course_id == course_id
        )
    )
    for (dist,) in res.all():
        if any((r or {}).get("co_id") == o.id for r in dist or []):
            raise AuthError(f"{o.code} is used in an exam blueprint", 409)
    await record_audit(
        session, "course_outcome.deleted", actor_user_id=current.id,
        institution_id=institution_id, target=str(o.id),
        detail={"course_id": course_id, "code": o.code},
    )
    await session.delete(o)


async def check_tags(
    session: AsyncSession, institution_id: int, course_id: int | None, co_id: int | None
) -> None:
    """The course must be this college's; the CO must belong to that course."""
    if course_id is not None:
        await course_of(session, institution_id, course_id)
    if co_id is None:
        return
    if course_id is None:
        raise AuthError(CO_NEEDS_COURSE_MSG, 422)
    o = await session.get(CourseOutcome, co_id)
    if o is None or o.institution_id != institution_id or o.course_id != course_id:
        raise AuthError(CO_COURSE_MSG, 422)


async def codes_for(session: AsyncSession, co_ids) -> dict[int, CourseOutcome]:
    ids = sorted({i for i in co_ids if i})
    if not ids:
        return {}
    res = await session.execute(select(CourseOutcome).where(CourseOutcome.id.in_(ids)))
    return {o.id: o for o in res.scalars().all()}


async def attach_codes(session: AsyncSession, items: list[dict]) -> list[dict]:
    """Add co_code to serialized question versions."""
    found = await codes_for(session, [i.get("co_id") for i in items])
    for i in items:
        o = found.get(i.get("co_id"))
        i["co_code"] = o.code if o else None
    return items


async def exam_coverage(session: AsyncSession, institution_id: int, exam: Exam) -> dict:
    """Marks per CO and per Bloom's level over the exam's pinned questions."""
    res = await session.execute(
        select(QuestionVersion)
        .join(ExamQuestion, ExamQuestion.question_version_id == QuestionVersion.id)
        .where(ExamQuestion.exam_id == exam.id)
    )
    versions = list(res.scalars().all())
    total = sum(v.marks for v in versions)

    course_outcomes = (
        await list_outcomes(session, institution_id, exam.course_id) if exam.course_id else []
    )
    pinned = await codes_for(session, [v.co_id for v in versions])

    def pct(marks: int) -> float:
        return round(marks * 100 / total, 1) if total else 0.0

    by_co: dict[int | None, dict] = {}
    for o in course_outcomes:
        by_co[o.id] = {"co_id": o.id, "code": o.code, "description": o.description,
                       "questions": 0, "marks": 0}
    by_bloom: dict[str | None, dict] = {
        b: {"level": b, "label": BLOOM_LABELS[b], "questions": 0, "marks": 0}
        for b in BLOOM_ORDER
    }
    for v in versions:
        key = v.co_id if v.co_id in by_co or v.co_id in pinned else None
        if key not in by_co:
            o = pinned.get(key) if key is not None else None
            by_co[key] = {
                "co_id": key,
                "code": o.code if o else None,
                "description": o.description if o else "Not tagged with a course outcome",
                "questions": 0, "marks": 0,
            }
        by_co[key]["questions"] += 1
        by_co[key]["marks"] += v.marks
        level = v.bloom_level if v.bloom_level in by_bloom else None
        if level not in by_bloom:
            by_bloom[None] = {"level": None, "label": "Not tagged", "questions": 0, "marks": 0}
        by_bloom[level]["questions"] += 1
        by_bloom[level]["marks"] += v.marks

    co_rows = sorted(
        by_co.values(),
        key=lambda r: (r["co_id"] is None, _code_key(r["code"] or "")),
    )
    bloom_rows = [by_bloom[b] for b in BLOOM_ORDER] + ([by_bloom[None]] if None in by_bloom else [])
    for row in co_rows + bloom_rows:
        row["percent"] = pct(row["marks"])
    return {
        "exam_id": exam.id,
        "total_marks": total,
        "questions": len(versions),
        "by_co": co_rows,
        "by_bloom": bloom_rows,
    }

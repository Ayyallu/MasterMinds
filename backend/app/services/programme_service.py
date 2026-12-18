"""Programmes under departments (US-28, ADR-0001)."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Batch, Course, Department, Programme, ProgrammeCourse, StudentProfile
from app.services import academic_service
from app.services.auth_service import AuthError, record_audit

DUPLICATE_CODE = "A programme with this code already exists"
LEGACY_LOCKED = (
    "The unassigned programme holds migrated data and cannot be changed here. "
    "Move its batches into a real programme instead."
)


async def _department(session: AsyncSession, institution_id: int, dept_id: int) -> Department:
    dept = await session.get(Department, dept_id)
    if dept is None or dept.institution_id != institution_id:
        raise AuthError("Department not in this institution", 404)
    return dept


async def _code_taken(
    session: AsyncSession, institution_id: int, code: str, exclude_id: int | None = None
) -> bool:
    q = select(Programme.id).where(
        Programme.institution_id == institution_id,
        func.upper(Programme.code) == code.upper(),
    )
    if exclude_id is not None:
        q = q.where(Programme.id != exclude_id)
    return (await session.scalar(q.limit(1))) is not None


async def get_owned(session: AsyncSession, institution_id: int, programme_id: int) -> Programme:
    prog = await session.get(Programme, programme_id)
    if prog is None or prog.institution_id != institution_id:
        raise AuthError("Not found", 404)
    return prog


async def _counts(session: AsyncSession, ids: list[int]) -> tuple[dict, dict, dict]:
    if not ids:
        return {}, {}, {}

    async def grouped(col):
        rows = await session.execute(
            select(col, func.count()).where(col.in_(ids)).group_by(col)
        )
        return dict(rows.all())

    return (
        await grouped(Batch.programme_id),
        await grouped(ProgrammeCourse.programme_id),
        await grouped(StudentProfile.programme_id),
    )


def _serialize(prog: Programme, dept_names: dict, batches: dict, courses: dict, students: dict) -> dict:
    return {
        "id": prog.id,
        "department_id": prog.department_id,
        "department_name": dept_names.get(prog.department_id),
        "name": prog.name,
        "code": prog.code,
        "level": prog.level,
        "semesters": prog.semesters,
        "semester_list": list(range(1, prog.semesters + 1)),
        "regulation": prog.regulation,
        "is_legacy": prog.is_legacy,
        "batch_count": batches.get(prog.id, 0),
        "course_count": courses.get(prog.id, 0),
        "student_count": students.get(prog.id, 0),
    }


async def list_programmes(
    session: AsyncSession, institution_id: int, department_id: int | None = None
) -> list[dict]:
    q = select(Programme).where(Programme.institution_id == institution_id)
    if department_id is not None:
        q = q.where(Programme.department_id == department_id)
    progs = list((await session.scalars(q.order_by(Programme.is_legacy, Programme.name, Programme.id))).all())
    dept_ids = {p.department_id for p in progs if p.department_id is not None}
    dept_names = {}
    if dept_ids:
        dept_names = dict(
            (await session.execute(select(Department.id, Department.name).where(Department.id.in_(dept_ids)))).all()
        )
    batches, courses, students = await _counts(session, [p.id for p in progs])
    return [_serialize(p, dept_names, batches, courses, students) for p in progs]


async def serialize_one(session: AsyncSession, prog: Programme) -> dict:
    dept_names = {}
    if prog.department_id is not None:
        dept = await session.get(Department, prog.department_id)
        if dept is not None:
            dept_names[dept.id] = dept.name
    batches, courses, students = await _counts(session, [prog.id])
    return _serialize(prog, dept_names, batches, courses, students)


async def create_programme(session: AsyncSession, institution_id: int, data, actor_id: int) -> Programme:
    await _department(session, institution_id, data.department_id)
    if await _code_taken(session, institution_id, data.code):
        raise AuthError(DUPLICATE_CODE, 409)
    prog = Programme(institution_id=institution_id, is_legacy=False, **data.model_dump())
    session.add(prog)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AuthError(DUPLICATE_CODE, 409)
    await record_audit(
        session,
        "programme.created",
        actor_user_id=actor_id,
        institution_id=institution_id,
        target=f"programme:{prog.id}",
        detail={"code": prog.code, "level": prog.level, "semesters": prog.semesters},
    )
    return prog


async def update_programme(
    session: AsyncSession, institution_id: int, programme_id: int, data, actor_id: int
) -> Programme:
    prog = await get_owned(session, institution_id, programme_id)
    if prog.is_legacy:
        raise AuthError(LEGACY_LOCKED, 409)
    await _department(session, institution_id, data.department_id)
    if await _code_taken(session, institution_id, data.code, exclude_id=prog.id):
        raise AuthError(DUPLICATE_CODE, 409)
    if data.semesters < prog.semesters:
        top_course = await session.scalar(
            select(func.max(ProgrammeCourse.semester)).where(ProgrammeCourse.programme_id == prog.id)
        )
        if top_course and top_course > data.semesters:
            raise AuthError(
                f"Courses are placed in semester {top_course}. Move them before reducing "
                f"the programme to {data.semesters} semesters.",
                409,
            )
        top_batch = await session.scalar(
            select(func.max(Batch.current_semester)).where(Batch.programme_id == prog.id)
        )
        if top_batch and top_batch > data.semesters:
            raise AuthError(
                f"A batch is in semester {top_batch}. The programme cannot have fewer "
                "semesters than that.",
                409,
            )
    before = {"code": prog.code, "semesters": prog.semesters, "level": prog.level}
    for field, value in data.model_dump().items():
        setattr(prog, field, value)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AuthError(DUPLICATE_CODE, 409)
    await record_audit(
        session,
        "programme.updated",
        actor_user_id=actor_id,
        institution_id=institution_id,
        target=f"programme:{prog.id}",
        detail={"previous": before},
    )
    return prog


async def delete_programme(
    session: AsyncSession, institution_id: int, programme_id: int, actor_id: int
) -> None:
    prog = await get_owned(session, institution_id, programme_id)
    if prog.is_legacy:
        raise AuthError(LEGACY_LOCKED, 409)
    batches, courses, students = await _counts(session, [prog.id])
    uses = []
    for n, one, many in (
        (batches.get(prog.id, 0), "batch", "batches"),
        (courses.get(prog.id, 0), "course", "courses"),
        (students.get(prog.id, 0), "student", "students"),
    ):
        if n:
            uses.append(f"{n} {one if n == 1 else many}")
    if uses:
        raise AuthError(
            "Cannot delete this programme: it still has " + ", ".join(uses)
            + ". Remove or move those first.",
            409,
        )
    code = prog.code
    await session.delete(prog)
    await session.flush()
    await record_audit(
        session,
        "programme.deleted",
        actor_user_id=actor_id,
        institution_id=institution_id,
        target=f"programme:{programme_id}",
        detail={"code": code},
    )


# --- Course placements in programme semesters (US-29) ---
def _placement(pc: ProgrammeCourse, course: Course) -> dict:
    return {
        "id": pc.id,
        "programme_id": pc.programme_id,
        "semester": pc.semester,
        "course_id": course.id,
        "code": course.code,
        "name": course.name,
        "credits": course.credits,
        "course_type": course.course_type,
        "regulation": course.regulation,
        "department_id": course.department_id,
    }


async def list_programme_courses(
    session: AsyncSession, institution_id: int, programme_id: int, semester: int | None = None
) -> list[dict]:
    await get_owned(session, institution_id, programme_id)
    q = (
        select(ProgrammeCourse, Course)
        .join(Course, Course.id == ProgrammeCourse.course_id)
        .where(ProgrammeCourse.programme_id == programme_id)
    )
    if semester is not None:
        q = q.where(ProgrammeCourse.semester == semester)
    rows = (await session.execute(q.order_by(ProgrammeCourse.semester, Course.code))).all()
    return [_placement(pc, c) for pc, c in rows]


def _check_semester(prog: Programme, semester: int) -> None:
    if semester > prog.semesters:
        raise AuthError(
            f"This programme has {prog.semesters} semesters; choose a semester from 1 to {prog.semesters}.",
            422,
        )


async def add_programme_course(
    session: AsyncSession, institution_id: int, programme_id: int, data, actor_id: int
) -> dict:
    prog = await get_owned(session, institution_id, programme_id)
    if prog.is_legacy:
        raise AuthError(LEGACY_LOCKED, 409)
    _check_semester(prog, data.semester)
    if data.course_id is not None:
        course = await session.get(Course, data.course_id)
        if course is None or course.institution_id != institution_id:
            raise AuthError("Course not in this institution", 404)
        existing = await session.scalar(
            select(ProgrammeCourse).where(
                ProgrammeCourse.programme_id == prog.id, ProgrammeCourse.course_id == course.id
            )
        )
        if existing is not None:
            raise AuthError(
                f"{course.code} is already in this programme (semester {existing.semester})", 409
            )
    else:
        course = await academic_service.create_course(session, institution_id, data.new_course)
    pc = ProgrammeCourse(programme_id=prog.id, course_id=course.id, semester=data.semester)
    session.add(pc)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AuthError("This course is already in this programme", 409)
    await record_audit(
        session,
        "programme.course_added",
        actor_user_id=actor_id,
        institution_id=institution_id,
        target=f"programme:{prog.id}",
        detail={"course_id": course.id, "semester": data.semester, "new_course": data.course_id is None},
    )
    return _placement(pc, course)


async def _owned_placement(
    session: AsyncSession, institution_id: int, programme_id: int, placement_id: int
) -> tuple[Programme, ProgrammeCourse]:
    prog = await get_owned(session, institution_id, programme_id)
    pc = await session.get(ProgrammeCourse, placement_id)
    if pc is None or pc.programme_id != prog.id:
        raise AuthError("Not found", 404)
    if prog.is_legacy:
        raise AuthError(LEGACY_LOCKED, 409)
    return prog, pc


async def move_programme_course(
    session: AsyncSession, institution_id: int, programme_id: int, placement_id: int, data, actor_id: int
) -> dict:
    prog, pc = await _owned_placement(session, institution_id, programme_id, placement_id)
    _check_semester(prog, data.semester)
    previous = pc.semester
    pc.semester = data.semester
    await session.flush()
    await record_audit(
        session,
        "programme.course_moved",
        actor_user_id=actor_id,
        institution_id=institution_id,
        target=f"programme:{prog.id}",
        detail={"course_id": pc.course_id, "semester": data.semester, "previous": previous},
    )
    course = await session.get(Course, pc.course_id)
    return _placement(pc, course)


async def remove_programme_course(
    session: AsyncSession, institution_id: int, programme_id: int, placement_id: int, actor_id: int
) -> None:
    """Unlink only; the course record stays (it may be shared or used by exams)."""
    prog, pc = await _owned_placement(session, institution_id, programme_id, placement_id)
    detail = {"course_id": pc.course_id, "semester": pc.semester}
    await session.delete(pc)
    await session.flush()
    await record_audit(
        session,
        "programme.course_removed",
        actor_user_id=actor_id,
        institution_id=institution_id,
        target=f"programme:{prog.id}",
        detail=detail,
    )

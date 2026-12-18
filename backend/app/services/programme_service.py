"""Programmes under departments (US-28, ADR-0001)."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Batch, Department, Programme, ProgrammeCourse, StudentProfile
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

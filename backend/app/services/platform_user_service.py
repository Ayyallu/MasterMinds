"""US-44: the Super Admin creates a staff member or student in any college.

The account gets an unusable random password and a one-time, 7-day
set-password token (same mechanism as People access links). The router either
emails the link or hands it back once. Audit detail never holds names or emails.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Batch,
    Department,
    Institution,
    InstitutionMembership,
    PasswordResetToken,
    Programme,
    RoleName,
    Section,
    StudentProfile,
    User,
    UserStatus,
)
from app.security import generate_opaque_token, hash_token
from app.services import provisioning
from app.services.auth_service import AuthError, record_audit

SET_PASSWORD_TTL = timedelta(days=7)
DUPLICATE_ROLL = "This roll number is already used in this college"
DUPLICATE_EMAIL = "An account with this email already exists"
STAFF_ROLES = {RoleName.institution_admin.value, RoleName.teacher.value}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


async def _institution(session: AsyncSession, institution_id: int) -> Institution:
    inst = await session.get(Institution, institution_id)
    if inst is None:
        raise AuthError("College not found", 404)
    return inst


async def user_options(session: AsyncSession, institution_id: int) -> dict:
    """Departments and programme -> batch -> section choices for the form."""
    await _institution(session, institution_id)
    departments = (await session.scalars(
        select(Department).where(Department.institution_id == institution_id).order_by(Department.name)
    )).all()
    programmes = (await session.scalars(
        select(Programme).where(Programme.institution_id == institution_id,
                                Programme.is_legacy.is_(False)).order_by(Programme.code)
    )).all()
    batches = (await session.scalars(
        select(Batch).where(Batch.institution_id == institution_id).order_by(Batch.name)
    )).all()
    sections = (await session.scalars(
        select(Section).where(Section.institution_id == institution_id).order_by(Section.name)
    )).all()
    by_batch: dict[int, list[dict]] = {}
    for s in sections:
        by_batch.setdefault(s.batch_id, []).append({"id": s.id, "name": s.name})
    by_prog: dict[int, list[dict]] = {}
    for b in batches:
        by_prog.setdefault(b.programme_id, []).append({
            "id": b.id, "name": b.name, "current_semester": b.current_semester,
            "sections": by_batch.get(b.id, []),
        })
    return {
        "departments": [{"id": d.id, "name": d.name, "code": d.code} for d in departments],
        "programmes": [
            {"id": p.id, "code": p.code, "name": p.name, "semesters": p.semesters,
             "batches": by_prog.get(p.id, [])}
            for p in programmes
        ],
    }


async def _student_placement(session: AsyncSession, institution_id: int, data) -> tuple:
    missing = [label for label, v in (("roll number", data.roll_number), ("programme", data.programme_id),
                                      ("batch", data.batch_id), ("section", data.section_id)) if not v]
    if missing:
        raise AuthError("A student needs a " + ", ".join(missing), 422)
    prog = await session.get(Programme, data.programme_id)
    if prog is None or prog.institution_id != institution_id or prog.is_legacy:
        raise AuthError("Choose a programme of this college", 422)
    batch = await session.get(Batch, data.batch_id)
    if batch is None or batch.programme_id != prog.id:
        raise AuthError("Choose a batch of that programme", 422)
    sec = await session.get(Section, data.section_id)
    if sec is None or sec.batch_id != batch.id:
        raise AuthError("Choose a section of that batch", 422)
    semester = data.current_semester or batch.current_semester or 1
    if not 1 <= semester <= prog.semesters:
        raise AuthError(f"Semester must be a number from 1 to {prog.semesters}", 422)
    return prog, batch, sec, semester


async def create_college_user(
    session: AsyncSession, *, institution_id: int, actor_id: int, data
) -> tuple[User, Institution, str, datetime]:
    inst = await _institution(session, institution_id)
    roles = set(data.roles)
    is_student = RoleName.student.value in roles
    if not roles and not data.central_reviewer:
        raise AuthError("Choose at least one role", 422)
    if is_student and (roles & STAFF_ROLES or data.central_reviewer):
        raise AuthError("A student cannot also have a staff or reviewer role", 422)
    if not is_student and data.email is None:
        raise AuthError("Staff accounts need an email address", 422)
    if not is_student and data.roll_number:
        raise AuthError("Only students have a roll number", 422)
    if is_student and data.department_id:
        raise AuthError("Students are placed by programme, batch and section, not department", 422)

    placement = None
    if is_student:
        placement = await _student_placement(session, institution_id, data)
        taken = await session.scalar(
            select(InstitutionMembership.id).where(
                InstitutionMembership.institution_id == institution_id,
                func.upper(InstitutionMembership.register_number) == data.roll_number.upper(),
            ).limit(1)
        )
        if taken is not None:
            raise AuthError(DUPLICATE_ROLL, 409)

    if data.department_id is not None:
        dept = await session.get(Department, data.department_id)
        if dept is None or dept.institution_id != institution_id:
            raise AuthError("Choose a department of this college", 422)
        if not roles & STAFF_ROLES:
            raise AuthError("A department applies to faculty or College Admins", 422)

    if data.email and await provisioning.get_user_by_email(session, data.email) is not None:
        raise AuthError(DUPLICATE_EMAIL, 409)

    user = await provisioning.create_user(
        session, email=data.email, full_name=data.full_name,
        password=generate_opaque_token(), status=UserStatus.active.value,
    )
    for role in sorted(roles):
        await provisioning.grant_role(session, user.id, RoleName(role), institution_id)
    if data.central_reviewer:
        await provisioning.grant_role(session, user.id, RoleName.central_academic_reviewer, None)
    if roles:
        membership = await provisioning.ensure_membership(
            session, user.id, institution_id,
            register_number=data.roll_number if is_student else None,
            status=UserStatus.active.value,
        )
        membership.department_id = data.department_id
    if placement is not None:
        prog, batch, sec, semester = placement
        session.add(StudentProfile(
            institution_id=institution_id, user_id=user.id, programme_id=prog.id,
            batch_id=batch.id, section_id=sec.id, current_semester=semester, legacy_derived=False,
        ))

    raw = generate_opaque_token()
    expires_at = _utcnow() + SET_PASSWORD_TTL
    session.add(PasswordResetToken(user_id=user.id, token_hash=hash_token(raw), expires_at=expires_at))
    await record_audit(
        session,
        "user.created_by_platform",
        actor_user_id=actor_id,
        institution_id=institution_id,
        target=str(user.id),
        detail={
            "roles": sorted(roles),
            "central_reviewer": data.central_reviewer,
            "department_id": data.department_id,
            "programme_id": data.programme_id if is_student else None,
            "batch_id": data.batch_id if is_student else None,
            "section_id": data.section_id if is_student else None,
            "has_email": data.email is not None,
        },
    )
    await session.flush()
    return user, inst, raw, expires_at

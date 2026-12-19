"""Course offerings, faculty and student registrations (US-31, ADR-0001)."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AcademicYear,
    Batch,
    Course,
    CourseOffering,
    CourseRegistration,
    EnrollmentStatus,
    Exam,
    InstitutionMembership,
    OfferingFaculty,
    OfferingSection,
    Programme,
    Role,
    RoleName,
    Section,
    StudentProfile,
    Term,
    User,
    UserRole,
    UserStatus,
)
from app.services.auth_service import AuthError, record_audit

ACTIVE = EnrollmentStatus.active.value
DROPPED = EnrollmentStatus.inactive.value
LEGACY_OFFERING = (
    "This offering was created from an old section by the data migration and cannot be changed yet."
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


# --- lookups ----------------------------------------------------------------
async def _owned(session: AsyncSession, model, institution_id: int, obj_id: int, label: str):
    obj = await session.get(model, obj_id)
    if obj is None or obj.institution_id != institution_id:
        raise AuthError(f"{label} not in this institution", 404)
    return obj


async def _sections(session: AsyncSession, institution_id: int, ids: list[int]) -> list[Section]:
    ids = list(dict.fromkeys(ids))
    rows = list((await session.scalars(select(Section).where(Section.id.in_(ids)))).all())
    if len(rows) != len(ids) or any(s.institution_id != institution_id for s in rows):
        raise AuthError("Section not in this institution", 404)
    return rows


async def _users_with_role(session, institution_id: int, ids: list[int], roles: set[str]) -> set[int]:
    if not ids:
        return set()
    q = (
        select(UserRole.user_id)
        .join(Role, Role.id == UserRole.role_id)
        .join(InstitutionMembership, and_(
            InstitutionMembership.user_id == UserRole.user_id,
            InstitutionMembership.institution_id == institution_id,
            InstitutionMembership.status == UserStatus.active.value,
        ))
        .where(UserRole.user_id.in_(ids), UserRole.institution_id == institution_id, Role.name.in_(roles))
    )
    return set((await session.scalars(q)).all())


async def _check_faculty(session, institution_id: int, ids: list[int]) -> list[int]:
    ids = list(dict.fromkeys(ids))
    ok = await _users_with_role(
        session, institution_id, ids, {RoleName.teacher.value, RoleName.institution_admin.value}
    )
    if set(ids) - ok:
        raise AuthError("Faculty must be active staff of this college", 422)
    return ids


async def _section_students(session, institution_id: int, section_ids: list[int]) -> dict[int, int]:
    """Active students whose profile places them in one of the sections -> section id."""
    if not section_ids:
        return {}
    student_role = select(Role.id).where(Role.name == RoleName.student.value).scalar_subquery()
    q = (
        select(StudentProfile.user_id, StudentProfile.section_id)
        .join(InstitutionMembership, and_(
            InstitutionMembership.user_id == StudentProfile.user_id,
            InstitutionMembership.institution_id == institution_id,
            InstitutionMembership.status == UserStatus.active.value,
        ))
        .join(UserRole, and_(
            UserRole.user_id == StudentProfile.user_id,
            UserRole.institution_id == institution_id,
            UserRole.role_id == student_role,
        ))
        .where(StudentProfile.institution_id == institution_id, StudentProfile.section_id.in_(section_ids))
    )
    return dict((await session.execute(q)).all())


async def _active_regs(session, offering_id: int) -> dict[int, CourseRegistration]:
    rows = (await session.scalars(
        select(CourseRegistration).where(
            CourseRegistration.offering_id == offering_id, CourseRegistration.status == ACTIVE
        )
    )).all()
    return {r.student_user_id: r for r in rows}


async def _register(session, offering: CourseOffering, user_ids, existing: dict[int, CourseRegistration]) -> int:
    added = 0
    for uid in user_ids:
        if uid in existing:
            continue
        reg = CourseRegistration(
            institution_id=offering.institution_id, offering_id=offering.id,
            student_user_id=uid, status=ACTIVE,
        )
        session.add(reg)
        existing[uid] = reg
        added += 1
    return added


def _drop(regs) -> int:
    n = 0
    for reg in regs:
        reg.status = DROPPED
        reg.ended_at = _now()
        n += 1
    return n


async def _locked_offering(session, institution_id: int, offering_id: int) -> CourseOffering:
    off = (await session.execute(
        select(CourseOffering).where(CourseOffering.id == offering_id).with_for_update()
    )).scalar_one_or_none()
    if off is None or off.institution_id != institution_id:
        raise AuthError("Not found", 404)
    return off


async def _writable(session, institution_id: int, offering_id: int) -> CourseOffering:
    off = await _locked_offering(session, institution_id, offering_id)
    if off.legacy_class_group_id is not None:
        raise AuthError(LEGACY_OFFERING, 409)
    return off


async def _section_clash(session, off_course_id, term_id, section_ids, exclude_id=None) -> str | None:
    q = (
        select(Section.name)
        .join(OfferingSection, OfferingSection.section_id == Section.id)
        .join(CourseOffering, CourseOffering.id == OfferingSection.offering_id)
        .where(
            CourseOffering.course_id == off_course_id,
            CourseOffering.term_id == term_id,
            OfferingSection.section_id.in_(section_ids),
        )
    )
    if exclude_id is not None:
        q = q.where(CourseOffering.id != exclude_id)
    return await session.scalar(q.limit(1))


# --- reads ------------------------------------------------------------------
async def can_view(session, institution_id: int, offering_id: int, user_id: int, is_admin: bool) -> CourseOffering:
    off = await session.get(CourseOffering, offering_id)
    if off is None or off.institution_id != institution_id:
        raise AuthError("Not found", 404)
    if not is_admin:
        mine = await session.scalar(
            select(OfferingFaculty.id).where(
                OfferingFaculty.offering_id == off.id, OfferingFaculty.user_id == user_id
            ).limit(1)
        )
        if mine is None:
            raise AuthError("Not found", 404)
    return off


async def list_offerings(
    session: AsyncSession,
    institution_id: int,
    *,
    faculty_user_id: int | None = None,
    term_id: int | None = None,
    course_id: int | None = None,
    offering_ids: list[int] | None = None,
) -> list[dict]:
    q = select(CourseOffering).where(CourseOffering.institution_id == institution_id)
    if faculty_user_id is not None:
        q = q.where(CourseOffering.id.in_(
            select(OfferingFaculty.offering_id).where(OfferingFaculty.user_id == faculty_user_id)
        ))
    if term_id is not None:
        q = q.where(CourseOffering.term_id == term_id)
    if course_id is not None:
        q = q.where(CourseOffering.course_id == course_id)
    if offering_ids is not None:
        q = q.where(CourseOffering.id.in_(offering_ids))
    offs = list((await session.scalars(q.order_by(CourseOffering.name, CourseOffering.id))).all())
    if not offs:
        return []
    ids = [o.id for o in offs]
    courses = {c.id: c for c in (await session.scalars(
        select(Course).where(Course.id.in_({o.course_id for o in offs if o.course_id}))
    )).all()}
    terms = dict((await session.execute(
        select(Term.id, Term.name + " " + AcademicYear.name)
        .join(AcademicYear, AcademicYear.id == Term.academic_year_id)
        .where(Term.id.in_({o.term_id for o in offs if o.term_id}))
    )).all())
    sec_rows = (await session.execute(
        select(OfferingSection.offering_id, Section.id, Section.name, Batch.name, Programme.code, Programme.is_legacy)
        .join(Section, Section.id == OfferingSection.section_id)
        .join(Batch, Batch.id == Section.batch_id)
        .join(Programme, Programme.id == Batch.programme_id)
        .where(OfferingSection.offering_id.in_(ids))
        .order_by(Batch.name, Section.name)
    )).all()
    fac_rows = (await session.execute(
        select(OfferingFaculty.offering_id, User.id, User.full_name)
        .join(User, User.id == OfferingFaculty.user_id)
        .where(OfferingFaculty.offering_id.in_(ids))
        .order_by(User.full_name)
    )).all()
    counts = dict((await session.execute(
        select(CourseRegistration.offering_id, func.count())
        .where(CourseRegistration.offering_id.in_(ids), CourseRegistration.status == ACTIVE)
        .group_by(CourseRegistration.offering_id)
    )).all())
    exams = dict((await session.execute(
        select(Exam.course_offering_id, func.count())
        .where(Exam.course_offering_id.in_(ids))
        .group_by(Exam.course_offering_id)
    )).all())
    sections: dict[int, list] = {}
    for oid, sid, sname, bname, pcode, plegacy in sec_rows:
        label = sname if plegacy else f"{pcode} {bname} {sname}"
        sections.setdefault(oid, []).append({"id": sid, "name": sname, "batch": bname, "label": label})
    faculty: dict[int, list] = {}
    for oid, uid, uname in fac_rows:
        faculty.setdefault(oid, []).append({"id": uid, "full_name": uname})
    out = []
    for o in offs:
        c = courses.get(o.course_id)
        out.append({
            "id": o.id,
            "name": o.name,
            "course_id": o.course_id,
            "course_code": c.code if c else None,
            "course_name": c.name if c else None,
            "course_type": c.course_type if c else None,
            "term_id": o.term_id,
            "term_name": terms.get(o.term_id),
            "registration_mode": o.registration_mode,
            "is_legacy": o.legacy_class_group_id is not None,
            "sections": sections.get(o.id, []),
            "faculty": faculty.get(o.id, []),
            "registered_count": counts.get(o.id, 0),
            "exam_count": exams.get(o.id, 0),
        })
    return out


async def offering_dict(session, institution_id: int, offering_id: int) -> dict:
    return (await list_offerings(session, institution_id, offering_ids=[offering_id]))[0]


async def list_registrations(session, institution_id: int, offering_id: int) -> list[dict]:
    rows = (await session.execute(
        select(CourseRegistration, User, InstitutionMembership.register_number, Section.name)
        .join(User, User.id == CourseRegistration.student_user_id)
        .outerjoin(InstitutionMembership, and_(
            InstitutionMembership.user_id == User.id, InstitutionMembership.institution_id == institution_id,
        ))
        .outerjoin(StudentProfile, and_(
            StudentProfile.user_id == User.id, StudentProfile.institution_id == institution_id,
        ))
        .outerjoin(Section, Section.id == StudentProfile.section_id)
        .where(CourseRegistration.offering_id == offering_id, CourseRegistration.status == ACTIVE)
        .order_by(InstitutionMembership.register_number, User.full_name)
    )).all()
    return [
        {"student_user_id": u.id, "roll_number": roll, "full_name": u.full_name, "section": sec,
         "registered_at": reg.created_at.isoformat()}
        for reg, u, roll, sec in rows
    ]


async def eligible_students(session, institution_id: int, offering_id: int) -> list[dict]:
    """Students of the offering's sections who are not registered yet (for electives)."""
    section_ids = list((await session.scalars(
        select(OfferingSection.section_id).where(OfferingSection.offering_id == offering_id)
    )).all())
    pool = await _section_students(session, institution_id, section_ids)
    registered = set(await _active_regs(session, offering_id))
    ids = [u for u in pool if u not in registered]
    if not ids:
        return []
    rows = (await session.execute(
        select(User.id, User.full_name, InstitutionMembership.register_number)
        .join(InstitutionMembership, and_(
            InstitutionMembership.user_id == User.id, InstitutionMembership.institution_id == institution_id,
        ))
        .where(User.id.in_(ids))
        .order_by(InstitutionMembership.register_number)
    )).all()
    names = dict((await session.execute(select(Section.id, Section.name).where(Section.id.in_(section_ids)))).all())
    return [{"student_user_id": uid, "full_name": name, "roll_number": roll, "section": names.get(pool[uid])}
            for uid, name, roll in rows]


# --- writes -----------------------------------------------------------------
async def create_offering(session: AsyncSession, institution_id: int, data, actor_id: int) -> CourseOffering:
    course = await _owned(session, Course, institution_id, data.course_id, "Course")
    term = await _owned(session, Term, institution_id, data.term_id, "Term")
    sections = await _sections(session, institution_id, data.section_ids)
    faculty = await _check_faculty(session, institution_id, data.faculty_user_ids)
    clash = await _section_clash(session, course.id, term.id, [s.id for s in sections])
    if clash:
        raise AuthError(f"Section {clash} already has an offering of {course.code} for {term.name}", 409)
    off = CourseOffering(
        institution_id=institution_id, course_id=course.id, term_id=term.id,
        name=data.name or f"{course.code} {course.name} ({term.name})",
        registration_mode=data.registration_mode,
    )
    session.add(off)
    await session.flush()
    for s in sections:
        session.add(OfferingSection(offering_id=off.id, section_id=s.id))
    for uid in faculty:
        session.add(OfferingFaculty(institution_id=institution_id, offering_id=off.id, user_id=uid))
    registered = 0
    if off.registration_mode == "section":
        students = await _section_students(session, institution_id, [s.id for s in sections])
        registered = await _register(session, off, students, {})
    await session.flush()
    await record_audit(
        session, "offering.created", actor_user_id=actor_id, institution_id=institution_id,
        target=f"offering:{off.id}",
        detail={"course_id": course.id, "term_id": term.id, "mode": off.registration_mode,
                "sections": [s.id for s in sections], "faculty": faculty, "registered": registered},
    )
    return off


async def update_offering(session, institution_id: int, offering_id: int, data, actor_id: int) -> dict:
    off = await _writable(session, institution_id, offering_id)
    sections = await _sections(session, institution_id, data.section_ids)
    faculty = await _check_faculty(session, institution_id, data.faculty_user_ids)
    new_ids = {s.id for s in sections}
    clash = await _section_clash(session, off.course_id, off.term_id, list(new_ids), exclude_id=off.id)
    if clash:
        raise AuthError(f"Section {clash} already has another offering of this course for this term", 409)
    links = {l.section_id: l for l in (await session.scalars(
        select(OfferingSection).where(OfferingSection.offering_id == off.id)
    )).all()}
    removed_sections = set(links) - new_ids
    for sid in removed_sections:
        await session.delete(links[sid])
    for sid in new_ids - set(links):
        session.add(OfferingSection(offering_id=off.id, section_id=sid))
    fac = {f.user_id: f for f in (await session.scalars(
        select(OfferingFaculty).where(OfferingFaculty.offering_id == off.id)
    )).all()}
    for uid in set(fac) - set(faculty):
        await session.delete(fac[uid])
    for uid in set(faculty) - set(fac):
        session.add(OfferingFaculty(institution_id=institution_id, offering_id=off.id, user_id=uid))
    off.name = data.name

    # Students of removed sections leave the offering unless they are still in a kept one.
    regs = await _active_regs(session, off.id)
    dropped = added = 0
    if removed_sections:
        left = await _section_students(session, institution_id, list(removed_sections))
        dropped = _drop(regs.pop(uid) for uid in list(left) if uid in regs)
    if off.registration_mode == "section":
        current = await _section_students(session, institution_id, list(new_ids))
        added = await _register(session, off, current, regs)
    await session.flush()
    await record_audit(
        session, "offering.updated", actor_user_id=actor_id, institution_id=institution_id,
        target=f"offering:{off.id}",
        detail={"sections": sorted(new_ids), "faculty": faculty, "registered": added, "dropped": dropped},
    )
    return {"registered": added, "dropped": dropped}


async def sync_section_registrations(session, institution_id: int, offering_id: int, actor_id: int) -> dict:
    """Register students who joined the offering's sections since it was created."""
    off = await _writable(session, institution_id, offering_id)
    if off.registration_mode != "section":
        raise AuthError("Electives register chosen students; add them from the eligible list.", 409)
    section_ids = list((await session.scalars(
        select(OfferingSection.section_id).where(OfferingSection.offering_id == off.id)
    )).all())
    students = await _section_students(session, institution_id, section_ids)
    added = await _register(session, off, students, await _active_regs(session, off.id))
    await session.flush()
    if added:
        await record_audit(
            session, "offering.registered", actor_user_id=actor_id, institution_id=institution_id,
            target=f"offering:{off.id}", detail={"added": added, "source": "sections"},
        )
    return {"registered": added}


async def add_registrations(session, institution_id: int, offering_id: int, data, actor_id: int) -> dict:
    off = await _writable(session, institution_id, offering_id)
    ids = list(dict.fromkeys(data.student_user_ids))
    section_ids = list((await session.scalars(
        select(OfferingSection.section_id).where(OfferingSection.offering_id == off.id)
    )).all())
    pool = await _section_students(session, institution_id, section_ids)
    outside = [u for u in ids if u not in pool]
    if outside:
        raise AuthError(
            f"{len(outside)} of the chosen students are not in this offering's sections", 422
        )
    added = await _register(session, off, ids, await _active_regs(session, off.id))
    await session.flush()
    await record_audit(
        session, "offering.registered", actor_user_id=actor_id, institution_id=institution_id,
        target=f"offering:{off.id}", detail={"added": added, "source": "selected"},
    )
    return {"registered": added, "already_registered": len(ids) - added}


async def drop_registration(session, institution_id: int, offering_id: int, student_user_id: int, actor_id: int) -> None:
    """End a registration; the row stays as history and earlier attempts keep their results."""
    off = await _writable(session, institution_id, offering_id)
    regs = await _active_regs(session, off.id)
    reg = regs.get(student_user_id)
    if reg is None:
        raise AuthError("This student is not registered for the offering", 404)
    _drop([reg])
    await session.flush()
    await record_audit(
        session, "offering.unregistered", actor_user_id=actor_id, institution_id=institution_id,
        target=f"offering:{off.id}", detail={"student_user_id": student_user_id},
    )


async def delete_offering(session, institution_id: int, offering_id: int, actor_id: int) -> None:
    off = await _writable(session, institution_id, offering_id)
    exams = await session.scalar(
        select(func.count()).select_from(Exam).where(Exam.course_offering_id == off.id)
    )
    if exams:
        raise AuthError(
            f"Cannot delete this offering: {exams} exam{'s' if exams != 1 else ''} use it.", 409
        )
    name = off.name
    for model in (CourseRegistration, OfferingFaculty, OfferingSection):
        for row in (await session.scalars(select(model).where(model.offering_id == off.id))).all():
            await session.delete(row)
    await session.delete(off)
    await session.flush()
    await record_audit(
        session, "offering.deleted", actor_user_id=actor_id, institution_id=institution_id,
        target=f"offering:{offering_id}", detail={"name": name},
    )

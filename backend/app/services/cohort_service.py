"""Batches, sections, student academic details and semester promotion (US-30)."""
from __future__ import annotations

import csv
import io
from datetime import datetime, timezone

from pydantic import BaseModel, EmailStr, ValidationError
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Batch,
    ImportStatus,
    InstitutionMembership,
    OfferingSection,
    Programme,
    Role,
    RoleName,
    RosterImport,
    Section,
    StudentProfile,
    User,
    UserRole,
    UserStatus,
)
from app.security import generate_opaque_token, hash_password
from app.services import provisioning
from app.services.auth_service import AuthError, record_audit
from app.services.programme_service import get_owned as get_programme

LEGACY_BATCH = (
    "Migrated batches are managed by the data migration and cannot be changed yet."
)
MAX_IMPORT_ROWS = 5000
PAGE_SIZE = 50


# --- Batches and sections ---
async def _batch(session: AsyncSession, institution_id: int, batch_id: int) -> tuple[Batch, Programme]:
    batch = await session.get(Batch, batch_id)
    if batch is None or batch.institution_id != institution_id:
        raise AuthError("Not found", 404)
    prog = await session.get(Programme, batch.programme_id)
    return batch, prog


async def _writable_batch(session, institution_id, batch_id) -> tuple[Batch, Programme]:
    batch, prog = await _batch(session, institution_id, batch_id)
    if prog.is_legacy:
        raise AuthError(LEGACY_BATCH, 409)
    return batch, prog


async def _batch_name_taken(session, programme_id: int, name: str, exclude_id: int | None = None) -> bool:
    q = select(Batch.id).where(Batch.programme_id == programme_id, func.upper(Batch.name) == name.upper())
    if exclude_id is not None:
        q = q.where(Batch.id != exclude_id)
    return (await session.scalar(q.limit(1))) is not None


async def _section_name_taken(session, batch_id: int, name: str, exclude_id: int | None = None) -> bool:
    q = select(Section.id).where(Section.batch_id == batch_id, func.upper(Section.name) == name.upper())
    if exclude_id is not None:
        q = q.where(Section.id != exclude_id)
    return (await session.scalar(q.limit(1))) is not None


async def list_batches(
    session: AsyncSession, institution_id: int, programme_id: int | None = None
) -> list[dict]:
    q = (
        select(Batch, Programme)
        .join(Programme, Programme.id == Batch.programme_id)
        .where(Batch.institution_id == institution_id)
    )
    if programme_id is not None:
        q = q.where(Batch.programme_id == programme_id)
    rows = (await session.execute(q.order_by(Programme.is_legacy, Programme.name, Batch.name))).all()
    batch_ids = [b.id for b, _ in rows]
    sections: dict[int, list[Section]] = {}
    section_counts: dict[int, int] = {}
    batch_counts: dict[int, int] = {}
    if batch_ids:
        for s in (await session.scalars(
            select(Section).where(Section.batch_id.in_(batch_ids)).order_by(Section.name)
        )).all():
            sections.setdefault(s.batch_id, []).append(s)
        section_counts = dict((await session.execute(
            select(StudentProfile.section_id, func.count())
            .where(StudentProfile.batch_id.in_(batch_ids), StudentProfile.section_id.is_not(None))
            .group_by(StudentProfile.section_id)
        )).all())
        batch_counts = dict((await session.execute(
            select(StudentProfile.batch_id, func.count())
            .where(StudentProfile.batch_id.in_(batch_ids))
            .group_by(StudentProfile.batch_id)
        )).all())
    return [
        {
            "id": b.id,
            "programme_id": p.id,
            "programme_name": p.name,
            "programme_code": None if p.is_legacy else p.code,
            "programme_semesters": p.semesters,
            "is_legacy": p.is_legacy,
            "name": b.name,
            "start_year": b.start_year,
            "end_year": b.end_year,
            "current_semester": b.current_semester,
            "student_count": batch_counts.get(b.id, 0),
            "sections": [
                {"id": s.id, "name": s.name, "student_count": section_counts.get(s.id, 0)}
                for s in sections.get(b.id, [])
            ],
        }
        for b, p in rows
    ]


async def batch_dict(session: AsyncSession, institution_id: int, batch_id: int) -> dict:
    return next(b for b in await list_batches(session, institution_id) if b["id"] == batch_id)


async def create_batch(session: AsyncSession, institution_id: int, data, actor_id: int) -> Batch:
    prog = await get_programme(session, institution_id, data.programme_id)
    if prog.is_legacy:
        raise AuthError(LEGACY_BATCH, 409)
    if data.current_semester > prog.semesters:
        raise AuthError(f"{prog.name} has {prog.semesters} semesters; choose 1 to {prog.semesters}.", 422)
    if await _batch_name_taken(session, prog.id, data.name):
        raise AuthError("A batch with this name already exists in this programme", 409)
    batch = Batch(
        institution_id=institution_id,
        programme_id=prog.id,
        name=data.name,
        start_year=data.start_year,
        end_year=data.end_year,
        current_semester=data.current_semester,
    )
    session.add(batch)
    await session.flush()
    for name in data.sections:
        session.add(Section(institution_id=institution_id, batch_id=batch.id, name=name))
    await session.flush()
    await record_audit(
        session, "batch.created", actor_user_id=actor_id, institution_id=institution_id,
        target=f"batch:{batch.id}",
        detail={"programme_id": prog.id, "name": batch.name, "sections": data.sections},
    )
    return batch


async def update_batch(session: AsyncSession, institution_id: int, batch_id: int, data, actor_id: int) -> Batch:
    batch, prog = await _writable_batch(session, institution_id, batch_id)
    if await _batch_name_taken(session, prog.id, data.name, exclude_id=batch.id):
        raise AuthError("A batch with this name already exists in this programme", 409)
    previous = {"name": batch.name, "start_year": batch.start_year, "end_year": batch.end_year}
    batch.name, batch.start_year, batch.end_year = data.name, data.start_year, data.end_year
    await session.flush()
    await record_audit(
        session, "batch.updated", actor_user_id=actor_id, institution_id=institution_id,
        target=f"batch:{batch.id}", detail={"previous": previous},
    )
    return batch


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


async def _section_usage(session, section_ids: list[int]) -> list[str]:
    if not section_ids:
        return []
    students = await session.scalar(
        select(func.count()).select_from(StudentProfile).where(StudentProfile.section_id.in_(section_ids))
    )
    offerings = await session.scalar(
        select(func.count()).select_from(OfferingSection).where(OfferingSection.section_id.in_(section_ids))
    )
    uses = []
    if students:
        uses.append(_plural(students, "student", "students"))
    if offerings:
        uses.append(_plural(offerings, "course offering", "course offerings"))
    return uses


async def delete_batch(session: AsyncSession, institution_id: int, batch_id: int, actor_id: int) -> None:
    batch, _ = await _writable_batch(session, institution_id, batch_id)
    section_ids = list((await session.scalars(select(Section.id).where(Section.batch_id == batch.id))).all())
    uses = await _section_usage(session, section_ids)
    students = await session.scalar(
        select(func.count()).select_from(StudentProfile).where(StudentProfile.batch_id == batch.id)
    )
    if students and not any("student" in u for u in uses):
        uses.insert(0, _plural(students, "student", "students"))
    if uses:
        raise AuthError(
            "Cannot delete this batch: it still has " + ", ".join(uses) + ". Move or remove those first.", 409
        )
    name = batch.name
    for s in (await session.scalars(select(Section).where(Section.batch_id == batch.id))).all():
        await session.delete(s)
    await session.delete(batch)
    await session.flush()
    await record_audit(
        session, "batch.deleted", actor_user_id=actor_id, institution_id=institution_id,
        target=f"batch:{batch_id}", detail={"name": name},
    )


async def add_section(session: AsyncSession, institution_id: int, batch_id: int, data, actor_id: int) -> Section:
    batch, _ = await _writable_batch(session, institution_id, batch_id)
    if await _section_name_taken(session, batch.id, data.name):
        raise AuthError(f"Section {data.name} already exists in this batch", 409)
    sec = Section(institution_id=institution_id, batch_id=batch.id, name=data.name)
    session.add(sec)
    await session.flush()
    await record_audit(
        session, "section.created", actor_user_id=actor_id, institution_id=institution_id,
        target=f"section:{sec.id}", detail={"batch_id": batch.id, "name": sec.name},
    )
    return sec


async def _section(session, institution_id: int, batch_id: int, section_id: int) -> Section:
    await _writable_batch(session, institution_id, batch_id)
    sec = await session.get(Section, section_id)
    if sec is None or sec.batch_id != batch_id:
        raise AuthError("Not found", 404)
    return sec


async def rename_section(session, institution_id, batch_id, section_id, data, actor_id) -> Section:
    sec = await _section(session, institution_id, batch_id, section_id)
    if await _section_name_taken(session, batch_id, data.name, exclude_id=sec.id):
        raise AuthError(f"Section {data.name} already exists in this batch", 409)
    previous = sec.name
    sec.name = data.name
    await session.flush()
    await record_audit(
        session, "section.updated", actor_user_id=actor_id, institution_id=institution_id,
        target=f"section:{sec.id}", detail={"previous": previous, "name": sec.name},
    )
    return sec


async def delete_section(session, institution_id, batch_id, section_id, actor_id) -> None:
    sec = await _section(session, institution_id, batch_id, section_id)
    uses = await _section_usage(session, [sec.id])
    if uses:
        raise AuthError(
            "Cannot delete this section: it still has " + ", ".join(uses) + ". Move or remove those first.", 409
        )
    name = sec.name
    await session.delete(sec)
    await session.flush()
    await record_audit(
        session, "section.deleted", actor_user_id=actor_id, institution_id=institution_id,
        target=f"section:{section_id}", detail={"batch_id": batch_id, "name": name},
    )


async def promote_batch(session: AsyncSession, institution_id: int, batch_id: int, data, actor_id: int) -> dict:
    """Move the batch and its students on to the next semester.

    Only students who are in the batch's current semester move; students held
    back or ahead keep their semester. Registrations, attempts and results from
    earlier semesters are not touched.
    """
    batch, prog = await _writable_batch(session, institution_id, batch_id)
    batch = (await session.execute(
        select(Batch).where(Batch.id == batch.id).with_for_update()
    )).scalar_one()
    current = batch.current_semester or 1
    if data.from_semester != current:
        raise AuthError(
            f"This batch is in semester {current}, not {data.from_semester}. Refresh and try again.", 409
        )
    if current >= prog.semesters:
        raise AuthError(f"This batch is already in the final semester ({prog.semesters}).", 409)
    to = current + 1
    res = await session.execute(
        update(StudentProfile)
        .where(
            StudentProfile.institution_id == institution_id,
            StudentProfile.batch_id == batch.id,
            StudentProfile.current_semester == current,
        )
        .values(current_semester=to, legacy_derived=False)
        .execution_options(synchronize_session=False)
    )
    promoted = res.rowcount or 0
    others = await session.scalar(
        select(func.count()).select_from(StudentProfile).where(
            StudentProfile.batch_id == batch.id,
            or_(StudentProfile.current_semester.is_(None), StudentProfile.current_semester != to),
        )
    )
    batch.current_semester = to
    await session.flush()
    await record_audit(
        session, "batch.promoted", actor_user_id=actor_id, institution_id=institution_id,
        target=f"batch:{batch.id}",
        detail={"from": current, "to": to, "promoted": promoted, "not_moved": others or 0},
    )
    return {"batch_id": batch.id, "from_semester": current, "to_semester": to,
            "promoted": promoted, "not_moved": others or 0}


# --- Students: list and CSV import ---
async def list_students(
    session: AsyncSession,
    institution_id: int,
    *,
    programme_id: int | None = None,
    batch_id: int | None = None,
    section_id: int | None = None,
    semester: int | None = None,
    q: str | None = None,
    page: int = 1,
) -> dict:
    student_role = select(Role.id).where(Role.name == RoleName.student.value).scalar_subquery()
    base = (
        select(InstitutionMembership, User, StudentProfile)
        .join(User, User.id == InstitutionMembership.user_id)
        .join(UserRole, (UserRole.user_id == User.id) & (UserRole.institution_id == institution_id)
              & (UserRole.role_id == student_role))
        .outerjoin(StudentProfile, (StudentProfile.user_id == User.id)
                   & (StudentProfile.institution_id == institution_id))
        # Registrations that wait or were rejected are not records yet.
        .where(InstitutionMembership.institution_id == institution_id,
               InstitutionMembership.status == UserStatus.active.value)
    )
    if programme_id is not None:
        base = base.where(StudentProfile.programme_id == programme_id)
    if batch_id is not None:
        base = base.where(StudentProfile.batch_id == batch_id)
    if section_id is not None:
        base = base.where(StudentProfile.section_id == section_id)
    if semester is not None:
        base = base.where(StudentProfile.current_semester == semester)
    if q:
        esc = q.strip().lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        like = f"%{esc}%"
        base = base.where(or_(
            func.lower(User.full_name).like(like, escape="\\"),
            func.lower(func.coalesce(InstitutionMembership.register_number, "")).like(like, escape="\\"),
            func.lower(func.coalesce(User.email, "")).like(like, escape="\\"),
        ))
    total = await session.scalar(select(func.count()).select_from(base.subquery()))
    rows = (await session.execute(
        base.order_by(InstitutionMembership.register_number, User.full_name)
        .offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE)
    )).all()
    prog_ids = {p.programme_id for _, _, p in rows if p and p.programme_id}
    batch_ids = {p.batch_id for _, _, p in rows if p and p.batch_id}
    sec_ids = {p.section_id for _, _, p in rows if p and p.section_id}
    progs = {x.id: x for x in (await session.scalars(select(Programme).where(Programme.id.in_(prog_ids)))).all()} if prog_ids else {}
    batches = dict((await session.execute(select(Batch.id, Batch.name).where(Batch.id.in_(batch_ids)))).all()) if batch_ids else {}
    secs = dict((await session.execute(select(Section.id, Section.name).where(Section.id.in_(sec_ids)))).all()) if sec_ids else {}
    items = []
    for m, u, p in rows:
        prog = progs.get(p.programme_id) if p else None
        items.append({
            "user_id": u.id,
            "roll_number": m.register_number,
            "full_name": u.full_name,
            "email": u.email,
            "status": m.status,
            "programme_id": p.programme_id if p else None,
            "programme_code": prog.code if prog and not prog.is_legacy else None,
            "programme_name": prog.name if prog else None,
            "batch_id": p.batch_id if p else None,
            "batch": batches.get(p.batch_id) if p else None,
            "section_id": p.section_id if p else None,
            "section": secs.get(p.section_id) if p else None,
            "current_semester": p.current_semester if p else None,
        })
    return {"items": items, "total": total or 0, "page": page, "page_size": PAGE_SIZE}


class _Email(BaseModel):
    email: EmailStr


def _valid_email(value: str) -> bool:
    try:
        _Email(email=value)
        return True
    except ValidationError:
        return False


COLUMN_ALIASES = {
    "roll_number": "roll_number", "roll_no": "roll_number", "roll": "roll_number",
    "register_number": "roll_number", "full_name": "full_name", "name": "full_name",
    "email": "email", "programme_code": "programme_code", "programme": "programme_code",
    "program_code": "programme_code", "batch": "batch", "section": "section",
    "current_semester": "current_semester", "semester": "current_semester",
}
REQUIRED = ("roll_number", "full_name", "programme_code", "batch", "section")


async def _is_student(session, user_id: int, institution_id: int) -> bool:
    q = (
        select(UserRole.id)
        .join(Role, Role.id == UserRole.role_id)
        .where(UserRole.user_id == user_id, UserRole.institution_id == institution_id,
               Role.name == RoleName.student.value)
    )
    return (await session.scalar(q.limit(1))) is not None


async def import_students(
    session: AsyncSession, *, institution_id: int, actor_id: int, csv_text: str, commit: bool
) -> dict:
    """Validate a student CSV; with `commit`, create or update every valid row.

    Invalid rows are reported with their reason and never block valid ones.
    Re-running the same file is safe: existing roll numbers are updated.
    """
    reader = csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff")))
    columns = {}
    for h in reader.fieldnames or []:
        key = COLUMN_ALIASES.get((h or "").strip().lower().replace(" ", "_"))
        if key and key not in columns.values():
            columns[h] = key
    missing = [c for c in REQUIRED if c not in columns.values()]
    errors: list[dict] = []
    if missing:
        return await _finish(session, institution_id, actor_id, commit, 0, [], [
            {"row": 0, "message": "Missing columns: " + ", ".join(missing)}], 0, 0)

    programmes = {
        p.code.upper(): p
        for p in (await session.scalars(
            select(Programme).where(Programme.institution_id == institution_id, Programme.is_legacy.is_(False))
        )).all()
    }
    batches: dict[tuple[int, str], Batch] = {
        (b.programme_id, b.name.upper()): b
        for b in (await session.scalars(select(Batch).where(Batch.institution_id == institution_id))).all()
    }
    sections: dict[tuple[int, str], Section] = {
        (s.batch_id, s.name.upper()): s
        for s in (await session.scalars(select(Section).where(Section.institution_id == institution_id))).all()
    }

    memberships = {
        m.register_number.upper(): m
        for m in (await session.scalars(
            select(InstitutionMembership).where(
                InstitutionMembership.institution_id == institution_id,
                InstitutionMembership.register_number.is_not(None),
            )
        )).all()
    }

    valid: list[dict] = []
    seen_roll: set[str] = set()
    seen_email: set[str] = set()
    total = 0
    for idx, raw in enumerate(reader, start=1):
        total += 1
        if total > MAX_IMPORT_ROWS:
            errors.append({"row": idx, "message": f"Only {MAX_IMPORT_ROWS} rows are allowed per file"})
            break
        row = {columns[k]: (v or "").strip() for k, v in raw.items() if k in columns}
        if not any(row.values()):
            total -= 1
            continue
        roll, name = row.get("roll_number", ""), " ".join(row.get("full_name", "").split())
        email = (row.get("email") or "").lower() or None
        empty = [c for c in REQUIRED if not row.get(c)]
        if empty:
            errors.append({"row": idx, "message": "Missing " + ", ".join(empty)})
            continue
        if len(roll) > 64 or len(name) > 255:
            errors.append({"row": idx, "message": "Roll number or name is too long"})
            continue
        if roll.upper() in seen_roll:
            errors.append({"row": idx, "message": f"Roll number {roll} appears more than once in the file"})
            continue
        if email and not _valid_email(email):
            errors.append({"row": idx, "message": f"Invalid email: {email}"})
            continue
        if email and email in seen_email:
            errors.append({"row": idx, "message": f"Email {email} appears more than once in the file"})
            continue
        prog = programmes.get(row["programme_code"].upper())
        if prog is None:
            errors.append({"row": idx, "message": f"Unknown programme code: {row['programme_code']}"})
            continue
        batch = batches.get((prog.id, row["batch"].upper()))
        if batch is None:
            errors.append({"row": idx, "message": f"Batch {row['batch']} not found in programme {prog.code}"})
            continue
        sec = sections.get((batch.id, row["section"].upper()))
        if sec is None:
            errors.append({"row": idx, "message": f"Section {row['section']} not found in batch {batch.name}"})
            continue
        sem_text = row.get("current_semester", "")
        if sem_text:
            if not sem_text.isdigit() or not 1 <= int(sem_text) <= prog.semesters:
                errors.append({"row": idx, "message": f"Semester must be a number from 1 to {prog.semesters}"})
                continue
            semester = int(sem_text)
        else:
            semester = batch.current_semester or 1

        membership = memberships.get(roll.upper())
        user = await session.get(User, membership.user_id) if membership else None
        if user is not None:
            if not await _is_student(session, user.id, institution_id):
                errors.append({"row": idx, "message": f"Roll number {roll} belongs to a staff account"})
                continue
            if email and user.email and user.email != email:
                errors.append({"row": idx, "message": f"Roll number {roll} already has a different email; change it on the People page"})
                continue
        if email and (user is None or user.email != email):
            other = await provisioning.get_user_by_email(session, email)
            if other is not None:
                errors.append({"row": idx, "message": f"Email {email} already belongs to another account"})
                continue
        if user is not None and ((email and not user.email) or name != user.full_name):
            if not await _may_change_account(session, institution_id, actor_id, user):
                errors.append({"row": idx, "message": SHARED_ACCOUNT})
                continue
        seen_roll.add(roll.upper())
        if email:
            seen_email.add(email)
        valid.append({"roll": roll, "name": name, "email": email, "user": user, "membership": membership,
                      "programme": prog, "batch": batch, "section": sec, "semester": semester})

    created = updated = 0
    if commit:
        # One hash of a discarded secret for all new rows (see provisioning.create_user).
        unusable_hash = hash_password(generate_opaque_token()) if valid else None
        for v in valid:
            user = v["user"]
            if user is None:
                user = await provisioning.create_user(
                    session, email=v["email"], full_name=v["name"],
                    password=generate_opaque_token(), status=UserStatus.active.value,
                    password_hash=unusable_hash,
                )
                await provisioning.grant_role(session, user.id, RoleName.student, institution_id)
                await provisioning.ensure_membership(
                    session, user.id, institution_id, register_number=v["roll"], status=UserStatus.active.value,
                )
                created += 1
            else:
                user.full_name = v["name"]
                if v["email"] and not user.email:
                    user.email = v["email"]
                updated += 1
            profile = await session.scalar(
                select(StudentProfile).where(StudentProfile.institution_id == institution_id,
                                             StudentProfile.user_id == user.id)
            )
            if profile is None:
                profile = StudentProfile(institution_id=institution_id, user_id=user.id)
                session.add(profile)
            profile.programme_id = v["programme"].id
            profile.batch_id = v["batch"].id
            profile.section_id = v["section"].id
            profile.current_semester = v["semester"]
            profile.legacy_derived = False
        await session.flush()
    else:
        created = sum(1 for v in valid if v["user"] is None)
        updated = len(valid) - created
    return await _finish(session, institution_id, actor_id, commit, total, valid, errors, created, updated)


async def _finish(session, institution_id, actor_id, commit, total, valid, errors, created, updated) -> dict:
    record = RosterImport(
        institution_id=institution_id,
        created_by_user_id=actor_id,
        status=(ImportStatus.committed if commit and valid else
                ImportStatus.failed if commit else ImportStatus.validated).value,
        total_rows=total,
        valid_rows=len(valid),
        error_rows=len(errors),
        errors=errors or None,
        finished_at=datetime.now(timezone.utc) if commit else None,
    )
    session.add(record)
    await session.flush()
    if commit:
        await record_audit(
            session, "students.imported", actor_user_id=actor_id, institution_id=institution_id,
            target=f"roster_import:{record.id}",
            detail={"created": created, "updated": updated, "errors": len(errors)},
        )
    return {
        "import_id": record.id,
        "status": record.status,
        "committed": commit and bool(valid),
        "total_rows": total,
        "valid_rows": len(valid),
        "error_rows": len(errors),
        "created": created,
        "updated": updated,
        "errors": errors,
    }


# --- One student at a time (gap #2, 2026-12-22) ---
EMAIL_LOCKED = "This student already has an email. Ask the Super Admin to change it."
SHARED_ACCOUNT = "This account is also used outside your college. Ask the Super Admin to change its name or email."


async def _may_change_account(session, institution_id: int, actor_id: int, user: User) -> bool:
    """Name and email belong to the account, not to the college. Whoever sets the
    email can ask for a new password, which opens every college of the account."""
    from app.services.college_email_service import only_here

    await session.refresh(user, with_for_update=True)  # it may be joining another college now
    if await only_here(session, institution_id, [user.id]):
        return True
    actor = await session.get(User, actor_id)
    return actor is not None and actor.is_super_admin


async def _roll_taken(session, institution_id: int, roll: str, exclude_user_id: int | None = None) -> bool:
    return await provisioning.register_number_taken(session, institution_id, roll, exclude_user_id)


async def _registration_check(session, institution_id: int, user_id: int, section_id: int) -> dict:
    """Course registrations are never changed here; tell the admin what to look at.

    `stale`: active registrations in section-mode offerings that do not include
    the student's section. `missing`: section-mode offerings of the section the
    student is not registered in (the offering's "Register new section members"
    fixes those).
    """
    from app.models import CourseOffering, CourseRegistration

    sec_mode = (CourseOffering.institution_id == institution_id) & (CourseOffering.registration_mode == "section")
    in_section = select(OfferingSection.offering_id).where(OfferingSection.section_id == section_id)
    stale = await session.scalar(
        select(func.count(CourseRegistration.id))
        .join(CourseOffering, CourseOffering.id == CourseRegistration.offering_id)
        .where(sec_mode, CourseRegistration.student_user_id == user_id,
               CourseRegistration.status == "active", CourseRegistration.offering_id.not_in(in_section))
    )
    registered = select(CourseRegistration.offering_id).where(
        CourseRegistration.student_user_id == user_id, CourseRegistration.status == "active")
    missing = await session.scalar(
        select(func.count(CourseOffering.id)).where(
            sec_mode, CourseOffering.id.in_(in_section), CourseOffering.id.not_in(registered))
    )
    return {"stale_registrations": stale or 0, "offerings_not_registered": missing or 0}


async def create_student(session: AsyncSession, institution_id: int, data, actor_id: int):
    """Add one student with a placement; returns (user, raw set-password token, expiry)."""
    from app.models import PasswordResetToken
    from app.security import hash_token
    from app.services.platform_user_service import SET_PASSWORD_TTL, _student_placement

    prog, batch, sec, semester = await _student_placement(session, institution_id, data)
    if await _roll_taken(session, institution_id, data.roll_number):
        raise AuthError("This roll number is already used in this college", 409)
    if data.email and await provisioning.get_user_by_email(session, data.email) is not None:
        raise AuthError("An account with this email already exists", 409)
    user = await provisioning.create_user(
        session, email=data.email, full_name=data.full_name,
        password=generate_opaque_token(), status=UserStatus.active.value,
    )
    await provisioning.grant_role(session, user.id, RoleName.student, institution_id)
    await provisioning.ensure_membership(
        session, user.id, institution_id, register_number=data.roll_number, status=UserStatus.active.value,
    )
    session.add(StudentProfile(
        institution_id=institution_id, user_id=user.id, programme_id=prog.id, batch_id=batch.id,
        section_id=sec.id, current_semester=semester, legacy_derived=False,
    ))
    raw = generate_opaque_token()
    expires_at = datetime.now(timezone.utc) + SET_PASSWORD_TTL
    session.add(PasswordResetToken(user_id=user.id, token_hash=hash_token(raw), expires_at=expires_at))
    await record_audit(
        session, "student.created", actor_user_id=actor_id, institution_id=institution_id,
        target=str(user.id),
        detail={"programme_id": prog.id, "batch_id": batch.id, "section_id": sec.id,
                "current_semester": semester, "has_email": data.email is not None},
    )
    await session.flush()
    return user, raw, expires_at


async def update_student(session: AsyncSession, institution_id: int, user_id: int, data, actor_id: int) -> dict:
    """Correct one student's name, roll number, email (only when missing) and placement."""
    from app.services.platform_user_service import _student_placement

    membership = await session.scalar(
        select(InstitutionMembership).where(
            InstitutionMembership.institution_id == institution_id,
            InstitutionMembership.user_id == user_id,
        ).with_for_update()
    )
    if membership is None or not await _is_student(session, user_id, institution_id):
        raise AuthError("Student not found", 404)
    if membership.status != UserStatus.active.value:
        raise AuthError("Approve this student's registration before changing the record", 409)
    user = await session.get(User, user_id)
    prog, batch, sec, semester = await _student_placement(session, institution_id, data)
    if await _roll_taken(session, institution_id, data.roll_number, exclude_user_id=user_id):
        raise AuthError("This roll number is already used in this college", 409)
    if data.email and data.email != user.email:
        if user.email:
            raise AuthError(EMAIL_LOCKED, 409)
        if await provisioning.get_user_by_email(session, data.email) is not None:
            raise AuthError("An account with this email already exists", 409)
    if (data.email and not user.email) or data.full_name != user.full_name:
        if not await _may_change_account(session, institution_id, actor_id, user):
            raise AuthError(SHARED_ACCOUNT, 403)
    profile = await session.scalar(
        select(StudentProfile).where(StudentProfile.institution_id == institution_id,
                                     StudentProfile.user_id == user_id)
    )
    if profile is None:
        profile = StudentProfile(institution_id=institution_id, user_id=user_id)
        session.add(profile)
    previous = {
        "roll_number_changed": membership.register_number != data.roll_number,
        "programme_id": profile.programme_id, "batch_id": profile.batch_id,
        "section_id": profile.section_id, "current_semester": profile.current_semester,
    }
    user.full_name = data.full_name
    if data.email and not user.email:
        user.email = data.email
    membership.register_number = data.roll_number
    profile.programme_id, profile.batch_id, profile.section_id = prog.id, batch.id, sec.id
    profile.current_semester = semester
    profile.legacy_derived = False
    await record_audit(
        session, "student.updated", actor_user_id=actor_id, institution_id=institution_id,
        target=str(user_id),
        detail={"previous": previous,
                "new": {"programme_id": prog.id, "batch_id": batch.id, "section_id": sec.id,
                        "current_semester": semester}},
    )
    await session.flush()
    return await _registration_check(session, institution_id, user_id, sec.id)

"""Institution-Admin operations: academic structure, provisioning, enrollment."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AcademicYear,
    ClassGroup,
    Course,
    Department,
    Enrollment,
    EnrollmentStatus,
    GradeLevel,
    Institution,
    InstitutionMembership,
    InstitutionStatus,
    Invitation,
    InvitationStatus,
    PasswordResetToken,
    RoleName,
    TeacherAssignment,
    Term,
    User,
    UserRole,
    UserStatus,
)
from app.security import generate_opaque_token, hash_token
from app.services import notification_service, provisioning
from app.services.auth_service import AuthError, find_institution_by_code, record_audit

VALID_INVITE_ROLES = {RoleName.teacher.value, RoleName.student.value}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


# --- Academic structure ---
async def create_academic_year(session, institution_id, data) -> AcademicYear:
    obj = AcademicYear(
        institution_id=institution_id,
        name=data.name,
        start_date=data.start_date,
        end_date=data.end_date,
        is_current=data.is_current,
    )
    session.add(obj)
    await session.flush()
    return obj


async def create_term(session, institution_id, data) -> Term:
    year = await session.get(AcademicYear, data.academic_year_id)
    if year is None or year.institution_id != institution_id:
        raise AuthError("Academic year not in this institution", status_code=404)
    obj = Term(
        institution_id=institution_id,
        academic_year_id=data.academic_year_id,
        name=data.name,
        sequence=data.sequence,
        start_date=data.start_date,
        end_date=data.end_date,
    )
    session.add(obj)
    await session.flush()
    return obj


async def create_grade_level(session, institution_id, data) -> GradeLevel:
    obj = GradeLevel(
        institution_id=institution_id,
        name=data.name,
        kind=data.kind,
        sequence=data.sequence,
    )
    session.add(obj)
    await session.flush()
    return obj


async def create_department(session, institution_id, data) -> Department:
    obj = Department(institution_id=institution_id, name=data.name, code=data.code)
    session.add(obj)
    await session.flush()
    return obj


DUPLICATE_COURSE = "This course code already exists for this regulation"


async def check_course_code(
    session: AsyncSession,
    institution_id: int,
    code: str,
    regulation: str | None,
    exclude_id: int | None = None,
) -> None:
    """US-29: a code is unique per regulation (case-insensitive) within a college."""
    q = select(Course.id).where(
        Course.institution_id == institution_id,
        func.upper(Course.code) == code.upper(),
        func.coalesce(Course.regulation, "") == (regulation or ""),
    )
    if exclude_id is not None:
        q = q.where(Course.id != exclude_id)
    if await session.scalar(q.limit(1)) is not None:
        raise AuthError(DUPLICATE_COURSE, 409)


async def create_course(session, institution_id, data) -> Course:
    if data.department_id is not None:
        dept = await session.get(Department, data.department_id)
        if dept is None or dept.institution_id != institution_id:
            raise AuthError("Department not in this institution", status_code=404)
    await check_course_code(session, institution_id, data.code, data.regulation)
    obj = Course(institution_id=institution_id, **data.model_dump())
    session.add(obj)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AuthError(DUPLICATE_COURSE, 409)
    return obj


async def create_class_group(session, institution_id, data) -> ClassGroup:
    await _check_tenant_refs(session, ClassGroup, institution_id, data.model_dump())
    obj = ClassGroup(
        institution_id=institution_id,
        name=data.name,
        kind=data.kind,
        grade_level_id=data.grade_level_id,
        term_id=data.term_id,
        course_id=data.course_id,
    )
    session.add(obj)
    await session.flush()
    return obj


async def list_rows(session: AsyncSession, model, institution_id: int) -> list:
    res = await session.execute(
        select(model).where(model.institution_id == institution_id).order_by(model.id)
    )
    return list(res.scalars().all())


def row_dict(obj) -> dict:
    """Serialize a row's columns (minus the tenant id) for list views."""
    out = {}
    for col in obj.__table__.columns:
        if col.name == "institution_id":
            continue
        val = getattr(obj, col.name)
        out[col.name] = val.isoformat() if hasattr(val, "isoformat") else val
    return out


# Foreign keys that must stay inside the same institution when edited.
_TENANT_REFS = {
    Term: {"academic_year_id": AcademicYear},
    Course: {"department_id": Department},
    ClassGroup: {
        "grade_level_id": GradeLevel,
        "term_id": Term,
        "course_id": Course,
    },
}


async def _get_owned(session: AsyncSession, model, institution_id: int, obj_id: int):
    obj = await session.get(model, obj_id)
    if obj is None or obj.institution_id != institution_id:
        raise AuthError("Not found", 404)
    return obj


async def _check_tenant_refs(
    session: AsyncSession, model, institution_id: int, values: dict
) -> None:
    """Every linked row (term, grade, course…) must exist in the SAME institution."""
    for field, ref_model in _TENANT_REFS.get(model, {}).items():
        ref_id = values.get(field)
        if ref_id is not None:
            ref = await session.get(ref_model, ref_id)
            if ref is None or ref.institution_id != institution_id:
                raise AuthError(f"{ref_model.__name__} not in this institution", 404)


async def _usage(session: AsyncSession, obj) -> list[str]:
    """Describe rows in OTHER tables that reference `obj` via a foreign key.

    The schema uses ON DELETE CASCADE / SET NULL on several of these links
    (e.g. enrollments -> class_groups), so letting the delete through would
    silently destroy or detach history. Callers refuse the delete instead.
    """
    table = obj.__table__
    found: list[str] = []
    for other in table.metadata.sorted_tables:
        for fk in other.foreign_keys:
            if fk.column.table is not table:
                continue
            count = await session.scalar(
                select(func.count()).select_from(other).where(fk.parent == obj.id)
            )
            if count:
                label = other.name.replace("_", " ")
                found.append(f"{count} {label}")
    return found


async def update_row(
    session: AsyncSession, model, institution_id: int, obj_id: int, values: dict
):
    obj = await _get_owned(session, model, institution_id, obj_id)
    await _check_tenant_refs(session, model, institution_id, values)
    if model is Course:
        await check_course_code(
            session, institution_id, values["code"], values.get("regulation"), exclude_id=obj.id
        )
    for field, val in values.items():
        setattr(obj, field, val)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        if model is Course:
            raise AuthError(DUPLICATE_COURSE, 409)
        raise AuthError("Another record already uses these values", 409)
    return obj


async def delete_row(
    session: AsyncSession, model, institution_id: int, obj_id: int
) -> None:
    obj = await _get_owned(session, model, institution_id, obj_id)
    in_use = await _usage(session, obj)
    if in_use:
        raise AuthError(
            "Cannot delete: still used by " + ", ".join(in_use)
            + ". Remove or reassign those first.",
            409,
        )
    try:
        await session.delete(obj)
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AuthError("This record is in use and cannot be deleted", 409)


# --- Provisioning: invitations ---
async def create_invitation(
    session: AsyncSession, institution_id: int, actor_id: int, data
) -> tuple[Invitation, str]:
    if data.role not in VALID_INVITE_ROLES:
        raise AuthError("Invitations are limited to teacher or student", 400)
    number = (data.register_number or "").strip() or None
    if number and await provisioning.register_number_taken(session, institution_id, number):
        raise AuthError(ROLL_TAKEN, 409)
    raw = generate_opaque_token()
    inv = Invitation(
        institution_id=institution_id,
        email=data.email.lower() if data.email else None,
        role=data.role,
        register_number=number,
        token_hash=hash_token(raw),
        status=InvitationStatus.pending.value,
        expires_at=_utcnow() + timedelta(days=14),
        created_by_user_id=actor_id,
    )
    session.add(inv)
    await record_audit(
        session,
        "account.invited",
        actor_user_id=actor_id,
        institution_id=institution_id,
        detail={"role": data.role},
    )
    await session.flush()
    return inv, raw


ROLL_TAKEN = "This roll number is already used in this college"
INVITATION_REVOKED = "This invitation is no longer valid"
INVITATION_TTL = timedelta(days=14)


def invitation_status(inv: Invitation) -> str:
    """A pending invitation past its expiry reads as expired."""
    if inv.status == InvitationStatus.pending.value and _aware(inv.expires_at) < _utcnow():
        return InvitationStatus.expired.value
    return inv.status


def _invitation_out(inv: Invitation, created_by: str | None = None) -> dict:
    return {
        "id": inv.id, "email": inv.email, "role": inv.role, "register_number": inv.register_number,
        "status": invitation_status(inv), "expires_at": inv.expires_at.isoformat(),
        "created_at": inv.created_at.isoformat(), "created_by_name": created_by,
    }


async def list_invitations(session: AsyncSession, institution_id: int, status: str | None = None) -> list[dict]:
    """US-22: the college's invitations, newest first (at most 500)."""
    res = await session.execute(
        select(Invitation, User.full_name)
        .outerjoin(User, User.id == Invitation.created_by_user_id)
        .where(Invitation.institution_id == institution_id)
        .order_by(Invitation.created_at.desc(), Invitation.id.desc())
        .limit(500)
    )
    rows = [_invitation_out(inv, name) for inv, name in res.all()]
    return [r for r in rows if status is None or r["status"] == status]


async def _own_invitation(session: AsyncSession, institution_id: int, invitation_id: int) -> Invitation:
    inv = await session.get(Invitation, invitation_id)
    if inv is None or inv.institution_id != institution_id:
        raise AuthError("Invitation not found", 404)
    return inv


async def revoke_invitation(
    session: AsyncSession, institution_id: int, invitation_id: int, actor_id: int
) -> tuple[dict, bool]:
    """Pending (or expired) invitations become revoked; repeating is a no-op."""
    inv = await _own_invitation(session, institution_id, invitation_id)
    if inv.status == InvitationStatus.revoked.value:
        return _invitation_out(inv), False
    if inv.status == InvitationStatus.accepted.value:
        raise AuthError("This invitation has already been accepted", 409)
    inv.status = InvitationStatus.revoked.value
    await record_audit(session, "account.invitation_revoked", actor_user_id=actor_id,
                       institution_id=institution_id, detail={"invitation_id": inv.id, "role": inv.role})
    await session.flush()
    return _invitation_out(inv), True


async def resend_invitation(
    session: AsyncSession, institution_id: int, invitation_id: int, actor_id: int
) -> tuple[Invitation, str]:
    """A pending or expired invitation gets a new token and a fresh 14 days; the old link stops working."""
    inv = await _own_invitation(session, institution_id, invitation_id)
    if inv.status == InvitationStatus.accepted.value:
        raise AuthError("This invitation has already been accepted", 409)
    if inv.status == InvitationStatus.revoked.value:
        raise AuthError("This invitation was revoked. Create a new one instead.", 409)
    raw = generate_opaque_token()
    inv.token_hash = hash_token(raw)
    inv.status = InvitationStatus.pending.value
    inv.expires_at = _utcnow() + INVITATION_TTL
    await record_audit(session, "account.invitation_resent", actor_user_id=actor_id,
                       institution_id=institution_id, detail={"invitation_id": inv.id, "role": inv.role})
    await session.flush()
    return inv, raw


async def _open_invitation(session: AsyncSession, token: str) -> Invitation:
    """The pending invitation of this token, locked until the caller commits."""
    res = await session.execute(
        select(Invitation)
        .where(Invitation.token_hash == hash_token(token))
        .with_for_update()  # single use, even for two requests at once
    )
    inv = res.scalar_one_or_none()
    if inv is not None and inv.status == InvitationStatus.revoked.value:
        raise AuthError(INVITATION_REVOKED, 400)
    if inv is None or inv.status != InvitationStatus.pending.value:
        raise AuthError("This invitation has already been used or is not valid", 400)
    inst = await session.get(Institution, inv.institution_id)
    if inst is None or inst.status != InstitutionStatus.active.value:
        raise AuthError("This institution is not currently active", 403)
    if _aware(inv.expires_at) < _utcnow():
        inv.status = InvitationStatus.expired.value
        raise AuthError("Invitation expired", 400)
    return inv


async def _check_invited_number(session: AsyncSession, inv: Invitation) -> None:
    """The roll number may have been given to somebody else since the invitation."""
    if inv.register_number and await provisioning.register_number_taken(
        session, inv.institution_id, inv.register_number
    ):
        raise AuthError(ROLL_TAKEN + ". Ask the college for a new invitation.", 409)


async def _finish_invitation(session: AsyncSession, inv: Invitation, user: User, *, existing: bool) -> None:
    await provisioning.grant_role(session, user.id, RoleName(inv.role), inv.institution_id)
    await provisioning.ensure_membership(
        session,
        user.id,
        inv.institution_id,
        register_number=inv.register_number,
        status=UserStatus.active.value,
    )
    inv.status = InvitationStatus.accepted.value
    inv.accepted_user_id = user.id
    await record_audit(
        session,
        "account.invitation_accepted",
        actor_user_id=user.id,
        institution_id=inv.institution_id,
        detail={"role": inv.role, "existing_account": existing},
    )


async def accept_invitation_signed_in(session: AsyncSession, token: str, current) -> Invitation:
    """Joins the college with the account that is signed in (it keeps its password).

    An invitation sent to an email only works for the account with that email.
    A person who already belongs to the college is refused: the College Admin
    changes their role there, and an ended membership must not come back.
    """
    inv = await _open_invitation(session, token)
    if inv.email and inv.email != (current.email or "").lower():
        raise AuthError("This invitation was sent to another email address. Sign in with that account.", 403)
    if current.is_super_admin:
        raise AuthError("A Super Admin account cannot join a college", 409)
    if inv.role == RoleName.student.value and current.platform_roles:
        raise AuthError("An account with a platform role cannot join as a student", 409)
    # Two invitations of one college accepted at the same moment: one waits here.
    user = await session.scalar(select(User).where(User.id == current.id).with_for_update())
    member = await session.scalar(select(InstitutionMembership.id).where(
        InstitutionMembership.user_id == user.id,
        InstitutionMembership.institution_id == inv.institution_id,
    ))
    if member is not None:
        raise AuthError("This account already belongs to this college. Ask the College Admin to change it.", 409)
    await _check_invited_number(session, inv)
    await _finish_invitation(session, inv, user, existing=True)
    # A set-password link that an admin of another college still holds would
    # open this college too.
    await session.execute(
        update(PasswordResetToken)
        .where(PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None))
        .values(used_at=_utcnow())
    )
    user.last_institution_id = inv.institution_id  # opens in the new college
    return inv


async def accept_invitation(session: AsyncSession, data) -> User:
    inv = await _open_invitation(session, data.token)
    if inv.email and await provisioning.get_user_by_email(session, inv.email):
        raise AuthError(
            "An account with this email already exists. Sign in with it to join this college.",
            409,
        )
    await _check_invited_number(session, inv)

    user = await provisioning.create_user(
        session,
        email=inv.email,
        full_name=data.full_name,
        password=data.password,
        status=UserStatus.active.value,
    )
    await _finish_invitation(session, inv, user, existing=False)
    return user


# --- Student self-registration (pending admin approval) ---
async def student_self_register(session: AsyncSession, data) -> User:
    institution = await find_institution_by_code(session, data.institution_code)
    if institution is None:
        raise AuthError("Unknown institution code", 404)
    if institution.status != InstitutionStatus.active.value:
        raise AuthError("This institution is not accepting registrations", 403)

    # Register number must be unique within the institution.
    number = data.register_number.strip()
    if not number:
        raise AuthError("Enter your roll number", 422)
    if await provisioning.register_number_taken(session, institution.id, number):
        # Usually a student whose school already imported them: they don't
        # register again, they activate the existing account.
        raise AuthError(
            "This register number already has an account. If your institution "
            "added you, ask your institution admin for an activation link to set "
            "your password.",
            409,
        )

    if data.email and await provisioning.get_user_by_email(session, data.email):
        raise AuthError(
            "This email cannot be used to register. Sign in instead, or ask your "
            "college admin for help.",
            409,
        )

    # Account and membership both stay pending until an Institution Admin
    # approves; a pending account cannot authenticate.
    user = await provisioning.create_user(
        session,
        email=data.email,
        full_name=data.full_name,
        password=data.password,
        status=UserStatus.pending.value,
    )
    await provisioning.grant_role(
        session, user.id, RoleName.student, institution.id
    )
    await provisioning.ensure_membership(
        session,
        user.id,
        institution.id,
        register_number=number,
        status=UserStatus.pending.value,
    )
    await record_audit(
        session,
        "student.self_registered",
        actor_user_id=user.id,
        institution_id=institution.id,
    )
    return user


async def approve_membership(
    session: AsyncSession, institution_id: int, actor_id: int, user_id: int
) -> InstitutionMembership:
    res = await session.execute(
        select(InstitutionMembership).where(
            InstitutionMembership.user_id == user_id,
            InstitutionMembership.institution_id == institution_id,
        )
    )
    membership = res.scalar_one_or_none()
    if membership is None:
        raise AuthError("Membership not found", 404)
    was_pending = membership.status == UserStatus.pending.value
    if membership.status == UserStatus.disabled.value:
        # Rejected, or ended when the person asked for deletion: only they can join again.
        raise AuthError("Only a pending registration can be approved", 409)
    if was_pending and membership.register_number and await provisioning.register_number_taken(
        session, institution_id, membership.register_number, exclude_user_id=user_id
    ):
        raise AuthError(ROLL_TAKEN + ". Reject this registration, or correct the other record first.", 409)
    membership.status = UserStatus.active.value
    # Activate the account too, so an approved student can authenticate.
    student = await session.get(User, user_id)
    if student is not None and student.status == UserStatus.pending.value:
        student.status = UserStatus.active.value
    await record_audit(
        session,
        "student.membership_approved",
        actor_user_id=actor_id,
        institution_id=institution_id,
        target=str(user_id),
    )
    if was_pending:
        await notification_service.registration_decided(
            session, institution_id=institution_id, user_id=user_id, approved=True
        )
    return membership


# --- Teacher assignments ---
async def assign_teacher(
    session: AsyncSession, institution_id: int, actor_id: int, data
) -> TeacherAssignment:
    cg = await session.get(ClassGroup, data.class_group_id)
    if cg is None or cg.institution_id != institution_id:
        raise AuthError("Class group not in this institution", 404)
    if not await _user_has_role(
        session, data.teacher_user_id, RoleName.teacher, institution_id
    ):
        raise AuthError("Target user is not a teacher in this institution", 400)
    dup = await session.scalar(
        select(TeacherAssignment.id).where(
            TeacherAssignment.teacher_user_id == data.teacher_user_id,
            TeacherAssignment.class_group_id == data.class_group_id,
        )
    )
    if dup is not None:
        raise AuthError("This teacher is already assigned to that class group", 409)
    obj = TeacherAssignment(
        institution_id=institution_id,
        teacher_user_id=data.teacher_user_id,
        class_group_id=data.class_group_id,
    )
    session.add(obj)
    await record_audit(
        session,
        "teacher.assigned",
        actor_user_id=actor_id,
        institution_id=institution_id,
        detail={"class_group_id": data.class_group_id},
    )
    await session.flush()
    return obj


async def _user_has_role(
    session: AsyncSession, user_id: int, role: RoleName, institution_id: int
) -> bool:
    role_id = await provisioning.get_role_id(session, role)
    res = await session.execute(
        select(UserRole.id).where(
            UserRole.user_id == user_id,
            UserRole.role_id == role_id,
            UserRole.institution_id == institution_id,
        )
    )
    return res.scalar_one_or_none() is not None


# --- Enrollments (history preserved) ---
async def enroll_student(
    session: AsyncSession, institution_id: int, actor_id: int, data
) -> Enrollment:
    cg = await session.get(ClassGroup, data.class_group_id)
    if cg is None or cg.institution_id != institution_id:
        raise AuthError("Class group not in this institution", 404)
    if not await _user_has_role(
        session, data.student_user_id, RoleName.student, institution_id
    ):
        raise AuthError("Target user is not a student in this institution", 400)
    if data.term_id is not None:
        term = await session.get(Term, data.term_id)
        if term is None or term.institution_id != institution_id:
            raise AuthError("Term not in this institution", 404)
    existing = await session.scalar(
        select(Enrollment.id).where(
            Enrollment.student_user_id == data.student_user_id,
            Enrollment.class_group_id == data.class_group_id,
            Enrollment.status == EnrollmentStatus.active.value,
        ).limit(1)
    )
    if existing is not None:
        raise AuthError("Student is already enrolled in this class group", 409)
    obj = Enrollment(
        institution_id=institution_id,
        student_user_id=data.student_user_id,
        class_group_id=data.class_group_id,
        term_id=data.term_id,
        status=EnrollmentStatus.active.value,
    )
    session.add(obj)
    await record_audit(
        session,
        "student.enrolled",
        actor_user_id=actor_id,
        institution_id=institution_id,
        detail={"class_group_id": data.class_group_id},
    )
    await session.flush()
    return obj


async def transfer_enrollment(
    session: AsyncSession, institution_id: int, actor_id: int, data
) -> Enrollment:
    current = await session.get(Enrollment, data.enrollment_id)
    if current is None or current.institution_id != institution_id:
        raise AuthError("Enrollment not found", 404)
    if current.status != EnrollmentStatus.active.value:
        raise AuthError("Only an active enrollment can be transferred", 409)
    target = await session.get(ClassGroup, data.new_class_group_id)
    if target is None or target.institution_id != institution_id:
        raise AuthError("Class group not in this institution", 404)
    already = await session.scalar(
        select(Enrollment.id).where(
            Enrollment.student_user_id == current.student_user_id,
            Enrollment.class_group_id == target.id,
            Enrollment.status == EnrollmentStatus.active.value,
        ).limit(1)
    )
    if target.id == current.class_group_id or already is not None:
        raise AuthError("Student is already in this class group", 409)
    if data.term_id is not None:
        term = await session.get(Term, data.term_id)
        if term is None or term.institution_id != institution_id:
            raise AuthError("Term not in this institution", 404)
    # Preserve history: close the old enrollment, create a new one.
    current.status = EnrollmentStatus.transferred.value
    current.ended_at = _utcnow()
    new = Enrollment(
        institution_id=institution_id,
        student_user_id=current.student_user_id,
        class_group_id=data.new_class_group_id,
        term_id=data.term_id or current.term_id,
        status=EnrollmentStatus.active.value,
    )
    session.add(new)
    await record_audit(
        session,
        "student.transferred",
        actor_user_id=actor_id,
        institution_id=institution_id,
        detail={
            "from_class_group": current.class_group_id,
            "to_class_group": data.new_class_group_id,
        },
    )
    await session.flush()
    return new

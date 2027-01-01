"""Institution-Admin people management: member lists, approvals, access links.

Everything here is tenant-scoped by the caller (router dependencies enforce the
institution); queries additionally filter on ``institution_id`` so a forged id
can never reach another tenant's rows.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Batch,
    ClassGroup,
    Enrollment,
    EnrollmentStatus,
    InstitutionMembership,
    PasswordResetToken,
    Programme,
    Role,
    RoleName,
    Section,
    StudentProfile,
    TeacherAssignment,
    User,
    UserRole,
    UserStatus,
)
from app.paging import PAGE_SIZE, page_of
from app.security import generate_opaque_token, hash_token
from app.services import notification_service
from app.services.auth_service import AuthError, record_audit

# Activation / reset links issued by an admin stay valid for a week so they can
# be handed out in class; self-service reset links keep the shorter default.
ACCESS_LINK_TTL = timedelta(days=7)

_PLATFORM_ROLES = {RoleName.super_admin.value, RoleName.central_academic_reviewer.value}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


async def list_members(
    session: AsyncSession,
    institution_id: int,
    *,
    roles: list[str] | None = None,
    status: str | None = None,
    q: str | None = None,
    page: int | None = None,
    page_size: int = PAGE_SIZE,
) -> list[dict] | dict:
    """Members of one institution with their roles and active class groups;
    ``q`` looks for a part of the name, roll number or email (US-24)."""
    stmt = (
        select(InstitutionMembership, User)
        .join(User, User.id == InstitutionMembership.user_id)
        .where(InstitutionMembership.institution_id == institution_id)
        .order_by(User.full_name, User.id)
    )
    if status:
        stmt = stmt.where(InstitutionMembership.status == status)
    if roles:
        stmt = stmt.where(User.id.in_(
            select(UserRole.user_id).join(Role, Role.id == UserRole.role_id)
            .where(UserRole.institution_id == institution_id, Role.name.in_(roles))
        ))
    words = " ".join((q or "").split()).lower()
    if words:
        stmt = stmt.where(or_(*[
            func.lower(column).contains(words, autoescape=True)
            for column in (User.full_name, User.email, InstitutionMembership.register_number)
        ]))
    stmt, pages = await page_of(session, stmt, page, page_size)
    rows = (await session.execute(stmt)).all()
    items = await _member_rows(session, institution_id, rows) if rows else []
    return items if pages is None else {"items": items, **pages}


async def _member_rows(session: AsyncSession, institution_id: int, rows) -> list[dict]:
    user_ids = [u.id for _, u in rows]

    role_rows = await session.execute(
        select(UserRole.user_id, Role.name)
        .join(Role, Role.id == UserRole.role_id)
        .where(UserRole.user_id.in_(user_ids), UserRole.institution_id == institution_id)
    )
    roles: dict[int, list[str]] = {}
    for uid, name in role_rows.all():
        roles.setdefault(uid, []).append(name)

    enr_rows = await session.execute(
        select(Enrollment.id, Enrollment.student_user_id, ClassGroup.id, ClassGroup.name)
        .join(ClassGroup, ClassGroup.id == Enrollment.class_group_id)
        .where(
            Enrollment.institution_id == institution_id,
            Enrollment.student_user_id.in_(user_ids),
            Enrollment.status == EnrollmentStatus.active.value,
        )
    )
    enrollments: dict[int, list[dict]] = {}
    for eid, uid, cg_id, cg_name in enr_rows.all():
        enrollments.setdefault(uid, []).append(
            {"enrollment_id": eid, "class_group_id": cg_id, "class_group_name": cg_name}
        )

    placed = {
        uid: {"programme": code if code and not code.startswith("_") else None, "batch": batch, "section": section}
        for uid, code, batch, section in (await session.execute(
            select(StudentProfile.user_id, Programme.code, Batch.name, Section.name)
            .outerjoin(Programme, Programme.id == StudentProfile.programme_id)
            .outerjoin(Batch, Batch.id == StudentProfile.batch_id)
            .outerjoin(Section, Section.id == StudentProfile.section_id)
            .where(StudentProfile.institution_id == institution_id, StudentProfile.user_id.in_(user_ids),
                   StudentProfile.section_id.is_not(None))
        )).all()
    }

    out = []
    for membership, user in rows:
        user_roles = sorted(roles.get(user.id, []))
        out.append(
            {
                "user_id": user.id,
                "full_name": user.full_name,
                "email": user.email,
                "register_number": membership.register_number,
                "roles": user_roles,
                "status": membership.status,
                "joined_at": membership.created_at.isoformat(),
                "enrollments": enrollments.get(user.id, []),
                # Where the student is now (US-30); `enrollments` is the old model.
                "placement": placed.get(user.id),
            }
        )
    return out


async def _membership(
    session: AsyncSession, institution_id: int, user_id: int
) -> InstitutionMembership:
    m = await session.scalar(
        select(InstitutionMembership).where(
            InstitutionMembership.user_id == user_id,
            InstitutionMembership.institution_id == institution_id,
        )
    )
    if m is None:
        raise AuthError("Member not found in this institution", 404)
    return m


async def reject_membership(
    session: AsyncSession, institution_id: int, actor_id: int, user_id: int
) -> InstitutionMembership:
    """Decline a pending self-registration (the account stays unable to sign in)."""
    m = await _membership(session, institution_id, user_id)
    if m.status != UserStatus.pending.value:
        raise AuthError("Only a pending membership can be rejected", 409)
    m.status = UserStatus.disabled.value
    user = await session.get(User, user_id)
    other = await session.scalar(
        select(InstitutionMembership.id).where(
            InstitutionMembership.user_id == user_id,
            InstitutionMembership.institution_id != institution_id,
        ).limit(1)
    )
    if user is not None and user.status == UserStatus.pending.value and other is None:
        user.status = UserStatus.disabled.value
    await record_audit(
        session,
        "student.membership_rejected",
        actor_user_id=actor_id,
        institution_id=institution_id,
        target=str(user_id),
    )
    await notification_service.registration_decided(
        session, institution_id=institution_id, user_id=user_id, approved=False
    )
    return m


async def issue_access_link(
    session: AsyncSession, institution_id: int, actor_id: int, user_id: int
) -> tuple[str, datetime]:
    """One-time link that lets a member set their own password.

    Used to activate students created by a roster import (they never chose a
    password) and to help a member who forgot theirs while email is stubbed.
    An admin may only do this for accounts that belong solely to their
    institution, never for platform accounts or members shared with another
    institution — otherwise one tenant's admin could take over an account
    used elsewhere.
    """
    m = await _membership(session, institution_id, user_id)
    if m.status == UserStatus.pending.value:
        raise AuthError("Approve this membership before sending an access link", 409)
    # Locked: the person may be joining another college at this moment.
    user = await session.get(User, user_id, with_for_update=True)
    if user is None or user.is_super_admin:
        raise AuthError("Member not found in this institution", 404)
    if user.status == UserStatus.disabled.value or m.status == UserStatus.disabled.value:
        raise AuthError("This account is disabled", 409)
    platform = await session.scalar(
        select(UserRole.id)
        .join(Role, Role.id == UserRole.role_id)
        .where(UserRole.user_id == user_id, Role.name.in_(_PLATFORM_ROLES))
        .limit(1)
    )
    elsewhere = await session.scalar(
        select(InstitutionMembership.id).where(
            InstitutionMembership.user_id == user_id,
            InstitutionMembership.institution_id != institution_id,
        ).limit(1)
    )
    if platform is not None or elsewhere is not None:
        raise AuthError(
            "This account is shared with another institution; ask the Super Admin to reset it",
            403,
        )
    if user_id == actor_id:
        raise AuthError("Use Change password for your own account", 400)

    raw = generate_opaque_token()
    expires_at = _utcnow() + ACCESS_LINK_TTL
    session.add(
        PasswordResetToken(user_id=user_id, token_hash=hash_token(raw), expires_at=expires_at)
    )
    await record_audit(
        session,
        "account.access_link_issued",
        actor_user_id=actor_id,
        institution_id=institution_id,
        target=str(user_id),
    )
    return raw, expires_at


async def list_teacher_assignments(session: AsyncSession, institution_id: int) -> list[dict]:
    rows = await session.execute(
        select(TeacherAssignment, User.full_name, ClassGroup.name)
        .join(User, User.id == TeacherAssignment.teacher_user_id)
        .join(ClassGroup, ClassGroup.id == TeacherAssignment.class_group_id)
        .where(TeacherAssignment.institution_id == institution_id)
        .order_by(ClassGroup.name, User.full_name)
    )
    return [
        {
            "id": ta.id,
            "teacher_user_id": ta.teacher_user_id,
            "teacher_name": teacher,
            "class_group_id": ta.class_group_id,
            "class_group_name": group,
        }
        for ta, teacher, group in rows.all()
    ]


async def remove_teacher_assignment(
    session: AsyncSession, institution_id: int, actor_id: int, assignment_id: int
) -> None:
    ta = await session.get(TeacherAssignment, assignment_id)
    if ta is None or ta.institution_id != institution_id:
        raise AuthError("Assignment not found", 404)
    await session.delete(ta)
    await record_audit(
        session,
        "teacher.unassigned",
        actor_user_id=actor_id,
        institution_id=institution_id,
        detail={"class_group_id": ta.class_group_id, "teacher_user_id": ta.teacher_user_id},
    )

"""US-33: the College Admin makes a faculty member Head of a Department."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Department, InstitutionMembership, Role, RoleName, User, UserRole, UserStatus
from app.services.auth_service import AuthError, record_audit


async def set_hod(
    session: AsyncSession, *, institution_id: int, department_id: int, user_id: int | None, actor_id: int
) -> Department:
    dept = await session.get(Department, department_id)
    if dept is None or dept.institution_id != institution_id:
        raise AuthError("Department not found", 404)
    if user_id is not None:
        member = await session.scalar(select(InstitutionMembership).where(
            InstitutionMembership.user_id == user_id,
            InstitutionMembership.institution_id == institution_id,
            InstitutionMembership.status == UserStatus.active.value,
        ))
        teacher = await session.scalar(
            select(UserRole.id).join(Role, Role.id == UserRole.role_id).where(
                UserRole.user_id == user_id, UserRole.institution_id == institution_id,
                Role.name == RoleName.teacher.value,
            ).limit(1)
        )
        user = await session.get(User, user_id)
        if member is None or teacher is None or user is None or user.status != UserStatus.active.value:
            raise AuthError("Choose an active faculty member of this college", 422)
    previous = dept.hod_user_id
    if previous == user_id:
        return dept
    dept.hod_user_id = user_id
    await record_audit(
        session, "department.hod_assigned" if user_id else "department.hod_removed",
        actor_user_id=actor_id, institution_id=institution_id, target=f"department:{department_id}",
        detail={"previous_user_id": previous, "user_id": user_id},
    )
    await session.flush()
    return dept

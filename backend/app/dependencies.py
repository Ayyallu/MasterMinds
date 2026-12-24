"""FastAPI dependencies: bearer auth, role policies, tenant-scope enforcement."""
from __future__ import annotations

import jwt
from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_session
from app.models import RoleName, User, UserStatus
from app.schemas import CurrentUser
from app.security import decode_access_token
from app.services import auth_service


MFA_SETUP_REQUIRED = (
    "Set up multi-factor authentication to continue. "
    "Super Admins must use an authenticator app."
)


PASSWORD_CHANGE_REQUIRED = "Your password was reset. Choose a new password to continue."


async def get_current_user_allow_mfa_setup(
    authorization: str | None = Header(default=None),
    session: AsyncSession = Depends(get_session),
) -> CurrentUser:
    """Resolve the caller without the MFA and new-password gates.

    Only for the few endpoints a Super Admin needs while enrolling: /auth/me,
    MFA setup/enable and password change. Everything else uses
    ``get_current_user``.
    """
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer token",
        )
    token = authorization.split(" ", 1)[1].strip()
    try:
        payload = decode_access_token(token)
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Token expired"
        )
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token"
        )

    user_id = int(payload["sub"])
    user = await session.get(User, user_id)
    if user is None or user.status != UserStatus.active.value:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Account not active"
        )

    # Tokens issued before an institution was disabled must stop working too.
    if await auth_service.institution_access_blocked(session, user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your institution's access has been disabled",
        )
    roles = await auth_service.get_user_roles(session, user_id)
    institution_ids = await auth_service.get_user_institution_ids(session, user_id)
    hod_department_ids = await auth_service.get_hod_department_ids(session, user_id, institution_ids)
    platform_roles, by_inst = await auth_service.get_roles_by_scope(session, user_id, institution_ids)
    hod_by_inst = await auth_service.departments_by_institution(session, hod_department_ids)
    active = set(institution_ids)
    return CurrentUser(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        is_super_admin=user.is_super_admin,
        roles=roles,
        institution_ids=institution_ids,
        hod_department_ids=hod_department_ids,
        roles_by_institution=by_inst,
        hod_by_institution=hod_by_inst,
        platform_roles=platform_roles,
        last_institution_id=(
            user.last_institution_id if user.last_institution_id in active else None
        ),
        language=user.language,
        mfa_enabled=user.mfa_enabled,
        mfa_setup_required=(
            user.is_super_admin
            and not user.mfa_enabled
            and get_settings().super_admin_mfa_required
        ),
        must_change_password=user.must_change_password,
    )


async def get_current_user(
    current: CurrentUser = Depends(get_current_user_allow_mfa_setup),
) -> CurrentUser:
    """The caller, refused until a Super Admin has enrolled in MFA and until
    a password reset by an administrator has been followed by a new one."""
    if current.must_change_password:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=PASSWORD_CHANGE_REQUIRED
        )
    if current.mfa_setup_required:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=MFA_SETUP_REQUIRED)
    return current


def scope_to_institution(current: CurrentUser, institution_id: int) -> CurrentUser:
    """US-49: the caller as seen inside one college. `roles` becomes the
    platform roles plus this college's roles and `hod_department_ids` only this
    college's departments, so a College Admin of one college who is Faculty
    (or a student) in another gets only Faculty (or student) rights there."""
    if current.is_super_admin:
        return current
    roles = sorted(set(current.platform_roles) | set(current.roles_by_institution.get(institution_id, [])))
    return current.model_copy(update={
        "roles": roles,
        "hod_department_ids": list(current.hod_by_institution.get(institution_id, [])),
    })


def require_roles(*required: RoleName):
    """Dependency factory: allow the request only if the user holds a role."""
    allowed = {r.value for r in required}

    async def _dep(current: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if current.is_super_admin or allowed.intersection(current.roles):
            return current
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role"
        )

    return _dep


def require_super_admin():
    async def _dep(current: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if not current.is_super_admin:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Super Admin required",
            )
        return current

    return _dep


def require_central_reviewer():
    """Platform Central Academic Reviewer (or Super Admin) for the global library."""

    async def _dep(current: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if current.is_super_admin:
            return current
        if RoleName.central_academic_reviewer.value not in current.roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Central Academic Reviewer required",
            )
        return current

    return _dep


def require_institution_admin():
    """Path dependency: caller must be Super Admin, or an Institution Admin
    scoped to the {institution_id} in the route."""

    async def _dep(
        institution_id: int, current: CurrentUser = Depends(get_current_user)
    ) -> CurrentUser:
        if current.is_super_admin:
            return current
        current = scope_to_institution(current, institution_id)
        if RoleName.institution_admin.value not in current.roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Institution Admin required",
            )
        enforce_tenant_scope(current, institution_id)
        return current

    return _dep


def require_exam_approver():
    """Super Admin, the college's Institution Admin, or a Head of Department
    (an active teacher of this college who heads a department). The HoD's
    department is checked against the exam in the service (US-33)."""

    async def _dep(
        institution_id: int, current: CurrentUser = Depends(get_current_user)
    ) -> CurrentUser:
        if current.is_super_admin:
            return current
        enforce_tenant_scope(current, institution_id)
        current = scope_to_institution(current, institution_id)
        if RoleName.institution_admin.value in current.roles or current.hod_department_ids:
            return current
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Institution Admin or Head of Department required",
        )

    return _dep


def require_institution_staff():
    """Path dependency: Super Admin, Institution Admin, or Teacher scoped to
    the {institution_id} in the route. Never a student (keeps answer keys safe)."""

    allowed = {RoleName.institution_admin.value, RoleName.teacher.value}

    async def _dep(
        institution_id: int, current: CurrentUser = Depends(get_current_user)
    ) -> CurrentUser:
        if current.is_super_admin:
            return current
        current = scope_to_institution(current, institution_id)
        if not allowed.intersection(current.roles):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Staff access required"
            )
        enforce_tenant_scope(current, institution_id)
        return current

    return _dep


def enforce_tenant_scope(current: CurrentUser, institution_id: int) -> None:
    """Server-side tenant guard. Never trust a browser-supplied institution id.

    Super Admin may cross tenants (an explicit privileged path); everyone else
    is restricted to their own institution memberships.
    """
    if current.is_super_admin:
        return
    if institution_id not in current.institution_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Outside your institution scope",
        )


def require_super_admin_allow_mfa_setup():
    """Super Admin check for the MFA enrolment endpoints themselves."""

    async def _dep(
        current: CurrentUser = Depends(get_current_user_allow_mfa_setup),
    ) -> CurrentUser:
        if not current.is_super_admin:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Super Admin required"
            )
        return current

    return _dep

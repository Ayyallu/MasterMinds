"""Institution-Admin academic administration + public provisioning endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_session
from app.dependencies import get_current_user, require_institution_admin
from app.models import (
    AcademicYear,
    ClassGroup,
    Course,
    Department,
    GradeLevel,
    Term,
)
from app.schemas import CurrentUser
from app.schemas_academic import (
    AcademicYearCreate,
    ClassGroupCreate,
    CourseCreate,
    DepartmentCreate,
    EnrollmentCreate,
    EnrollmentTransfer,
    GradeLevelCreate,
    InvitationAccept,
    InvitationJoin,
    InvitationCreate,
    MembershipApprove,
    RosterError,
    RosterRequest,
    RosterResult,
    StudentSelfRegister,
    TeacherAssignmentCreate,
    TermCreate,
)
from app.email import send_email, templates as email_templates
from app.models import Institution
from app.services import college_email_service as college_email
from app.services import academic_service, hod_service, roster_service
from app.services.auth_service import AuthError

settings = get_settings()

# --- Institution-scoped admin routes ---
router = APIRouter(prefix="/institutions/{institution_id}", tags=["academic"])


def _err(exc: AuthError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.message)


async def _create(session, factory_coro):
    try:
        obj = await factory_coro
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return {"id": obj.id}


@router.post("/academic-years", status_code=201)
async def add_academic_year(
    institution_id: int,
    payload: AcademicYearCreate,
    _: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    return await _create(
        session, academic_service.create_academic_year(session, institution_id, payload)
    )


@router.post("/terms", status_code=201)
async def add_term(
    institution_id: int,
    payload: TermCreate,
    _: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    return await _create(
        session, academic_service.create_term(session, institution_id, payload)
    )


@router.post("/grade-levels", status_code=201)
async def add_grade_level(
    institution_id: int,
    payload: GradeLevelCreate,
    _: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    return await _create(
        session, academic_service.create_grade_level(session, institution_id, payload)
    )


@router.post("/departments", status_code=201)
async def add_department(
    institution_id: int,
    payload: DepartmentCreate,
    _: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    return await _create(
        session, academic_service.create_department(session, institution_id, payload)
    )


@router.post("/courses", status_code=201)
async def add_course(
    institution_id: int,
    payload: CourseCreate,
    _: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    return await _create(
        session, academic_service.create_course(session, institution_id, payload)
    )


@router.post("/class-groups", status_code=201)
async def add_class_group(
    institution_id: int,
    payload: ClassGroupCreate,
    _: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    return await _create(
        session, academic_service.create_class_group(session, institution_id, payload)
    )


@router.post("/invitations", status_code=201)
async def create_invitation(
    institution_id: int,
    payload: InvitationCreate,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    try:
        inv, raw = await academic_service.create_invitation(
            session, institution_id, current.id, payload
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return await _deliver_invitation(session, institution_id, inv, raw)


async def _deliver_invitation(session: AsyncSession, institution_id: int, inv, raw: str) -> dict:
    result: dict = {"id": inv.id, "role": inv.role, "status": inv.status, "email": inv.email,
                    "expires_at": inv.expires_at.isoformat()}
    sent = False
    if inv.email:
        institution = await session.get(Institution, institution_id)
        sent = await send_email(
            email_templates.invitation(inv.email, raw, institution.name if institution else "Your institution", inv.role),
            kind="invitation", provider=await college_email.for_college(session, institution_id),
        )
    result["email_sent"] = sent
    # If it wasn't emailed, the one-time token is returned once to the inviting
    # admin so they can share the link themselves. Only its hash is stored.
    if not sent:
        result["invitation_token"] = raw
    return result


@router.get("/invitations")
async def list_invitations(
    institution_id: int,
    status_filter: str | None = Query(default=None, alias="status"),
    _: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    """US-22: invitations with their effective status (pending, accepted, revoked, expired)."""
    return await academic_service.list_invitations(session, institution_id, status_filter)


@router.post("/invitations/{invitation_id}/revoke")
async def revoke_invitation(
    institution_id: int,
    invitation_id: int,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    try:
        out, changed = await academic_service.revoke_invitation(session, institution_id, invitation_id, current.id)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return {**out, "changed": changed}


@router.post("/invitations/{invitation_id}/resend")
async def resend_invitation(
    institution_id: int,
    invitation_id: int,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    try:
        inv, raw = await academic_service.resend_invitation(session, institution_id, invitation_id, current.id)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return await _deliver_invitation(session, institution_id, inv, raw)


@router.post("/memberships/approve", status_code=200)
async def approve_membership(
    institution_id: int,
    payload: MembershipApprove,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    try:
        m = await academic_service.approve_membership(
            session, institution_id, current.id, payload.user_id
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return {"user_id": m.user_id, "status": m.status}


@router.post("/teacher-assignments", status_code=201)
async def assign_teacher(
    institution_id: int,
    payload: TeacherAssignmentCreate,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    try:
        obj = await academic_service.assign_teacher(
            session, institution_id, current.id, payload
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return {"id": obj.id}


@router.post("/enrollments", status_code=201)
async def enroll(
    institution_id: int,
    payload: EnrollmentCreate,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    try:
        obj = await academic_service.enroll_student(
            session, institution_id, current.id, payload
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return {"id": obj.id, "status": obj.status}


@router.post("/enrollments/transfer", status_code=201)
async def transfer(
    institution_id: int,
    payload: EnrollmentTransfer,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    try:
        obj = await academic_service.transfer_enrollment(
            session, institution_id, current.id, payload
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return {"id": obj.id, "status": obj.status}


@router.post("/roster/import", response_model=RosterResult)
async def roster_import(
    institution_id: int,
    payload: RosterRequest,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
) -> RosterResult:
    record = await roster_service.process_roster(
        session,
        institution_id=institution_id,
        actor_id=current.id,
        csv_text=payload.csv_text,
        class_group_code=payload.class_group_code,
        commit=payload.commit,
    )
    await session.commit()
    return RosterResult(
        import_id=record.id,
        status=record.status,
        total_rows=record.total_rows,
        valid_rows=record.valid_rows,
        error_rows=record.error_rows,
        errors=[RosterError(**e) for e in (record.errors or [])],
        committed=record.status == "committed",
    )


class HodIn(BaseModel):
    user_id: int | None = None


@router.put("/departments/{department_id}/hod")
async def set_department_hod(
    institution_id: int,
    department_id: int,
    payload: HodIn,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    """US-33: make a faculty member Head of this department (null removes)."""
    try:
        dept = await hod_service.set_hod(
            session, institution_id=institution_id, department_id=department_id,
            user_id=payload.user_id, actor_id=current.id,
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return academic_service.row_dict(dept)


# --- Generic list / edit / delete for the academic structure ---
def _register_crud(path: str, model, schema) -> None:
    @router.get(f"/{path}", name=f"list_{path}")
    async def _list(
        institution_id: int,
        _: CurrentUser = Depends(require_institution_admin()),
        session: AsyncSession = Depends(get_session),
    ):
        rows = await academic_service.list_rows(session, model, institution_id)
        return [academic_service.row_dict(r) for r in rows]

    async def _update(
        institution_id: int,
        obj_id: int,
        payload,
        _: CurrentUser = Depends(require_institution_admin()),
        session: AsyncSession = Depends(get_session),
    ):
        try:
            obj = await academic_service.update_row(
                session, model, institution_id, obj_id, payload.model_dump()
            )
        except AuthError as exc:
            raise _err(exc)
        await session.commit()
        return academic_service.row_dict(obj)

    # `from __future__ import annotations` can't resolve a closure variable,
    # so set the body type explicitly before registering the route.
    _update.__annotations__["payload"] = schema
    router.put(f"/{path}/{{obj_id}}", name=f"update_{path}")(_update)

    @router.delete(f"/{path}/{{obj_id}}", status_code=204, name=f"delete_{path}")
    async def _delete(
        institution_id: int,
        obj_id: int,
        _: CurrentUser = Depends(require_institution_admin()),
        session: AsyncSession = Depends(get_session),
    ):
        try:
            await academic_service.delete_row(session, model, institution_id, obj_id)
        except AuthError as exc:
            raise _err(exc)
        await session.commit()


for _path, _model, _schema in (
    ("academic-years", AcademicYear, AcademicYearCreate),
    ("terms", Term, TermCreate),
    ("grade-levels", GradeLevel, GradeLevelCreate),
    ("departments", Department, DepartmentCreate),
    ("courses", Course, CourseCreate),
    ("class-groups", ClassGroup, ClassGroupCreate),
):
    _register_crud(_path, _model, _schema)


# --- Public provisioning routes (no institution path / no auth) ---
public_router = APIRouter(tags=["provisioning"])


async def _public_write_limit(request: Request) -> None:
    from app import rate_limit
    from app.config import get_settings
    from app.net import client_ip

    await rate_limit.enforce(
        f"public-write|{client_ip(request)}", get_settings().public_write_max_per_hour, 3600,
        "Too many requests from this network; try again later.",
    )


@public_router.post("/invitations/accept", status_code=201)
async def accept_invitation(
    payload: InvitationAccept, request: Request, session: AsyncSession = Depends(get_session)
):
    await _public_write_limit(request)
    try:
        user = await academic_service.accept_invitation(session, payload)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return {"user_id": user.id}


@public_router.post("/invitations/accept-signed-in")
async def accept_invitation_signed_in(
    payload: InvitationJoin,
    request: Request,
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """A person with an account joins another college with it (one account, many colleges)."""
    await _public_write_limit(request)
    try:
        inv = await academic_service.accept_invitation_signed_in(session, payload.token, current)
    except AuthError as exc:
        raise _err(exc)
    institution = await session.get(Institution, inv.institution_id)
    result = {"institution_id": inv.institution_id, "college": institution.name, "role": inv.role}
    await session.commit()
    return result


@public_router.post("/students/self-register", status_code=201)
async def student_self_register(
    payload: StudentSelfRegister, request: Request, session: AsyncSession = Depends(get_session)
):
    await _public_write_limit(request)
    try:
        user = await academic_service.student_self_register(session, payload)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return {"user_id": user.id, "status": "pending_admin_approval"}

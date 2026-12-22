"""Super-Admin platform endpoints: institution onboarding."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_session
from app.dependencies import (
    enforce_tenant_scope,
    get_current_user,
    require_institution_admin,
    require_super_admin,
)
from app.models import InstitutionStatus
from app.schemas import CurrentUser
from app.schemas_academic import (
    InstitutionOut,
    RegistrationApprove,
    RegistrationCreate,
    RegistrationOut,
    RegistrationReject,
)
from app.schemas_institution import (
    CollegeLanguagesIn,
    InstitutionCreate,
    InstitutionProfileIn,
    InstitutionProfileOut,
)
from app.email import send_email, templates as email_templates
from app.services import admin_service
from app.services.auth_service import AuthError

router = APIRouter(tags=["platform"])
_settings = get_settings()


@router.post("/registrations", response_model=RegistrationOut, status_code=201)
async def submit_registration(
    payload: RegistrationCreate, request: Request, session: AsyncSession = Depends(get_session)
) -> RegistrationOut:
    """Public: an institution requests to join. Super Admin approval required."""
    from app import rate_limit
    from app.net import client_ip

    await rate_limit.enforce(
        f"public-write|{client_ip(request)}", _settings.public_write_max_per_hour, 3600,
        "Too many requests from this network; try again later.",
    )
    req = await admin_service.create_registration(
        session,
        institution_name=payload.institution_name,
        requested_code=payload.requested_code,
        contact_name=payload.contact_name,
        contact_email=payload.contact_email,
    )
    await session.commit()
    return RegistrationOut(
        id=req.id,
        institution_name=req.institution_name,
        requested_code=req.requested_code,
        contact_name=req.contact_name,
        contact_email=req.contact_email,
        status=req.status,
    )


@router.get("/admin/registrations", response_model=list[RegistrationOut])
async def list_registrations(
    status_filter: str | None = None,
    _: CurrentUser = Depends(require_super_admin()),
    session: AsyncSession = Depends(get_session),
) -> list[RegistrationOut]:
    rows = await admin_service.list_registrations(session, status_filter)
    return [
        RegistrationOut(
            id=r.id,
            institution_name=r.institution_name,
            requested_code=r.requested_code,
            contact_name=r.contact_name,
            contact_email=r.contact_email,
            status=r.status,
        )
        for r in rows
    ]


@router.post("/admin/registrations/{request_id}/approve")
async def approve_registration(
    request_id: int,
    payload: RegistrationApprove,
    current: CurrentUser = Depends(require_super_admin()),
    session: AsyncSession = Depends(get_session),
) -> dict:
    try:
        institution, temp_password, setup_token = await admin_service.approve_registration(
            session,
            request_id=request_id,
            approver_id=current.id,
            admin_email=payload.admin_email,
            admin_full_name=payload.admin_full_name,
            admin_password=payload.admin_password,
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    await session.commit()
    result: dict = {
        "institution": InstitutionOut(
            id=institution.id,
            name=institution.name,
            code=institution.code,
            status=institution.status,
        ).model_dump(),
        "admin_email": payload.admin_email,
    }
    await _deliver_first_admin(result, institution.name, temp_password, setup_token)
    return result


@router.post(
    "/admin/registrations/{request_id}/reject",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def reject_registration(
    request_id: int,
    payload: RegistrationReject,
    current: CurrentUser = Depends(require_super_admin()),
    session: AsyncSession = Depends(get_session),
):
    from fastapi import Response

    try:
        await admin_service.reject_registration(
            session,
            request_id=request_id,
            approver_id=current.id,
            reason=payload.reason,
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/admin/institutions/{institution_id}/disable")
async def disable_institution(
    institution_id: int,
    current: CurrentUser = Depends(require_super_admin()),
    session: AsyncSession = Depends(get_session),
) -> InstitutionOut:
    try:
        inst = await admin_service.set_institution_status(
            session,
            institution_id=institution_id,
            status=InstitutionStatus.disabled.value,
            actor_id=current.id,
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    await session.commit()
    return InstitutionOut(id=inst.id, name=inst.name, code=inst.code, status=inst.status)


@router.post("/admin/institutions/{institution_id}/enable")
async def enable_institution(
    institution_id: int,
    current: CurrentUser = Depends(require_super_admin()),
    session: AsyncSession = Depends(get_session),
) -> InstitutionOut:
    try:
        inst = await admin_service.set_institution_status(
            session,
            institution_id=institution_id,
            status=InstitutionStatus.active.value,
            actor_id=current.id,
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    await session.commit()
    return InstitutionOut(id=inst.id, name=inst.name, code=inst.code, status=inst.status)


# --- Institution profile: Super Admin management ---
@router.get("/admin/institutions", response_model=list[InstitutionProfileOut])
async def list_institutions(
    _: CurrentUser = Depends(require_super_admin()),
    session: AsyncSession = Depends(get_session),
) -> list[InstitutionProfileOut]:
    rows = await admin_service.list_institutions(session)
    return [InstitutionProfileOut.of(r) for r in rows]


async def _deliver_first_admin(
    result: dict, institution_name: str, temp_password: str | None, setup_token: str | None
) -> None:
    """Email the first admin a set-password link; fall back to the temp password.

    The temporary password is shown once to the Super Admin only when the
    email could not be sent (or email isn't configured). It is never logged
    or stored in plain text.
    """
    sent = False
    if setup_token:
        sent = await send_email(
            email_templates.first_admin_welcome(result["admin_email"], setup_token, institution_name),
            kind="first_admin_welcome",
        )
    result["admin_setup_email_sent"] = sent
    if temp_password and not sent:
        result["admin_temp_password"] = temp_password


@router.post("/admin/institutions", status_code=201)
async def create_institution(
    payload: InstitutionCreate,
    current: CurrentUser = Depends(require_super_admin()),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Super Admin creates an institution with its full profile + first admin."""
    try:
        institution, temp_password, setup_token = await admin_service.create_institution(
            session, actor_id=current.id, data=payload
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    await session.commit()
    result: dict = {
        "institution": InstitutionProfileOut.of(institution).model_dump(mode="json"),
        "admin_email": payload.admin_email,
    }
    await _deliver_first_admin(result, institution.name, temp_password, setup_token)
    return result


@router.put("/admin/institutions/{institution_id}", response_model=InstitutionProfileOut)
async def update_institution(
    institution_id: int,
    payload: InstitutionProfileIn,
    current: CurrentUser = Depends(require_super_admin()),
    session: AsyncSession = Depends(get_session),
) -> InstitutionProfileOut:
    try:
        inst = await admin_service.update_institution(
            session, institution_id=institution_id, actor_id=current.id, data=payload
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    await session.commit()
    return InstitutionProfileOut.of(inst)


# --- Institution profile: member view (admin / teacher / student) ---
@router.get("/institutions/{institution_id}/profile", response_model=InstitutionProfileOut)
async def get_institution_profile(
    institution_id: int,
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> InstitutionProfileOut:
    enforce_tenant_scope(current, institution_id)
    try:
        inst = await admin_service.get_institution(session, institution_id)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    return InstitutionProfileOut.of(inst)


@router.get("/institutions/{institution_id}/logo")
async def get_institution_logo(
    institution_id: int,
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    enforce_tenant_scope(current, institution_id)
    try:
        inst = await admin_service.get_institution(session, institution_id)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    if inst.logo_data is None:
        raise HTTPException(status_code=404, detail="No logo")
    return Response(
        content=inst.logo_data,
        media_type=inst.logo_content_type,
        headers={
            "Cache-Control": "private, max-age=300",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": "inline",
        },
    )


@router.put("/institutions/{institution_id}/languages", response_model=InstitutionProfileOut)
async def set_college_languages(
    institution_id: int,
    payload: CollegeLanguagesIn,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
) -> InstitutionProfileOut:
    """Owner decision 2026-12-22: the College Admin turns languages on and picks
    the college default; each user then chooses among the enabled ones."""
    from app.languages import clean_list
    from app.services.auth_service import record_audit

    try:
        enabled = clean_list(payload.enabled_languages)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    default = (payload.default_language or "").strip().lower()
    if not enabled:
        raise HTTPException(status_code=422, detail="Turn on at least one language")
    if default not in enabled:
        raise HTTPException(status_code=422, detail="The default language must be one of the languages turned on")
    try:
        inst = await admin_service.get_institution(session, institution_id)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    previous = {"enabled": list(inst.enabled_languages or ["en"]), "default": inst.default_language}
    if previous != {"enabled": enabled, "default": default}:
        inst.enabled_languages = enabled
        inst.default_language = default
        await record_audit(
            session, "college.languages_changed", actor_user_id=current.id,
            institution_id=institution_id, target=str(institution_id),
            detail={"previous": previous, "new": {"enabled": enabled, "default": default}},
        )
        await session.commit()
        await session.refresh(inst)
    return InstitutionProfileOut.of(inst)


@router.put("/institutions/{institution_id}/logo", response_model=InstitutionProfileOut)
async def upload_institution_logo(
    institution_id: int,
    file: UploadFile = File(...),
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
) -> InstitutionProfileOut:
    # Read at most one byte past the limit so oversized uploads are rejected
    # without buffering the whole file.
    content = await file.read(admin_service.LOGO_MAX_BYTES + 1)
    try:
        inst = await admin_service.set_logo(
            session,
            institution_id=institution_id,
            actor_id=current.id,
            content_type=file.content_type or "",
            content=content,
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    await session.commit()
    return InstitutionProfileOut.of(inst)


@router.delete("/institutions/{institution_id}/logo", status_code=204)
async def delete_institution_logo(
    institution_id: int,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
) -> Response:
    try:
        await admin_service.clear_logo(
            session, institution_id=institution_id, actor_id=current.id
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    await session.commit()
    return Response(status_code=204)

"""Course offerings and registrations (US-31). Admins manage; faculty see their own."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.dependencies import require_institution_admin, require_institution_staff
from app.models import RoleName
from app.net import client_ip
from app.schemas import CurrentUser
from app.schemas_academic import OfferingIn, OfferingUpdate, RegistrationAdd
from app.services import internal_marks_service, offering_service
from app.services.auth_service import AuthError, record_audit

router = APIRouter(prefix="/institutions/{institution_id}/offerings", tags=["offerings"])


def _err(exc: AuthError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.message)


def _is_admin(user: CurrentUser) -> bool:
    return user.is_super_admin or RoleName.institution_admin.value in user.roles


@router.get("")
async def list_offerings(
    institution_id: int,
    term_id: int | None = Query(default=None),
    course_id: int | None = Query(default=None),
    mine: bool = Query(default=False),
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    # Faculty only ever see offerings they teach; admins see all, or theirs with ?mine=true.
    faculty = None if (_is_admin(current) and not mine) else current.id
    return await offering_service.list_offerings(
        session, institution_id, faculty_user_id=faculty, term_id=term_id, course_id=course_id
    )


@router.post("", status_code=201)
async def create_offering(
    institution_id: int,
    payload: OfferingIn,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    try:
        off = await offering_service.create_offering(session, institution_id, payload, current.id)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return await offering_service.offering_dict(session, institution_id, off.id)


@router.get("/{offering_id}")
async def get_offering(
    institution_id: int,
    offering_id: int,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    try:
        await offering_service.can_view(session, institution_id, offering_id, current.id, _is_admin(current))
    except AuthError as exc:
        raise _err(exc)
    out = await offering_service.offering_dict(session, institution_id, offering_id)
    out["students"] = await offering_service.list_registrations(session, institution_id, offering_id)
    return out


@router.put("/{offering_id}")
async def update_offering(
    institution_id: int,
    offering_id: int,
    payload: OfferingUpdate,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    try:
        changes = await offering_service.update_offering(session, institution_id, offering_id, payload, current.id)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return {**await offering_service.offering_dict(session, institution_id, offering_id), **changes}


@router.delete("/{offering_id}", status_code=204)
async def delete_offering(
    institution_id: int,
    offering_id: int,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    try:
        await offering_service.delete_offering(session, institution_id, offering_id, current.id)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()


@router.get("/{offering_id}/eligible-students")
async def eligible_students(
    institution_id: int,
    offering_id: int,
    _: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    try:
        await offering_service.can_view(session, institution_id, offering_id, 0, True)
    except AuthError as exc:
        raise _err(exc)
    return await offering_service.eligible_students(session, institution_id, offering_id)


@router.post("/{offering_id}/registrations")
async def add_registrations(
    institution_id: int,
    offering_id: int,
    payload: RegistrationAdd,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    try:
        out = await offering_service.add_registrations(session, institution_id, offering_id, payload, current.id)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return out


@router.post("/{offering_id}/registrations/sync-sections")
async def sync_sections(
    institution_id: int,
    offering_id: int,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    try:
        out = await offering_service.sync_section_registrations(session, institution_id, offering_id, current.id)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return out


@router.delete("/{offering_id}/registrations/{student_user_id}", status_code=204)
async def drop_registration(
    institution_id: int,
    offering_id: int,
    student_user_id: int,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    try:
        await offering_service.drop_registration(session, institution_id, offering_id, student_user_id, current.id)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()


# --- US-35: internal assessment marks ---
@router.get("/{offering_id}/internal-marks")
async def internal_marks(
    institution_id: int,
    offering_id: int,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    try:
        sheet = await internal_marks_service.internal_marks(session, institution_id, offering_id, current)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    return sheet


@router.get("/{offering_id}/internal-marks.csv", response_class=PlainTextResponse)
async def internal_marks_csv(
    institution_id: int,
    offering_id: int,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    try:
        sheet = await internal_marks_service.internal_marks(session, institution_id, offering_id, current)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    code = "".join(ch for ch in (sheet["course_code"] or "course") if ch.isalnum() or ch in "-_") or "course"
    return PlainTextResponse(
        internal_marks_service.to_csv(sheet), media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="internal-marks-{code}-{offering_id}.csv"'},
    )


# --- US-107: printable internal marks sheet ---
@router.get("/{offering_id}/internal-marks/sheet")
async def internal_marks_sheet(
    institution_id: int,
    offering_id: int,
    request: Request,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    try:
        sheet = await internal_marks_service.mark_sheet(session, institution_id, offering_id, current)
    except AuthError as exc:
        raise _err(exc)
    await record_audit(
        session, "internal_marks.sheet_viewed", actor_user_id=current.id, institution_id=institution_id,
        target=f"offering:{offering_id}",
        detail={"offering_id": offering_id, "exam_ids": [e["exam_id"] for e in sheet["exams"]]},
        ip=client_ip(request),
    )
    await session.commit()
    return sheet

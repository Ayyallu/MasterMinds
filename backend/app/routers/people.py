"""Institution-Admin people screens: member lists, approvals, assignments, access links."""
from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.dependencies import require_institution_admin
from app.schemas import CurrentUser
from app.email import send_email, templates as email_templates
from app.models import Institution, User
from app.paging import PAGE_SIZE
from app.services import college_email_service as college_email
from app.services import people_service
from app.services.auth_service import AuthError

router = APIRouter(prefix="/institutions/{institution_id}", tags=["people"])

AdminDep = Annotated[CurrentUser, Depends(require_institution_admin())]
DbDep = Annotated[AsyncSession, Depends(get_session)]


class MemberRef(BaseModel):
    user_id: int


def _err(exc: AuthError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("/members")
async def list_members(
    institution_id: int,
    _: AdminDep,
    session: DbDep,
    role: list[Literal["student", "teacher", "institution_admin"]] | None = Query(None),
    member_status: Literal["pending", "active", "disabled"] | None = Query(None, alias="status"),
    q: str | None = Query(None, max_length=100),
    page: int | None = Query(None, ge=1, le=100_000),
    page_size: int = Query(PAGE_SIZE, ge=1),
) -> list[dict] | dict:
    """With ``page``: `{items, total, page, page_size, next_page}` (US-24);
    without it, for older apps, a list of the first 200."""
    return await people_service.list_members(
        session, institution_id, roles=role, status=member_status, q=q, page=page, page_size=page_size
    )


@router.post("/memberships/reject")
async def reject_membership(
    institution_id: int, payload: MemberRef, current: AdminDep, session: DbDep
) -> dict:
    try:
        m = await people_service.reject_membership(
            session, institution_id, current.id, payload.user_id
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return {"user_id": m.user_id, "status": m.status}


@router.post("/members/{user_id}/access-link", status_code=status.HTTP_201_CREATED)
async def issue_access_link(
    institution_id: int, user_id: int, current: AdminDep, session: DbDep
) -> dict:
    """Email the member a one-time set-password link, or return it to the admin.

    When email works and the member has an address, the link goes to them and
    the response omits the token. Otherwise (students without email, email not
    configured, delivery failure) the admin hands the link over in person.
    Only the token's hash is stored; it is never logged.
    """
    try:
        raw, expires_at = await people_service.issue_access_link(
            session, institution_id, current.id, user_id
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    user = await session.get(User, user_id)
    sent = False
    if user is not None and user.email:
        institution = await session.get(Institution, institution_id)
        sent = await send_email(
            email_templates.access_link(user.email, raw, institution.name if institution else "your institution"),
            kind="access_link", provider=await college_email.for_account(session, user.id),
        )
    result: dict = {"expires_at": expires_at.isoformat(), "email_sent": sent}
    if sent:
        result["sent_to"] = user.email
    else:
        result["token"] = raw
    return result


@router.get("/teacher-assignments")
async def list_teacher_assignments(
    institution_id: int, _: AdminDep, session: DbDep
) -> list[dict]:
    return await people_service.list_teacher_assignments(session, institution_id)


@router.delete(
    "/teacher-assignments/{assignment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def remove_teacher_assignment(
    institution_id: int, assignment_id: int, current: AdminDep, session: DbDep
) -> Response:
    try:
        await people_service.remove_teacher_assignment(
            session, institution_id, current.id, assignment_id
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

"""US-105: account deletion requests, for the person and for the College Admin."""
from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.dependencies import get_current_user, require_institution_admin
from app.email import send_email, templates as email_templates
from app.schemas import CurrentUser
from app.schemas_platform_users import AccountReasonIn
from app.services import college_email_service as college_email
from app.services import deletion_service
from app.services.auth_service import AuthError

router = APIRouter(tags=["account deletion"])

UserDep = Annotated[CurrentUser, Depends(get_current_user)]
AdminDep = Annotated[CurrentUser, Depends(require_institution_admin())]
DbDep = Annotated[AsyncSession, Depends(get_session)]


class DeletionAskIn(BaseModel):
    password: str = Field(min_length=1, max_length=1024)


class RecordsKeptIn(BaseModel):
    years: int | None = Field(ge=1, le=99)


def _err(exc: AuthError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("/auth/me/deletion")
async def my_requests(current: UserDep, session: DbDep) -> list[dict]:
    return await deletion_service.mine(session, current.id)


@router.post("/auth/me/deletion", status_code=status.HTTP_201_CREATED)
async def ask(payload: DeletionAskIn, current: UserDep, session: DbDep) -> list[dict]:
    try:
        await deletion_service.ask(session, current.id, payload.password)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return await deletion_service.mine(session, current.id)


@router.delete("/auth/me/deletion")
async def withdraw(current: UserDep, session: DbDep) -> list[dict]:
    await deletion_service.withdraw(session, current.id)
    await session.commit()
    return await deletion_service.mine(session, current.id)


@router.get("/institutions/{institution_id}/deletion-requests")
async def list_requests(
    institution_id: int, _: AdminDep, session: DbDep,
    request_status: Literal["open", "done", "declined", "withdrawn"] = Query("open", alias="status"),
) -> dict:
    return await deletion_service.list_requests(session, institution_id, request_status)


@router.put("/institutions/{institution_id}/deletion-requests/records-kept")
async def set_kept_years(institution_id: int, payload: RecordsKeptIn, current: AdminDep, session: DbDep) -> dict:
    await deletion_service.set_kept_years(session, institution_id, current.id, payload.years)
    await session.commit()
    return {"records_kept_years": payload.years}


@router.post("/institutions/{institution_id}/deletion-requests/{request_id}/complete")
async def complete(
    institution_id: int, request_id: int, current: AdminDep, session: DbDep, background: BackgroundTasks
) -> dict:
    try:
        erased, email, college = await deletion_service.complete(session, institution_id, current.id, request_id)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    if email:
        background.add_task(
            send_email, email_templates.deletion_decision(email, college, erased=erased), kind="deletion_decision",
            provider=await college_email.for_college(session, institution_id),
        )
    return {"id": request_id, "account_emptied": erased}


@router.post("/institutions/{institution_id}/deletion-requests/{request_id}/decline")
async def decline(
    institution_id: int, request_id: int, payload: AccountReasonIn, current: AdminDep, session: DbDep,
    background: BackgroundTasks,
) -> dict:
    try:
        email, college = await deletion_service.decline(
            session, institution_id, current.id, request_id, payload.reason
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    if email:
        background.add_task(
            send_email, email_templates.deletion_decision(email, college, reason=payload.reason),
            kind="deletion_decision", provider=await college_email.for_college(session, institution_id),
        )
    return {"id": request_id}

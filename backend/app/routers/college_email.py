"""US-138: a college's own mail server. College Admins only; the password is
never returned."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app import rate_limit
from app.db import get_session
from app.dependencies import require_institution_admin
from app.schemas import CurrentUser
from app.services import college_email_service as service
from app.services.auth_service import AuthError

router = APIRouter(prefix="/institutions/{institution_id}/email-settings", tags=["college-email"])

DbDep = Annotated[AsyncSession, Depends(get_session)]
AdminDep = Annotated[CurrentUser, Depends(require_institution_admin())]


class MailServerIn(BaseModel):
    sender_name: str = Field(min_length=1, max_length=100)
    sender_email: EmailStr
    host: str = Field(max_length=253)
    port: int
    username: str = Field(min_length=1, max_length=254)
    password: str = Field(default="", repr=False)  # empty keeps the saved one; length: service

    @field_validator("sender_name", "username")
    @classmethod
    def _one_line(cls, value: str) -> str:
        value = value.strip()
        if not value or not value.isprintable():
            raise ValueError("Enter one line of text")
        return value


async def _run(session: AsyncSession, call):
    try:
        result = await call
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    await session.commit()
    return result


@router.get("")
async def read(institution_id: int, _: AdminDep, session: DbDep) -> dict:
    return await _run(session, service.read(session, institution_id))


@router.put("")
async def save(institution_id: int, payload: MailServerIn, current: AdminDep, session: DbDep) -> dict:
    return await _run(session, service.save(session, institution_id, current.id, **payload.model_dump()))


@router.post("/test")
async def test(institution_id: int, current: AdminDep, session: DbDep) -> dict:
    await rate_limit.enforce(f"mail-test:{institution_id}", 20, 3600, "Too many test emails. Try again later.")
    return await _run(session, service.test(session, institution_id, current.id))


@router.delete("", status_code=204)
async def remove(institution_id: int, current: AdminDep, session: DbDep) -> Response:
    await _run(session, service.remove(session, institution_id, current.id))
    return Response(status_code=204)

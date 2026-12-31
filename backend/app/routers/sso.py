"""US-53: signing in with the college's Google or Microsoft account."""
from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app import rate_limit
from app.config import get_settings
from app.db import get_session
from app.dependencies import require_institution_admin
from app.net import client_ip
from app.routers.auth import _token_response
from app.schemas import CurrentUser, TokenResponse
from app.services import auth_service, sso_service
from app.services.auth_service import AuthError

router = APIRouter(tags=["sso"])

DbDep = Annotated[AsyncSession, Depends(get_session)]
AdminDep = Annotated[CurrentUser, Depends(require_institution_admin())]
ProviderName = Literal["google", "microsoft"]


class StartIn(BaseModel):
    provider: ProviderName


class FinishIn(BaseModel):
    code: str = Field(min_length=1, max_length=4096)
    state: str = Field(min_length=1, max_length=200)
    ticket: str = Field(min_length=1, max_length=4096)


class SecondFactorIn(BaseModel):
    ticket: str = Field(min_length=1, max_length=4096)
    totp_code: str | None = Field(default=None, max_length=10)
    recovery_code: str | None = Field(default=None, max_length=64)


class SsoResult(TokenResponse):
    access_token: str | None = None
    # Set instead of the tokens: ask for the authenticator code next.
    mfa_ticket: str | None = None


class SettingsIn(BaseModel):
    domains: list[str] = Field(max_length=20)
    tenant_id: str | None = Field(default=None, max_length=64)


def _err(exc: AuthError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.message)


async def _limit(request: Request) -> str:
    ip = client_ip(request)
    await rate_limit.enforce(
        f"login-ip|{ip}", get_settings().login_ip_max_per_minute, 60,
        "Too many login attempts; try again later.",
    )
    return ip


@router.get("/public/sso")
async def offered(session: DbDep, college: str = "") -> dict:
    """The buttons on the sign-in page."""
    inst = await auth_service.find_institution_by_code(session, college) if college.strip() else None
    if college.strip() and inst is None:
        return {"providers": []}
    return {"providers": await sso_service.offered(session, inst.id if inst else None)}


@router.post("/auth/sso/start")
async def start(payload: StartIn, request: Request) -> dict:
    await _limit(request)
    try:
        return sso_service.start(payload.provider)
    except AuthError as exc:
        raise _err(exc)


async def _signed_in(request: Request, response: Response, session: AsyncSession, user, provider: str, ip: str):
    access, refresh = await auth_service.issue_tokens(session, user)
    await auth_service.record_audit(
        session, "auth.login_success", actor_user_id=user.id, ip=ip, detail={"method": provider})
    await session.commit()
    return SsoResult(**_token_response(request, response, access, refresh).model_dump(
        include={"access_token", "refresh_token"}))


async def _refused(session: AsyncSession, exc: AuthError, ip: str) -> HTTPException:
    await session.rollback()
    await auth_service.record_audit(session, "auth.login_failed", ip=ip, detail={"method": "sso"})
    await session.commit()
    return _err(exc)


@router.post("/auth/sso/finish", response_model=SsoResult)
async def finish(payload: FinishIn, request: Request, response: Response, session: DbDep) -> SsoResult:
    ip = await _limit(request)
    try:
        user, provider = await sso_service.finish(
            session, code=payload.code, state=payload.state, ticket=payload.ticket)
    except AuthError as exc:
        raise await _refused(session, exc, ip)
    if user.mfa_enabled:
        ticket = sso_service.second_factor_ticket(user, provider)
        await session.commit()
        return SsoResult(mfa_ticket=ticket)
    return await _signed_in(request, response, session, user, provider, ip)


@router.post("/auth/sso/second-factor", response_model=SsoResult)
async def second_factor(
    payload: SecondFactorIn, request: Request, response: Response, session: DbDep
) -> SsoResult:
    ip = await _limit(request)
    try:
        user, provider = await sso_service.second_factor(
            session, payload.ticket, totp_code=payload.totp_code, recovery_code=payload.recovery_code)
    except AuthError as exc:
        raise await _refused(session, exc, ip)
    return await _signed_in(request, response, session, user, provider, ip)


@router.get("/institutions/{institution_id}/sso")
async def get_settings_(institution_id: int, _: AdminDep, session: DbDep) -> dict:
    return await sso_service.settings_out(session, institution_id)


@router.put("/institutions/{institution_id}/sso/{provider}")
async def put_settings(
    institution_id: int, provider: ProviderName, payload: SettingsIn, current: AdminDep, session: DbDep
) -> dict:
    try:
        await sso_service.save_settings(
            session, institution_id, current.id, provider, payload.domains, payload.tenant_id)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return await sso_service.settings_out(session, institution_id)

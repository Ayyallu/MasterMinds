"""US-130 and US-131: certificates of skill tests."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app import rate_limit
from app.db import get_session
from app.dependencies import get_current_user, require_institution_admin, require_institution_staff
from app.net import client_ip
from app.routers.scoring import _teacher_report_scope
from app.schemas import CurrentUser
from app.schemas_exams import RejectIn
from app.services import certificate_service
from app.services.auth_service import AuthError

router = APIRouter(tags=["certificates"])

CHECKS_PER_MINUTE = 30  # per address


def _err(exc: AuthError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("/public/certificates/{number}")
async def check_certificate(
    number: str, request: Request, response: Response, session: AsyncSession = Depends(get_session),
) -> dict:
    """Without an account. Says nothing but what the certificate itself says."""
    await rate_limit.enforce(
        f"certificate-check|{client_ip(request)}", CHECKS_PER_MINUTE, 60, "Too many checks; try again in a minute.")
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Robots-Tag"] = "noindex"
    try:
        return await certificate_service.check(session, number)
    except AuthError as exc:
        raise _err(exc)


@router.get("/student/certificates")
async def my_certificates(
    institution_id: int = Query(...),
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    try:
        return {"certificates": await certificate_service.mine(session, current, institution_id)}
    except AuthError as exc:
        raise _err(exc)


@router.get("/institutions/{institution_id}/exams/{exam_id}/certificates")
async def exam_certificates(
    institution_id: int,
    exam_id: int,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
) -> dict:
    try:
        await _teacher_report_scope(session, current, institution_id, exam_id)
    except AuthError as exc:
        raise _err(exc)
    return {"certificates": await certificate_service.of_exam(session, institution_id, exam_id)}


@router.post("/institutions/{institution_id}/certificates/{certificate_id}/withdraw", status_code=204)
async def withdraw_certificate(
    institution_id: int,
    certificate_id: int,
    payload: RejectIn,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
) -> None:
    try:
        await certificate_service.withdraw(
            session, institution_id, certificate_id, actor_id=current.id, reason=payload.reason)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()

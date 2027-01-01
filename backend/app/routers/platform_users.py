"""US-44: Super Admin creates staff or students in any college."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.dependencies import require_super_admin
from app.email import send_email, templates as email_templates
from app.schemas import CurrentUser
from app.schemas_platform_users import CollegeImportIn, CollegeUserIn
from app.services import college_email_service as college_email
from app.services import platform_import_service, platform_user_service
from app.services.auth_service import AuthError

router = APIRouter(prefix="/admin/institutions/{institution_id}", tags=["platform-users"])

SuperDep = Annotated[CurrentUser, Depends(require_super_admin())]
DbDep = Annotated[AsyncSession, Depends(get_session)]


@router.get("/user-options")
async def user_options(institution_id: int, _: SuperDep, session: DbDep) -> dict:
    try:
        return await platform_user_service.user_options(session, institution_id)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.post("/users", status_code=status.HTTP_201_CREATED)
async def create_user(
    institution_id: int, payload: CollegeUserIn, current: SuperDep, session: DbDep
) -> dict:
    """Create the account and email a set-password link, or return it once.

    The raw token is returned only when it was not emailed (no address, email
    off, or delivery failed). Only its hash is stored.
    """
    try:
        user, inst, raw, expires_at = await platform_user_service.create_college_user(
            session, institution_id=institution_id, actor_id=current.id, data=payload
        )
        await session.commit()
    except AuthError as exc:
        await session.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    except IntegrityError:
        # A parallel request took the same email or roll number.
        await session.rollback()
        raise HTTPException(status_code=409, detail="This roll number or email is already in use")
    sent = False
    if user.email:
        sent = await send_email(email_templates.account_created(user.email, raw, inst.name),
                                kind="account_created", provider=await college_email.for_account(session, user.id))
    result: dict = {
        "user_id": user.id,
        "full_name": user.full_name,
        "institution_code": inst.code,
        "roll_number": payload.roll_number if "student" in payload.roles else None,
        "expires_at": expires_at.isoformat(),
        "email_sent": sent,
    }
    if sent:
        result["sent_to"] = user.email
    else:
        result["token"] = raw
    return result


@router.post("/import")
async def import_users(
    institution_id: int, payload: CollegeImportIn, current: SuperDep, session: DbDep
) -> dict:
    """Preview (commit=false) or run a CSV import of students or staff.

    New staff accounts get a set-password email after the import is saved;
    tokens are never returned in bulk. Those not emailed can use Forgot
    password or a People access link.
    """
    try:
        inst, report, new_accounts = await platform_import_service.run_import(
            session, institution_id=institution_id, actor_id=current.id, kind=payload.kind,
            csv_text=payload.csv_text, commit=payload.commit,
        )
        await session.commit()
    except AuthError as exc:
        await session.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Another import changed these accounts at the same time; run it again")
    # All of them are new, so they belong to this college only.
    sent = await college_email.send_all(
        [email_templates.account_created(email, raw, inst.name) for email, raw in new_accounts],
        kind="account_created", provider=await college_email.for_college(session, institution_id),
    )
    report["kind"] = payload.kind
    report["emails_sent"] = sent
    report["emails_not_sent"] = len(new_accounts) - sent
    return report

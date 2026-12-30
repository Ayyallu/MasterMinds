"""US-116 to US-118 and US-121: suggestions about MasterMinds."""
from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.dependencies import require_institution_staff, require_super_admin
from app.schemas import CurrentUser
from app.schemas_suggestions import Area, Kind, Status, SuggestionAnswerIn, SuggestionIn, SuggestionShareIn, VoteIn
from app.services import suggestion_service as svc
from app.services.auth_service import AuthError

router = APIRouter(tags=["suggestions"])

StaffDep = Annotated[CurrentUser, Depends(require_institution_staff())]
SuperDep = Annotated[CurrentUser, Depends(require_super_admin())]
DbDep = Annotated[AsyncSession, Depends(get_session)]
COLLEGE = "/institutions/{institution_id}/suggestions"
PLATFORM = "/admin/suggestions"


async def _do(session: AsyncSession, step):
    """Run one change and commit it, or refuse with its message."""
    try:
        out = await step
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    await session.commit()
    return out


@router.get(COLLEGE)
async def list_suggestions(institution_id: int, current: StaffDep, session: DbDep) -> list[dict]:
    return await svc.of_college(session, current, institution_id)


@router.post(COLLEGE, status_code=201)
async def send_suggestion(institution_id: int, payload: SuggestionIn, current: StaffDep, session: DbDep) -> dict:
    return await _do(session, svc.send(session, current, institution_id, payload))


@router.get(COLLEGE + "/shared")
async def shared_suggestions(institution_id: int, current: StaffDep, session: DbDep) -> list[dict]:
    return await svc.shared(session, current)


@router.put(COLLEGE + "/shared/{suggestion_id}/vote")
async def vote(
    institution_id: int, suggestion_id: int, payload: VoteIn, current: StaffDep, session: DbDep
) -> dict:
    return await _do(session, svc.vote(session, current, institution_id, suggestion_id, payload.voted))


@router.delete(COLLEGE + "/{suggestion_id}", status_code=204)
async def withdraw_suggestion(institution_id: int, suggestion_id: int, current: StaffDep, session: DbDep) -> None:
    await _do(session, svc.withdraw(session, current, institution_id, suggestion_id))


@router.get(PLATFORM)
async def all_suggestions(
    _: SuperDep,
    session: DbDep,
    status: Status | None = None,
    kind: Kind | None = None,
    area: Area | None = None,
    institution_id: int | None = None,
    q: str | None = Query(default=None, max_length=100),
    sort: Literal["newest", "votes"] = "newest",
    page: int = Query(default=1, ge=1, le=10_000),
) -> dict:
    """Sorted by votes, only shared ones are listed."""
    return await svc.search(session, status=status, kind=kind, area=area, institution_id=institution_id, q=q,
                            by_votes=sort == "votes", page=page)


@router.put(PLATFORM + "/{suggestion_id}")
async def answer_suggestion(
    suggestion_id: int, payload: SuggestionAnswerIn, current: SuperDep, session: DbDep
) -> dict:
    return await _do(session, svc.answer(session, current, suggestion_id, payload))


@router.put(PLATFORM + "/{suggestion_id}/share")
async def share_suggestion(suggestion_id: int, payload: SuggestionShareIn, current: SuperDep, session: DbDep) -> dict:
    return await _do(session, svc.share(session, current, suggestion_id, payload))


@router.delete(PLATFORM + "/{suggestion_id}/share")
async def unshare_suggestion(suggestion_id: int, current: SuperDep, session: DbDep) -> dict:
    return await _do(session, svc.unshare(session, current, suggestion_id))


@router.delete(PLATFORM + "/{suggestion_id}", status_code=204)
async def delete_suggestion(suggestion_id: int, current: SuperDep, session: DbDep) -> None:
    await _do(session, svc.remove(session, current, suggestion_id))

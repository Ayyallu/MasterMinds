"""Cross-institution reuse: share to / match / adopt from the global library."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.dependencies import require_institution_admin, require_institution_staff
from app.schemas import CurrentUser
from app.schemas_questions import (
    AdoptRequest,
    LibraryMatchRequest,
    ShareToGlobalRequest,
)
from app.services import library_service, question_service
from app.services.auth_service import AuthError

router = APIRouter(prefix="/institutions/{institution_id}", tags=["global-library"])


def _err(exc: AuthError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.message)


async def _serialize_all(session: AsyncSession, versions) -> list[dict]:
    out = []
    for v in versions:
        opts = await question_service.load_options(session, v.id)
        out.append(question_service.serialize(v, opts, include_keys=True))
    return out


@router.post("/versions/{version_id}/share-global", status_code=201)
async def share_to_global(
    institution_id: int,
    version_id: int,
    payload: ShareToGlobalRequest | None = None,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    """Opt-in contribution of an approved AI-generated question. The global
    copy is anonymous and waits for Central Academic Reviewer approval."""
    try:
        gv = await library_service.share_to_global(
            session, institution_id, version_id, current.id, payload
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return {"global_version_id": gv.id, "status": gv.status}


@router.post("/library/matches")
async def library_matches(
    institution_id: int,
    payload: LibraryMatchRequest,
    _: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    """Library-first check before AI generation: how many approved shared
    questions already match, and how many still need generating."""
    available, already = await library_service.find_matches(
        session, institution_id, payload
    )
    shown = available[: payload.count]
    return {
        "available": len(available),
        "already_adopted": already,
        "ai_needed": max(0, payload.count - len(available)),
        "questions": await _serialize_all(session, shown),
    }


@router.post("/library/adopt")
async def adopt(
    institution_id: int,
    payload: AdoptRequest,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    try:
        result = await library_service.adopt(
            session, institution_id, current.id, payload.version_ids, payload.topic_id,
            payload.course_id,
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return result


@router.get("/library/adopted")
async def list_adopted(
    institution_id: int,
    _: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    rows = await library_service.list_adopted(session, institution_id)
    out = await _serialize_all(session, [v for v, _ in rows])
    for item, (_, course_id) in zip(out, rows):
        item["course_id"] = course_id
    return out


@router.delete("/library/adopted/{version_id}", status_code=204)
async def unadopt(
    institution_id: int,
    version_id: int,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    try:
        await library_service.unadopt(session, institution_id, current.id, version_id)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()


@router.get("/library/stats")
async def library_stats(
    institution_id: int,
    _: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    return await library_service.stats(session, institution_id)

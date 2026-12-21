"""US-42: Course Outcomes of a catalogue course."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.dependencies import require_institution_staff
from app.schemas import CurrentUser
from app.schemas_questions import OutcomeIn
from app.services import outcome_service
from app.services.auth_service import AuthError

router = APIRouter(
    prefix="/institutions/{institution_id}/courses/{course_id}/outcomes",
    tags=["course-outcomes"],
)


def _err(exc: AuthError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("")
async def list_outcomes(
    institution_id: int,
    course_id: int,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    try:
        course = await outcome_service.course_of(session, institution_id, course_id)
    except AuthError as exc:
        raise _err(exc)
    rows = await outcome_service.list_outcomes(session, institution_id, course_id)
    used = await outcome_service.usage_counts(session, [o.id for o in rows])
    return {
        "course_id": course.id,
        "course_code": course.code,
        "course_name": course.name,
        "can_manage": await outcome_service.can_manage(session, current, institution_id, course),
        "outcomes": [outcome_service.outcome_out(o, used.get(o.id, 0)) for o in rows],
    }


@router.post("", status_code=201)
async def create_outcome(
    institution_id: int,
    course_id: int,
    payload: OutcomeIn,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    try:
        o = await outcome_service.create_outcome(
            session, current, institution_id, course_id, payload.code, payload.description
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return outcome_service.outcome_out(o)


@router.put("/{outcome_id}")
async def update_outcome(
    institution_id: int,
    course_id: int,
    outcome_id: int,
    payload: OutcomeIn,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    try:
        o = await outcome_service.update_outcome(
            session, current, institution_id, course_id, outcome_id,
            payload.code, payload.description,
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    used = await outcome_service.usage_counts(session, [o.id])
    return outcome_service.outcome_out(o, used.get(o.id, 0))


@router.delete("/{outcome_id}", status_code=204)
async def delete_outcome(
    institution_id: int,
    course_id: int,
    outcome_id: int,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    try:
        await outcome_service.delete_outcome(
            session, current, institution_id, course_id, outcome_id
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return Response(status_code=204)

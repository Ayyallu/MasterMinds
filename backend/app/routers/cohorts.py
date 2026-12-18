"""Batches, sections, students and promotion (US-30)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.dependencies import require_institution_admin, require_institution_staff
from app.schemas import CurrentUser
from app.schemas_academic import BatchIn, BatchPromote, BatchUpdate, SectionIn, StudentImportRequest
from app.services import cohort_service
from app.services.auth_service import AuthError

router = APIRouter(prefix="/institutions/{institution_id}", tags=["cohorts"])


def _err(exc: AuthError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("/batches")
async def list_batches(
    institution_id: int,
    programme_id: int | None = Query(default=None),
    _: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    return await cohort_service.list_batches(session, institution_id, programme_id)


@router.post("/batches", status_code=201)
async def create_batch(
    institution_id: int,
    payload: BatchIn,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    try:
        batch = await cohort_service.create_batch(session, institution_id, payload, current.id)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return await cohort_service.batch_dict(session, institution_id, batch.id)


@router.put("/batches/{batch_id}")
async def update_batch(
    institution_id: int,
    batch_id: int,
    payload: BatchUpdate,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    try:
        await cohort_service.update_batch(session, institution_id, batch_id, payload, current.id)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return await cohort_service.batch_dict(session, institution_id, batch_id)


@router.delete("/batches/{batch_id}", status_code=204)
async def delete_batch(
    institution_id: int,
    batch_id: int,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    try:
        await cohort_service.delete_batch(session, institution_id, batch_id, current.id)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()


@router.post("/batches/{batch_id}/promote")
async def promote_batch(
    institution_id: int,
    batch_id: int,
    payload: BatchPromote,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    try:
        out = await cohort_service.promote_batch(session, institution_id, batch_id, payload, current.id)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return out


@router.post("/batches/{batch_id}/sections", status_code=201)
async def add_section(
    institution_id: int,
    batch_id: int,
    payload: SectionIn,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    try:
        sec = await cohort_service.add_section(session, institution_id, batch_id, payload, current.id)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return {"id": sec.id, "name": sec.name, "batch_id": sec.batch_id}


@router.put("/batches/{batch_id}/sections/{section_id}")
async def rename_section(
    institution_id: int,
    batch_id: int,
    section_id: int,
    payload: SectionIn,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    try:
        sec = await cohort_service.rename_section(session, institution_id, batch_id, section_id, payload, current.id)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return {"id": sec.id, "name": sec.name, "batch_id": sec.batch_id}


@router.delete("/batches/{batch_id}/sections/{section_id}", status_code=204)
async def delete_section(
    institution_id: int,
    batch_id: int,
    section_id: int,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    try:
        await cohort_service.delete_section(session, institution_id, batch_id, section_id, current.id)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()


@router.get("/students")
async def list_students(
    institution_id: int,
    programme_id: int | None = None,
    batch_id: int | None = None,
    section_id: int | None = None,
    semester: int | None = Query(default=None, ge=1, le=12),
    q: str | None = Query(default=None, max_length=100),
    page: int = Query(default=1, ge=1),
    _: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    return await cohort_service.list_students(
        session, institution_id, programme_id=programme_id, batch_id=batch_id,
        section_id=section_id, semester=semester, q=q, page=page,
    )


@router.post("/students/import")
async def import_students(
    institution_id: int,
    payload: StudentImportRequest,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    out = await cohort_service.import_students(
        session, institution_id=institution_id, actor_id=current.id,
        csv_text=payload.csv_text, commit=payload.commit,
    )
    await session.commit()
    return out

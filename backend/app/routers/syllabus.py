"""US-43: syllabus documents of a catalogue course, for grounded AI generation."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import Response as RawResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_session
from app.dependencies import require_institution_staff
from app.schemas import CurrentUser
from app.services import chat_switch, outcome_service, syllabus_service
from app.services.auth_service import AuthError


class ReadingIn(BaseModel):
    readable: bool
    no_exam_questions: bool = False


class SharingIn(BaseModel):
    shared: bool
    # The person sharing confirms the file has no exam questions or answers.
    no_exam_questions: bool = False


router = APIRouter(
    prefix="/institutions/{institution_id}/courses/{course_id}/syllabus",
    tags=["syllabus"],
)


def _err(exc: AuthError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.message)


def file_response(doc, data: bytes) -> RawResponse:
    safe = doc.filename.encode("ascii", "replace").decode().replace('"', "_")
    return RawResponse(
        content=data,
        media_type=doc.content_type,
        headers={"Content-Disposition": f'attachment; filename="{safe}"', "Cache-Control": "private, no-store"},
    )


async def _doc_of_course(session, institution_id: int, course_id: int, document_id: int):
    doc = await syllabus_service.get_syllabus(session, institution_id, document_id)
    if doc.course_id != course_id:
        raise AuthError(syllabus_service.NOT_FOUND_MSG, 404)
    return doc


@router.get("")
async def list_syllabi(
    institution_id: int,
    course_id: int,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    try:
        course = await outcome_service.course_of(session, institution_id, course_id)
        docs = await syllabus_service.list_syllabi(session, institution_id, course_id)
    except AuthError as exc:
        raise _err(exc)
    return {
        "course_id": course.id,
        "course_code": course.code,
        "course_name": course.name,
        "can_manage": await outcome_service.can_manage(session, current, institution_id, course),
        "max_chars": get_settings().ai_source_max_chars,
        "max_bytes": get_settings().upload_max_bytes,
        "documents": docs,
    }


@router.post("", status_code=201)
async def upload_syllabus(
    institution_id: int,
    course_id: int,
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    chapter_no: int | None = Form(default=None),
    rights_confirmed: bool = Form(default=False),
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    limit = get_settings().upload_max_bytes
    content = await file.read(limit + 1)
    try:
        doc, sections = await syllabus_service.upload_syllabus(
            session, current, institution_id, course_id,
            filename=file.filename or "syllabus", content=content, title=title,
            chapter_no=chapter_no, rights_confirmed=rights_confirmed,
        )
    except AuthError as exc:
        await session.rollback()
        raise _err(exc)
    await session.commit()
    return syllabus_service.document_out(doc, sections)


@router.put("/{document_id}/file")
async def replace_file(
    institution_id: int,
    course_id: int,
    document_id: int,
    file: UploadFile = File(...),
    rights_confirmed: bool = Form(default=False),
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    """US-134: a new scan for a chapter of the textbook."""
    content = await file.read(get_settings().upload_max_bytes + 1)
    try:
        await _doc_of_course(session, institution_id, course_id, document_id)
        doc, sections, old_key = await syllabus_service.replace_file(
            session, current, institution_id, document_id,
            filename=file.filename or "chapter", content=content, rights_confirmed=rights_confirmed,
        )
    except AuthError as exc:
        await session.rollback()
        raise _err(exc)
    await session.commit()
    await syllabus_service.remove_file(old_key)
    used = await syllabus_service.question_counts(session, [doc.id])
    return syllabus_service.document_out(doc, sections, used.get(doc.id, 0))


@router.get("/{document_id}/sections/{section_id}")
async def get_section(
    institution_id: int,
    course_id: int,
    document_id: int,
    section_id: int,
    _: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    try:
        await _doc_of_course(session, institution_id, course_id, document_id)
        sec = await syllabus_service.get_section(session, institution_id, document_id, section_id)
    except AuthError as exc:
        raise _err(exc)
    return {"id": sec.id, "label": sec.label, "page_from": sec.page_from, "page_to": sec.page_to,
            "char_count": sec.char_count, "text": sec.text}


@router.get("/{document_id}/download")
async def download_syllabus(
    institution_id: int,
    course_id: int,
    document_id: int,
    _: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    try:
        doc = await _doc_of_course(session, institution_id, course_id, document_id)
        data = await syllabus_service.read_file(doc)
    except AuthError as exc:
        raise _err(exc)
    return file_response(doc, data)


@router.put("/{document_id}/reading")
async def set_reading(
    institution_id: int,
    course_id: int,
    document_id: int,
    payload: ReadingIn,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    """US-126: the same people as upload; also in colleges without the chatbot."""
    try:
        await _doc_of_course(session, institution_id, course_id, document_id)
        doc = await syllabus_service.set_readable(
            session, current, institution_id, document_id,
            readable=payload.readable, no_exam_questions=payload.no_exam_questions,
        )
    except AuthError as exc:
        await session.rollback()
        raise _err(exc)
    await session.commit()
    return {"id": doc.id, "readable_by_students": doc.readable_by_students}


@router.put("/{document_id}/sharing")
async def set_sharing(
    institution_id: int,
    course_id: int,
    document_id: int,
    payload: SharingIn,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    """US-61: College Admin, the course's HoD or its faculty."""
    try:
        await chat_switch.require(session, institution_id)
        await _doc_of_course(session, institution_id, course_id, document_id)
        doc = await syllabus_service.set_shared(
            session, current, institution_id, document_id,
            shared=payload.shared, no_exam_questions=payload.no_exam_questions,
        )
    except AuthError as exc:
        await session.rollback()
        raise _err(exc)
    await session.commit()
    return {"id": doc.id, "shared_with_students": doc.shared_with_students}


@router.delete("/{document_id}", status_code=204)
async def delete_syllabus(
    institution_id: int,
    course_id: int,
    document_id: int,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    try:
        await _doc_of_course(session, institution_id, course_id, document_id)
        key = await syllabus_service.delete_syllabus(session, current, institution_id, document_id)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    await syllabus_service.remove_file(key)
    return Response(status_code=204)

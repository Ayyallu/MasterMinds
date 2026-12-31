"""Phase 4 endpoints: syllabus, question bank, private document uploads."""
from __future__ import annotations

import asyncio

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    UploadFile,
)
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_session
from app.dependencies import (
    require_exam_approver,
    require_institution_admin,
    require_institution_staff,
)
from app.models import Course, GradeLevel, LearningObjective, RoleName, SyllabusTopic, Term
from app.schemas import CurrentUser
from app.schemas_exams import ReviewIn
from app.schemas_questions import (
    ObjectiveCreate,
    PracticeUpdate,
    QuestionCreate,
    QuestionSearch,
    TagsUpdate,
    TopicCreate,
    SetCourse,
    VersionIds,
)
from app.services import (
    document_service, outcome_service, question_import_service, question_service, syllabus_service,
    tenant_refs,
)
from app.services.auth_service import AuthError

router = APIRouter(prefix="/institutions/{institution_id}", tags=["questions"])


def _err(exc: AuthError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.message)


# --- Syllabus structure ---
@router.post("/topics", status_code=201)
async def add_topic(
    institution_id: int,
    payload: TopicCreate,
    _: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    try:
        await tenant_refs.check_same_college(session, institution_id, [
            (Course, payload.course_id), (GradeLevel, payload.grade_level_id),
            (Term, payload.term_id), (SyllabusTopic, payload.parent_id),
        ])
    except AuthError as exc:
        raise _err(exc)
    topic = SyllabusTopic(
        institution_id=institution_id,
        name=payload.name,
        course_id=payload.course_id,
        grade_level_id=payload.grade_level_id,
        term_id=payload.term_id,
        parent_id=payload.parent_id,
    )
    session.add(topic)
    await session.commit()
    return {"id": topic.id}


@router.post("/objectives", status_code=201)
async def add_objective(
    institution_id: int,
    payload: ObjectiveCreate,
    _: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    topic = await session.get(SyllabusTopic, payload.topic_id)
    if topic is None or topic.institution_id != institution_id:
        raise HTTPException(status_code=404, detail="Topic not in this institution")
    obj = LearningObjective(
        institution_id=institution_id,
        topic_id=payload.topic_id,
        code=payload.code,
        description=payload.description,
    )
    session.add(obj)
    await session.commit()
    return {"id": obj.id}


# --- Question bank ---
@router.post("/questions", status_code=201)
async def create_question(
    institution_id: int,
    payload: QuestionCreate,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    try:
        v = await question_service.create_question(
            session, institution_id, current.id, payload
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return {"question_id": v.question_id, "version_id": v.id, "status": v.status}


@router.get("/questions/import/template")
async def import_template(
    institution_id: int, _: CurrentUser = Depends(require_institution_staff())
):
    """US-109: an empty question spreadsheet with one example row per type."""
    return Response(
        content=await asyncio.to_thread(question_import_service.template),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="masterminds-questions.xlsx"'},
    )


@router.post("/questions/import")
async def import_questions(
    institution_id: int,
    file: UploadFile = File(...),
    course_id: int = Form(...),
    commit: bool = Form(False),
    for_practice: bool = Form(False),
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    """US-109: check a question spreadsheet; with ``commit`` save its good
    rows as drafts. Without it nothing is saved."""
    content = await file.read(get_settings().upload_max_bytes + 1)
    try:
        report = await question_import_service.import_questions(
            session, current, institution_id, course_id=course_id,
            filename=file.filename or "", content=content, commit=commit,
            for_practice=for_practice,
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return report


@router.post("/questions/{question_id}/versions", status_code=201)
async def add_version(
    institution_id: int,
    question_id: int,
    payload: QuestionCreate,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    try:
        v = await question_service.add_version(
            session, institution_id, question_id, current.id, payload
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return {"version_id": v.id, "version_no": v.version_no, "status": v.status}


def _reviews_any(current: CurrentUser) -> bool:
    return current.is_super_admin or RoleName.institution_admin.value in current.roles


@router.post("/versions/approve-many")
async def approve_many(
    institution_id: int,
    payload: VersionIds,
    current: CurrentUser = Depends(require_exam_approver()),
    session: AsyncSession = Depends(get_session),
):
    """US-110: approve up to 50 versions. Those that cannot be approved are
    listed in ``refused`` with the reason; the others are approved."""
    result = await question_service.approve_many(
        session, institution_id, payload.version_ids, current, any_department=_reviews_any(current)
    )
    await session.commit()
    return result


@router.post("/versions/submit-many")
async def submit_many(
    institution_id: int,
    payload: VersionIds,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    """US-110: submit up to 50 drafts for review."""
    result = await question_service.submit_many(session, institution_id, payload.version_ids, current.id)
    await session.commit()
    return result


@router.post("/versions/set-course")
async def set_course(
    institution_id: int,
    payload: SetCourse,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    """US-114: set the course of up to 50 questions that have none."""
    try:
        result = await question_service.set_course(
            session, institution_id, payload.version_ids, payload.course_id, current
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return result


@router.post("/versions/{version_id}/submit")
async def submit_version(
    institution_id: int,
    version_id: int,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    try:
        v = await question_service.submit_for_review(
            session, institution_id, version_id, current.id
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return {"version_id": v.id, "status": v.status}


@router.post("/versions/{version_id}/review")
async def review_version(
    institution_id: int,
    version_id: int,
    approve: bool,
    payload: ReviewIn | None = None,
    current: CurrentUser = Depends(require_exam_approver()),
    session: AsyncSession = Depends(get_session),
):
    reason = payload.reason if payload else None
    if not approve and reason is None:
        raise HTTPException(status_code=422, detail="A reason is required")
    # College Admins review any question; an HoD only questions of courses in
    # a department they head (owner decision 2026-12-22).
    if not _reviews_any(current):
        try:
            allowed = await question_service.hod_may_review(
                session, institution_id, version_id, current
            )
        except AuthError as exc:
            raise _err(exc)
        if not allowed:
            await session.commit()
            raise HTTPException(
                status_code=403,
                detail=question_service.HOD_REVIEW_MSG,
            )
    try:
        v = await question_service.review_version(
            session, institution_id, version_id, current.id, approve, reason=reason
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return {"version_id": v.id, "status": v.status}


@router.get("/questions/{question_id}/versions")
async def list_versions(
    institution_id: int,
    question_id: int,
    _: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    try:
        versions = await question_service.list_versions(
            session, institution_id, question_id
        )
    except AuthError as exc:
        raise _err(exc)
    out = []
    for v in versions:
        opts = await question_service.load_options(session, v.id)
        out.append(question_service.serialize(v, opts, include_keys=True))
    return await outcome_service.attach_codes(session, out)


@router.post("/questions/search")
async def search_questions(
    institution_id: int,
    filters: QuestionSearch,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    versions = await question_service.search(
        session, institution_id, filters, author_id=current.id if filters.mine else None
    )
    out = []
    for v in versions:
        opts = await question_service.load_options(session, v.id)
        out.append(question_service.serialize(v, opts, include_keys=True))
    # Whether this user may approve/reject each version: College Admins any,
    # an HoD those of courses in a department they head.
    is_admin = _reviews_any(current)
    hod_courses: set[int] = set()
    if not is_admin and current.hod_department_ids:
        hod_courses = set((await session.scalars(select(Course.id).where(
            Course.institution_id == institution_id,
            Course.department_id.in_(current.hod_department_ids),
        ))).all())
    practice = await question_service.practice_flags(session, list({r["question_id"] for r in out}))
    own = {v.id for v in versions if v.created_by_user_id == current.id}
    for row in out:
        row["mine"] = row["version_id"] in own
        row["can_review"] = is_admin or row.get("course_id") in hod_courses
        row["retired"] = filters.retired
        row["allowed_in_practice"] = practice.get(row["question_id"], False)
    return await outcome_service.attach_codes(session, out)


async def _set_retired(session, institution_id: int, question_id: int, current: CurrentUser, retired: bool):
    try:
        q, changed = await question_service.set_retired(
            session, institution_id, question_id, current.id, retired
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return {"question_id": q.id, "retired": q.withdrawn, "changed": changed}


@router.post("/questions/{question_id}/retire")
async def retire_question(
    institution_id: int,
    question_id: int,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    """US-13: hide a question from search and future exam pools (College Admin)."""
    return await _set_retired(session, institution_id, question_id, current, True)


@router.post("/questions/{question_id}/restore")
async def restore_question(
    institution_id: int,
    question_id: int,
    current: CurrentUser = Depends(require_institution_admin()),
    session: AsyncSession = Depends(get_session),
):
    """US-13: make a retired question searchable and selectable again."""
    return await _set_retired(session, institution_id, question_id, current, False)


@router.put("/questions/{question_id}/practice")
async def set_practice(
    institution_id: int,
    question_id: int,
    payload: PracticeUpdate,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    """US-106: allow a question in practice tests, without a new version."""
    try:
        q, changed = await question_service.set_practice(
            session, institution_id, question_id, current.id, payload.allowed
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return {"question_id": q.id, "allowed_in_practice": q.allowed_in_practice, "changed": changed}


@router.put("/versions/{version_id}/tags")
async def set_tags(
    institution_id: int,
    version_id: int,
    payload: TagsUpdate,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    """US-42: change a version's Bloom's level and Course Outcome."""
    try:
        v = await question_service.set_tags(
            session, institution_id, version_id, current, payload
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    opts = await question_service.load_options(session, v.id)
    out = question_service.serialize(v, opts, include_keys=True)
    return (await outcome_service.attach_codes(session, [out]))[0]


# --- Private documents ---
@router.post("/documents", status_code=201)
async def upload_document(
    institution_id: int,
    file: UploadFile = File(...),
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    # Read at most one byte past the limit so an oversized upload is refused
    # without being held in memory (store_document reports the size error).
    content = await file.read(get_settings().upload_max_bytes + 1)
    try:
        doc = await document_service.store_document(
            session,
            institution_id=institution_id,
            actor_id=current.id,
            filename=file.filename or "upload",
            content_type=file.content_type or "application/octet-stream",
            content=content,
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return {"id": doc.id, "filename": doc.filename, "size_bytes": doc.size_bytes}


@router.get("/documents/{document_id}/download")
async def download_document(
    institution_id: int,
    document_id: int,
    _: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    try:
        doc = await document_service.get_document(session, institution_id, document_id)
        data = await syllabus_service.read_file(doc)
    except AuthError as exc:
        raise _err(exc)
    safe = doc.filename.encode("ascii", "replace").decode().replace('"', "_")
    return Response(
        content=data,
        media_type=doc.content_type,
        headers={"Content-Disposition": f'attachment; filename="{safe}"', "Cache-Control": "private, no-store"},
    )

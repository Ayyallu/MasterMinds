"""US-111: import a question paper from Word or PDF. Only the person who
uploaded a paper sees it."""
from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_session
from app.dependencies import require_institution_staff
from app.models import Difficulty, QuestionType
from app.routers.ai import _choose_provider, _rate_check
from app.schemas import CurrentUser
from app.services import ai_job_service, paper_import_service as papers
from app.services.auth_service import AuthError

router = APIRouter(prefix="/institutions/{institution_id}/paper-imports", tags=["question papers"])


class OptionText(BaseModel):
    text: str = Field(max_length=2000)
    is_correct: bool = False


class PaperQuestionIn(BaseModel):
    """Kept as typed; it may still be incomplete."""

    type: QuestionType
    text: str = Field(max_length=4000)
    marks: int = Field(ge=1, le=1000)
    difficulty: Difficulty = Difficulty.medium
    options: list[OptionText] = Field(default_factory=list, max_length=10)
    numerical_answer: str | None = Field(default=None, max_length=64)
    numerical_tolerance: str | None = Field(default=None, max_length=64)
    model_answer: str | None = Field(default=None, max_length=10_000)
    confirmed: bool = False

    model_config = {"use_enum_values": True}


class SaveIn(BaseModel):
    numbers: list[int] = Field(min_length=1, max_length=papers.MAX_QUESTIONS)
    for_practice: bool = False  # US-132


def _err(exc: AuthError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.message)


@router.post("", status_code=202)
async def upload_paper(
    institution_id: int,
    background: BackgroundTasks,
    file: UploadFile = File(...),
    course_id: int = Form(...),
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    content = await file.read(get_settings().upload_max_bytes + 1)
    await _rate_check(current.id)
    provider = await _choose_provider(session, institution_id)
    try:
        paper, job = await papers.start(
            session, current, institution_id, provider,
            course_id=course_id, filename=file.filename or "", content=content,
        )
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    background.add_task(papers.read, ai_job_service.maker_of(session), provider, paper.id, job.id)
    return {"id": paper.id}


@router.get("")
async def list_papers(
    institution_id: int,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    return await papers.list_papers(session, current, institution_id)


@router.get("/{paper_id}")
async def get_paper(
    institution_id: int,
    paper_id: int,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    try:
        return await papers.get_paper(session, current, institution_id, paper_id)
    except AuthError as exc:
        raise _err(exc)


@router.put("/{paper_id}/questions/{no}")
async def change_question(
    institution_id: int,
    paper_id: int,
    no: int,
    payload: PaperQuestionIn,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    try:
        out = await papers.change_question(session, current, institution_id, paper_id, no, payload)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return out


@router.post("/{paper_id}/save")
async def save_questions(
    institution_id: int,
    paper_id: int,
    payload: SaveIn,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    try:
        out = await papers.save_questions(session, current, institution_id, paper_id, payload.numbers,
                                          for_practice=payload.for_practice)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()
    return out


@router.delete("/{paper_id}", status_code=204)
async def delete_paper(
    institution_id: int,
    paper_id: int,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
):
    try:
        await papers.delete_paper(session, current, institution_id, paper_id)
    except AuthError as exc:
        raise _err(exc)
    await session.commit()

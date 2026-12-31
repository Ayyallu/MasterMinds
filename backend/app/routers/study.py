"""US-126 and US-129: reading course material, and reporting questions that look wrong."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.dependencies import get_current_user, require_institution_staff
from app.routers.practice import _refused
from app.routers.syllabus import file_response
from app.schemas import CurrentUser
from app.services import material_service, question_report_service
from app.services.auth_service import AuthError

router = APIRouter(tags=["study"])


class QuestionReportIn(BaseModel):
    """Where the student saw the question: a result, or their own practice."""

    attempt_id: int | None = None
    practice_id: int | None = None
    version_id: int
    reason: Literal["unclear", "no_answer", "many_answers", "broken", "other"]
    comment: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def _one_place(self):
        if (self.attempt_id is None) == (self.practice_id is None):
            raise ValueError("Give the attempt or the practice")
        return self


class QuestionDecisionIn(BaseModel):
    outcome: Literal["corrected", "retired", "nothing_wrong"]
    reply: str = Field(max_length=2000)


@router.get("/student/material")
async def my_material(
    institution_id: int = Query(...),
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    try:
        return {"courses": await material_service.my_material(session, current, institution_id)}
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("/student/material/{document_id}")
async def open_material(
    document_id: int,
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    try:
        return file_response(*await material_service.open_file(session, current, document_id))
    except AuthError as exc:
        return _refused(exc)


@router.post("/student/question-reports", status_code=201)
async def report_question(
    payload: QuestionReportIn,
    current: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    try:
        out = await question_report_service.report(session, current, **payload.model_dump())
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    await session.commit()
    return out


@router.get("/institutions/{institution_id}/question-reports")
async def reported_questions(
    institution_id: int,
    decided: bool = False,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """For the course's faculty, HoD and College Admins. Never who reported."""
    return await question_report_service.list_reports(session, current, institution_id, decided=decided)


@router.post("/institutions/{institution_id}/question-reports/{question_id}")
async def answer_reports(
    institution_id: int,
    question_id: int,
    payload: QuestionDecisionIn,
    current: CurrentUser = Depends(require_institution_staff()),
    session: AsyncSession = Depends(get_session),
) -> dict:
    try:
        n = await question_report_service.decide(
            session, current, institution_id, question_id, outcome=payload.outcome, reply=payload.reply)
    except AuthError as exc:
        await session.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    await session.commit()
    return {"answered": n}

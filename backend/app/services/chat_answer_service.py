"""US-63: answer one question within the limits, from given documents only.

The caller decides who may ask and which documents may be read. No database
connection is held while the AI works. The question and answer are returned,
not saved or logged.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.answering import Answer, Source, answer_question, most_tokens
from app.ai.base import ProviderError  # noqa: F401  (callers catch it)
from app.models import Course, Document, DocumentSection, Institution
from app.services import chat_budget_service, chat_search
from app.services.auth_service import AuthError

# Per server process. Exams share its database connections and event loop.
MAX_AT_ONCE = 20
BUSY = "The chatbot is busy. Try again in a moment."
_running = 0


@dataclass
class Result:
    answer: Answer
    warning_due: bool  # send the US-38 budget warning


async def _whole(session: AsyncSession, document_ids: Sequence[int]) -> list[Source] | None:
    """All the material, when it is small enough to need no search."""
    size = await session.scalar(
        select(func.sum(func.length(DocumentSection.text))).where(DocumentSection.document_id.in_(document_ids))
    )
    if (size or 0) > chat_search.MAX_CHARS:
        return None
    rows = await session.execute(
        select(DocumentSection.id, func.coalesce(Document.title, Document.filename), DocumentSection.label,
               DocumentSection.text, case((Document.for_college, Document.shared_at)))
        .join(Document, Document.id == DocumentSection.document_id)
        .where(DocumentSection.document_id.in_(document_ids))
        .order_by(DocumentSection.document_id, DocumentSection.position)
    )
    return [Source(*r) for r in rows]


async def ask(
    session: AsyncSession, *, course: Course | Institution, user_id: int, question: str, document_ids: Sequence[int],
    history: Sequence[tuple[str, str]] = (), trial: bool = False,
) -> Result:
    """``course`` is what the question is about: a course, or the college itself
    (US-65). Raises AuthError when a limit refuses it (nothing is spent) and
    ProviderError when the AI fails (it does not count for the student).
    Commits the session."""
    global _running
    if isinstance(course, Institution):
        institution_id, course_id, about = course.id, None, f"General information about {course.name}"
    else:
        institution_id, course_id, about = course.institution_id, course.id, f"{course.code} {course.name}"
    provider = await chat_budget_service.provider_for(session, institution_id)
    whole = await _whole(session, document_ids)
    titles = list(await session.scalars(
        select(func.coalesce(Document.title, Document.filename))
        .where(Document.id.in_(document_ids)).order_by(Document.id)
    ))
    pages = sum(len(s.text) for s in whole) if whole is not None else chat_search.MAX_CHARS
    if _running >= MAX_AT_ONCE:
        raise AuthError(BUSY, 503)
    _running += 1
    try:
        charge_id = (await chat_budget_service.reserve(
            session, institution_id=institution_id, user_id=user_id, course_id=course_id,
            provider=provider, tokens=most_tokens(provider, pages, history), trial=trial,
        )).id
        await session.commit()

        async def search(terms: list[str]) -> list[Source]:
            found = await chat_search.find_pages(session, document_ids, terms)
            await session.commit()  # give the connection back before the next AI call
            return found

        try:
            answer = await answer_question(
                provider, course=about, question=question, search=search, titles=titles,
                history=history, whole=whole,
            )
        except Exception as exc:
            await session.rollback()
            await chat_budget_service.settle(session, charge_id, getattr(exc, "usage", None), answered=False)
            await session.commit()
            raise
        warning = await chat_budget_service.settle(session, charge_id, answer.usage, answered=True)
        await session.commit()
        return Result(answer, warning)
    finally:
        _running -= 1

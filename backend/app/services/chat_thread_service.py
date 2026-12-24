"""US-60: a student's chats about their courses, or the college (US-65).

A question is saved in the same commit that counts it (chat_budget_service),
before the AI is called. The browser gives each question a ``client_id``, so
sending it twice gives one answer and one charge. Chats belong to the student:
staff have no way to read them, and nothing here logs or audits their text.

Locked chats (US-62) are neither listed nor opened. The lock's errors must
reach the caller.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.answering import HISTORY_TURNS, Source
from app.models import ChatReport, ChatThread, ChatTurn, Course, Institution
from app.schemas import CurrentUser
from app.services import chat_answer_service, chat_lock_service, chat_report_service, chat_service
from app.services.auth_service import AuthError
from app.services.chat_budget_service import STALE_AFTER

KEEP_FOR = timedelta(days=90)
MAX_LISTED = 50
TITLE_CHARS = 80
NOT_FOUND = "Chat not found"
STILL_ANSWERING = "This question is still being answered"
AI_FAILED = "The chatbot is not available right now. Your question was not counted. Try again."


class ChatUnavailable(AuthError):
    def __init__(self) -> None:
        super().__init__(AI_FAILED, 503)


@dataclass
class Asked:
    turn: dict
    warning_due: bool = False
    # An exam began while the AI was answering: saved, but not to be shown yet.
    locked: chat_lock_service.ChatLocked | None = None


def sources_out(cited: list[Source]) -> list[dict]:
    """As saved and shown. College documents also say when they were published."""
    return [
        {"title": s.title, "label": s.label, **({"published": _utc(s.published).isoformat()} if s.published else {})}
        for s in cited
    ]


def _utc(when: datetime) -> datetime:
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def _out(turn: ChatTurn, report: ChatReport | None = None) -> dict:
    return {
        "id": turn.id, "thread_id": turn.thread_id, "client_id": turn.client_id, "question": turn.question,
        "status": turn.status, "answer": turn.answer, "sources": turn.sources, "created_at": turn.created_at,
        "report": chat_report_service.student_view(report),
    }


async def _own_thread(session: AsyncSession, current: CurrentUser, thread_id: int) -> ChatThread:
    thread = await session.get(ChatThread, thread_id)
    if thread is None or thread.user_id != current.id:
        raise AuthError(NOT_FOUND, 404)
    return thread


async def _history(session: AsyncSession, thread_id: int) -> list[tuple[str, str]]:
    """Earlier answers, with the faculty's correction in place of a wrong one."""
    rows = await session.execute(
        select(ChatTurn.question, func.coalesce(ChatReport.correction, ChatTurn.answer))
        .outerjoin(ChatReport, ChatReport.turn_id == ChatTurn.id)
        .where(ChatTurn.thread_id == thread_id, ChatTurn.status == "answered")
        .order_by(ChatTurn.id.desc()).limit(HISTORY_TURNS)
    )
    return [(q, a) for q, a in rows][::-1]


async def ask(
    session: AsyncSession, current: CurrentUser, *, institution_id: int, course_id: int | None,
    question: str, client_id: str, thread_id: int | None = None,
) -> Asked:
    """One question, start to finish. Refused with 404 (not their course or
    chat), 409 (exam lock, or still being answered), 429, 403 (limits) or 503."""
    documents = await chat_service.open_documents(session, current, institution_id, course_id)
    turn = await session.scalar(
        select(ChatTurn).where(ChatTurn.user_id == current.id, ChatTurn.client_id == client_id).with_for_update()
    )
    if turn is not None:
        thread_id = turn.thread_id
    now = datetime.now(timezone.utc)
    if thread_id is not None:
        thread = await _own_thread(session, current, thread_id)
        if (thread.institution_id, thread.course_id) != (institution_id, course_id):
            raise AuthError(NOT_FOUND, 404)
        thread.last_activity_at = now
    else:
        thread = ChatThread(institution_id=institution_id, user_id=current.id, course_id=course_id,
                            created_at=now, last_activity_at=now)
        session.add(thread)
        await session.flush()
    if turn is None:
        turn = ChatTurn(thread_id=thread.id, user_id=current.id, client_id=client_id, question=question,
                        status="pending", answer="", sources=[], created_at=now)
        session.add(turn)
        try:
            await session.flush()
        except IntegrityError as exc:  # the same question, sent twice at once
            await session.rollback()
            raise AuthError(STILL_ANSWERING, 409) from exc
    elif turn.status == "pending":
        raise AuthError(STILL_ANSWERING, 409)
    elif turn.status != "failed":
        return Asked(_out(turn, (await chat_report_service.by_turn(session, [turn.id])).get(turn.id)))
    else:
        turn.status, turn.created_at = "pending", now
    turn_id, asked = turn.id, turn.question
    history = await _history(session, thread.id)
    about = await (session.get(Institution, institution_id) if course_id is None else session.get(Course, course_id))

    try:
        # Commits the question together with its place in the limits.
        result = await chat_answer_service.ask(
            session, course=about, user_id=current.id, question=asked,
            document_ids=documents, history=history,
        )
    except AuthError:  # a limit refused it: nothing was saved
        await session.rollback()
        raise
    except Exception as exc:
        await session.rollback()
        await session.execute(
            update(ChatTurn).where(ChatTurn.id == turn_id, ChatTurn.status == "pending").values(status="failed")
        )
        await session.commit()
        if isinstance(exc, chat_answer_service.ProviderError):
            raise ChatUnavailable() from exc
        raise
    answer = result.answer
    saved = await session.execute(
        update(ChatTurn).where(ChatTurn.id == turn_id).values(
            status=answer.status, answer=answer.text,
            sources=sources_out(answer.cited),
        )
    )
    await session.commit()
    if not saved.rowcount:
        raise AuthError(NOT_FOUND, 404)  # deleted meanwhile
    turn = await session.get(ChatTurn, turn_id, populate_existing=True)
    out = Asked(_out(turn), result.warning_due)
    try:
        await chat_lock_service.require_open(session, current, course_id)
    except chat_lock_service.ChatLocked as locked:
        return Asked({}, result.warning_due, locked)
    return out


async def list_threads(session: AsyncSession, current: CurrentUser, institution_id: int) -> list[dict]:
    """The student's own chats, newest first, without those locked by an exam."""
    await chat_service.require_student(session, current, institution_id)
    first = (
        select(func.min(ChatTurn.id)).where(ChatTurn.thread_id == ChatThread.id)
        .correlate(ChatThread).scalar_subquery()
    )
    corrected = (
        select(ChatReport.id).join(ChatTurn, ChatTurn.id == ChatReport.turn_id)
        .where(ChatTurn.thread_id == ChatThread.id, ChatReport.correction.is_not(None))
        .correlate(ChatThread).exists()
    )
    rows = await session.execute(
        select(ChatThread, Course.code, Course.name, ChatTurn.question, corrected)
        .outerjoin(Course, Course.id == ChatThread.course_id)
        .join(ChatTurn, ChatTurn.id == first)
        .where(ChatThread.user_id == current.id, ChatThread.institution_id == institution_id)
        .order_by(ChatThread.last_activity_at.desc(), ChatThread.id.desc())
        .limit(MAX_LISTED)
    )
    lock = await chat_lock_service.current_lock(session, current)
    return [
        {"id": t.id, "course_id": t.course_id, "course_code": code, "course_name": name,
         "title": question[:TITLE_CHARS], "last_activity_at": t.last_activity_at, "corrected": fixed}
        for t, code, name, question, fixed in rows if not lock.of(t.course_id)[0]
    ]


async def read_thread(session: AsyncSession, current: CurrentUser, thread_id: int) -> dict:
    thread = await _own_thread(session, current, thread_id)
    await chat_service.require_student(session, current, thread.institution_id)
    await chat_lock_service.require_open(session, current, thread.course_id)
    turns = list(await session.scalars(
        select(ChatTurn).where(ChatTurn.thread_id == thread.id).order_by(ChatTurn.id)
    ))
    reports = await chat_report_service.by_turn(session, [t.id for t in turns])
    return {"id": thread.id, "course_id": thread.course_id, "turns": [_out(t, reports.get(t.id)) for t in turns]}


async def report_answer(session: AsyncSession, current: CurrentUser, turn_id: int, reason: str) -> dict:
    report = await chat_report_service.report(session, current, turn_id, reason)
    return _out(await session.get(ChatTurn, turn_id), report)


async def delete_thread(session: AsyncSession, current: CurrentUser, thread_id: int) -> None:
    """Always allowed, also during an exam: it shows nothing. The day's count
    stays (chat_charges)."""
    thread = await _own_thread(session, current, thread_id)
    await chat_report_service.forget_turns(session, select(ChatTurn.id).where(ChatTurn.thread_id == thread.id))
    await session.execute(delete(ChatTurn).where(ChatTurn.thread_id == thread.id))
    await session.execute(delete(ChatThread).where(ChatThread.id == thread.id))


async def sweep(maker: async_sessionmaker[AsyncSession], now: datetime | None = None) -> int:
    """Scheduler: mark questions cut off by a restart as failed, so they can be
    sent again, and delete chats unused for 90 days and reports (US-64) after
    180. Returns chats deleted."""
    now = now or datetime.now(timezone.utc)
    async with maker() as session:
        await session.execute(
            update(ChatTurn).where(ChatTurn.status == "pending", ChatTurn.created_at < now - STALE_AFTER)
            .values(status="failed")
        )
        old = select(ChatThread.id).where(ChatThread.last_activity_at < now - KEEP_FOR)
        await chat_report_service.forget_turns(session, select(ChatTurn.id).where(ChatTurn.thread_id.in_(old)))
        await session.execute(delete(ChatReport).where(ChatReport.created_at < now - chat_report_service.KEEP_FOR))
        await session.execute(delete(ChatTurn).where(ChatTurn.thread_id.in_(old)))
        gone = await session.execute(delete(ChatThread).where(ChatThread.last_activity_at < now - KEEP_FOR))
        await session.commit()
        return gone.rowcount

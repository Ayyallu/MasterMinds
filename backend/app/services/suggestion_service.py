"""US-116 to US-118 and US-121: suggestions about MasterMinds from the staff of
colleges. A college sees its own; other colleges see only the copy that the
Super Admin checked and shared, without the college or the author. The text is
never logged or written to the audit log."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import case, delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app import rate_limit
from app.models import Institution, RoleName, Suggestion, SuggestionStatus, SuggestionVote, User
from app.schemas import CurrentUser
from app.schemas_suggestions import SuggestionAnswerIn, SuggestionIn, SuggestionShareIn
from app.services import notification_service
from app.services.auth_service import AuthError, record_audit

PER_DAY = 10
LIMIT_MSG = f"You can send {PER_DAY} suggestions a day. Try again tomorrow."
NOT_FOUND_MSG = "Suggestion not found"
REASON_MSG = "Write a short reason for the college"
PAGE_SIZE = 50
LIST_LIMIT = 200
NEW = SuggestionStatus.new.value
CLOSED = {SuggestionStatus.done.value, SuggestionStatus.not_planned.value}
TOLD = CLOSED | {SuggestionStatus.planned.value}  # the author gets an email


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _target(row: Suggestion) -> str:
    return f"suggestion:{row.id}"


def _out(row: Suggestion, author: str | None, current: CurrentUser) -> dict:
    mine = row.author_id == current.id
    return {
        "id": row.id, "kind": row.kind, "area": row.area, "title": row.title, "text": row.text,
        "status": row.status, "answer": row.answer, "answered_at": row.answered_at, "created_at": row.created_at,
        "author_name": author, "mine": mine,
        "can_withdraw": mine and row.status == NEW and row.shared_at is None,
    }


# --- A college ----------------------------------------------------------------


async def send(session: AsyncSession, current: CurrentUser, institution_id: int, data: SuggestionIn) -> dict:
    if current.is_super_admin:
        raise AuthError("Only staff of a college can send suggestions", 403)

    async def sent() -> Suggestion | None:
        return await session.scalar(select(Suggestion).where(
            Suggestion.author_id == current.id, Suggestion.client_id == data.client_id
        ))

    if (prior := await sent()) is not None:
        return _out(prior, current.full_name, current)
    await rate_limit.enforce(f"suggestion:{current.id}", PER_DAY, 24 * 3600, LIMIT_MSG)
    row = Suggestion(
        institution_id=institution_id, author_id=current.id, client_id=data.client_id, kind=data.kind,
        area=data.area, title=data.title, text=data.text,
    )
    session.add(row)
    try:
        await session.flush()
    except IntegrityError:  # the same one arrived twice at the same moment
        await session.rollback()
        if (prior := await sent()) is None:
            raise
        return _out(prior, current.full_name, current)
    await record_audit(session, "suggestion.sent", actor_user_id=current.id, institution_id=institution_id,
                       target=_target(row), detail={"kind": row.kind})
    return _out(row, current.full_name, current)


async def of_college(session: AsyncSession, current: CurrentUser, institution_id: int) -> list[dict]:
    """A College Admin sees those of the whole college, others their own."""
    stmt = select(Suggestion, User.full_name).outerjoin(User, User.id == Suggestion.author_id).where(
        Suggestion.institution_id == institution_id
    )
    if not (current.is_super_admin or RoleName.institution_admin.value in current.roles):
        stmt = stmt.where(Suggestion.author_id == current.id)
    rows = await session.execute(stmt.order_by(Suggestion.id.desc()).limit(LIST_LIMIT))
    return [_out(row, author, current) for row, author in rows.all()]


async def withdraw(session: AsyncSession, current: CurrentUser, institution_id: int, suggestion_id: int) -> None:
    row = await session.get(Suggestion, suggestion_id, with_for_update=True)
    if row is None or row.institution_id != institution_id or row.author_id != current.id:
        raise AuthError(NOT_FOUND_MSG, 404)
    if row.status != NEW or row.shared_at is not None:
        raise AuthError("This suggestion is already being looked at, so it cannot be withdrawn", 409)
    await record_audit(session, "suggestion.withdrawn", actor_user_id=current.id, institution_id=institution_id,
                       target=_target(row))
    await session.delete(row)


def _votes():
    return select(
        SuggestionVote.suggestion_id.label("sid"), func.count().label("votes"),
        func.count(func.distinct(SuggestionVote.institution_id)).label("colleges"),
    ).group_by(SuggestionVote.suggestion_id).subquery()


async def shared(session: AsyncSession, current: CurrentUser) -> list[dict]:
    """Open ideas with the most votes first, then finished ones."""
    votes = _votes()
    count = func.coalesce(votes.c.votes, 0)
    rows = (await session.execute(
        select(Suggestion, count).outerjoin(votes, votes.c.sid == Suggestion.id)
        .where(Suggestion.shared_at.is_not(None))
        .order_by(case((Suggestion.status.in_(CLOSED), 1), else_=0), count.desc(), Suggestion.id.desc())
        .limit(LIST_LIMIT)
    )).all()
    mine = set((await session.scalars(
        select(SuggestionVote.suggestion_id).where(SuggestionVote.user_id == current.id)
    )).all())
    return [
        {
            "id": row.id, "kind": row.kind, "area": row.area, "title": row.shared_title, "text": row.shared_text,
            "answer": row.shared_answer, "status": row.status, "votes": int(n), "voted": row.id in mine,
            "open": row.status not in CLOSED,
        }
        for row, n in rows
    ]


async def vote(
    session: AsyncSession, current: CurrentUser, institution_id: int, suggestion_id: int, voted: bool
) -> dict:
    if current.is_super_admin:
        raise AuthError("Only staff of a college can vote", 403)
    # Locked, so an idea is not finished or unshared while the vote is counted.
    row = await session.get(Suggestion, suggestion_id, with_for_update=True)
    if row is None or row.shared_at is None:
        raise AuthError(NOT_FOUND_MSG, 404)
    if row.status in CLOSED:
        raise AuthError("Voting on this idea has ended", 409)
    before = await session.get(SuggestionVote, (row.id, current.id))
    if voted and before is None:
        session.add(SuggestionVote(suggestion_id=row.id, user_id=current.id, institution_id=institution_id))
    elif not voted and before is not None:
        await session.delete(before)
    await session.flush()
    count = await session.scalar(
        select(func.count()).select_from(SuggestionVote).where(SuggestionVote.suggestion_id == row.id)
    )
    return {"id": row.id, "votes": int(count or 0), "voted": voted}


# --- The Super Admin ----------------------------------------------------------


def _platform_out(row: Suggestion, author: str | None, college: Institution, votes: int, colleges: int) -> dict:
    return {
        "id": row.id, "kind": row.kind, "area": row.area, "title": row.title, "text": row.text, "status": row.status,
        "answer": row.answer, "note": row.note, "answered_at": row.answered_at, "created_at": row.created_at,
        "author_name": author, "institution_id": college.id, "institution_name": college.name,
        "institution_code": college.code,
        "shared": None if row.shared_at is None else {
            "title": row.shared_title, "text": row.shared_text, "answer": row.shared_answer, "shared_at": row.shared_at,
        },
        "votes": int(votes or 0), "colleges": int(colleges or 0),
    }


def _all():
    votes = _votes()
    return (
        select(Suggestion, User.full_name, Institution, votes.c.votes, votes.c.colleges)
        .join(Institution, Institution.id == Suggestion.institution_id)
        .outerjoin(User, User.id == Suggestion.author_id)
        .outerjoin(votes, votes.c.sid == Suggestion.id)
    ), votes


async def search(
    session: AsyncSession, *, status: str | None, kind: str | None, area: str | None, institution_id: int | None,
    q: str | None, by_votes: bool, page: int,
) -> dict:
    conds = []
    for column, value in (
        (Suggestion.status, status), (Suggestion.kind, kind), (Suggestion.area, area),
        (Suggestion.institution_id, institution_id),
    ):
        if value is not None:
            conds.append(column == value)
    if by_votes:
        conds.append(Suggestion.shared_at.is_not(None))
    word = (q or "").strip().lower()
    if word:
        conds.append(or_(
            func.lower(Suggestion.title).contains(word, autoescape=True),
            func.lower(Suggestion.text).contains(word, autoescape=True),
        ))
    total = await session.scalar(select(func.count(Suggestion.id)).where(*conds)) or 0
    stmt, votes = _all()
    order = [func.coalesce(votes.c.votes, 0).desc()] if by_votes else []
    rows = await session.execute(
        stmt.where(*conds).order_by(*order, Suggestion.id.desc()).offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE)
    )
    return {
        "items": [_platform_out(*row) for row in rows.all()], "total": total, "page": page,
        "pages": max(1, -(-total // PAGE_SIZE)), "new": await count_new(session),
    }


async def count_new(session: AsyncSession) -> int:
    return int(await session.scalar(select(func.count(Suggestion.id)).where(Suggestion.status == NEW)) or 0)


async def _one(session: AsyncSession, suggestion_id: int) -> Suggestion:
    row = await session.get(Suggestion, suggestion_id, with_for_update=True)
    if row is None:
        raise AuthError(NOT_FOUND_MSG, 404)
    return row


async def read(session: AsyncSession, suggestion_id: int) -> dict:
    row = (await session.execute(_all()[0].where(Suggestion.id == suggestion_id))).first()
    if row is None:
        raise AuthError(NOT_FOUND_MSG, 404)
    return _platform_out(*row)


async def answer(
    session: AsyncSession, current: CurrentUser, suggestion_id: int, data: SuggestionAnswerIn
) -> dict:
    row = await _one(session, suggestion_id)
    if data.status == SuggestionStatus.not_planned.value and not data.answer:
        raise AuthError(REASON_MSG, 422)
    before = row.status
    if data.status != before or (data.answer or None) != row.answer:
        row.answered_at = _utcnow()
    row.status, row.answer, row.note = data.status, data.answer or None, data.note or None
    if data.status != before:
        await record_audit(
            session, "suggestion.status_changed", actor_user_id=current.id, institution_id=row.institution_id,
            target=_target(row), detail={"previous": before, "new": row.status},
        )
        if row.status in TOLD and row.author_id is not None:
            await notification_service.suggestion_answered(session, row)
    await session.flush()
    return await read(session, row.id)


async def share(session: AsyncSession, current: CurrentUser, suggestion_id: int, data: SuggestionShareIn) -> dict:
    """Show a checked copy to all colleges, or change that copy."""
    row = await _one(session, suggestion_id)
    if row.shared_at is None:
        row.shared_at = _utcnow()
        await record_audit(session, "suggestion.shared", actor_user_id=current.id,
                           institution_id=row.institution_id, target=_target(row))
    row.shared_title, row.shared_text, row.shared_answer = data.title, data.text, data.answer or None
    await session.flush()
    return await read(session, row.id)


async def unshare(session: AsyncSession, current: CurrentUser, suggestion_id: int) -> dict:
    """Take it away from the other colleges. Its votes go too."""
    row = await _one(session, suggestion_id)
    if row.shared_at is not None:
        row.shared_at = row.shared_title = row.shared_text = row.shared_answer = None
        await session.execute(delete(SuggestionVote).where(SuggestionVote.suggestion_id == row.id))
        await record_audit(session, "suggestion.unshared", actor_user_id=current.id,
                           institution_id=row.institution_id, target=_target(row))
    await session.flush()
    return await read(session, row.id)


async def remove(session: AsyncSession, current: CurrentUser, suggestion_id: int) -> None:
    row = await _one(session, suggestion_id)
    await record_audit(session, "suggestion.deleted", actor_user_id=current.id, institution_id=row.institution_id,
                       target=_target(row))
    await session.execute(delete(SuggestionVote).where(SuggestionVote.suggestion_id == row.id))
    await session.delete(row)

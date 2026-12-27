"""Is the chatbot available in a college? Set by the Super Admin per college.

Available is not yet on: the College Admin then turns it on for students
(``chat_service.is_on``). ``CHAT_ENABLED=false`` on the server is the stop
switch for every college at once."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import ChatSettings, Document, Institution
from app.services.auth_service import AuthError, record_audit


async def available(session: AsyncSession, institution_id: int | None) -> bool:
    """None is the platform itself, where only the server's switch counts."""
    if not get_settings().chat_enabled:
        return False
    if institution_id is None:
        return True
    return bool(await session.scalar(select(Institution.chat_allowed).where(Institution.id == institution_id)))


async def require(session: AsyncSession, institution_id: int) -> None:
    if not await available(session, institution_id):
        raise AuthError("The chatbot is not available", 404)


async def overview(session: AsyncSession) -> dict:
    """What the Super Admin sees: each college's switch, whether its College
    Admin has turned the chatbot on, and how many documents it may read."""
    documents = (
        select(func.count(Document.id))
        .where(
            Document.institution_id == Institution.id,
            Document.shared_with_students.is_(True),
            Document.text_status == "ready",
        )
        .correlate(Institution)
        .scalar_subquery()
    )
    rows = await session.execute(
        select(Institution.id, Institution.name, Institution.code, Institution.chat_allowed,
               ChatSettings.enabled, documents)
        .outerjoin(ChatSettings, ChatSettings.institution_id == Institution.id)
        .order_by(Institution.name, Institution.id)
    )
    return {
        "server_on": get_settings().chat_enabled,
        "colleges": [
            {"institution_id": i, "name": n, "code": c, "allowed": a, "on_for_students": bool(e), "documents": d}
            for i, n, c, a, e, d in rows
        ],
    }


async def set_allowed(session: AsyncSession, *, actor_id: int, institution_id: int, allowed: bool) -> None:
    """The college's own setting, documents and chats are kept either way."""
    college = await session.get(Institution, institution_id, with_for_update=True)
    if college is None:
        raise AuthError("College not found", 404)
    if college.chat_allowed == allowed:
        return
    college.chat_allowed = allowed
    await record_audit(
        session, "chat.allowed_changed", actor_user_id=actor_id, institution_id=institution_id,
        target=f"institution:{institution_id}", detail={"previous": not allowed, "new": allowed},
    )

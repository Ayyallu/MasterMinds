"""US-48: public college lookup for the sign-in page (no authentication).

Only ACTIVE colleges are returned, and only what a sign-in page needs:
code, name, city and whether a logo exists. Pending and disabled colleges
look exactly like unknown codes (404 / absent from search).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import rate_limit
from app.db import get_session
from app.models import Institution, InstitutionStatus
from app.net import client_ip

router = APIRouter(prefix="/public/colleges", tags=["public"])

SEARCH_MIN_CHARS = 3
SEARCH_LIMIT = 10
# Per client IP: generous for typing, but stops bulk listing of every college.
SEARCH_MAX_PER_MINUTE = 60


def _card(inst: Institution) -> dict:
    return {"code": inst.code, "name": inst.name, "city": inst.city, "has_logo": inst.logo_data is not None,
            "default_language": inst.default_language or "en",
            "enabled_languages": list(inst.enabled_languages or ["en"])}


async def _active_by_code(session: AsyncSession, code: str) -> Institution | None:
    code = code.strip()
    if not code:
        return None
    inst = await session.scalar(select(Institution).where(Institution.code == code))
    if inst is None:
        rows = (await session.scalars(
            select(Institution).where(func.upper(Institution.code) == code.upper()).limit(2)
        )).all()
        inst = rows[0] if len(rows) == 1 else None
    if inst is None or inst.status != InstitutionStatus.active.value:
        return None
    return inst


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@router.get("")
async def search_colleges(
    request: Request,
    q: str = Query("", max_length=100),
    session: AsyncSession = Depends(get_session),
) -> list[dict]:
    """Active colleges whose code is `q`, or whose name or city contains it (3+ letters)."""
    term = " ".join(q.split())
    if len(term) < SEARCH_MIN_CHARS:
        return []
    if await rate_limit.is_limited(f"college-search|{client_ip(request)}", SEARCH_MAX_PER_MINUTE, 60):
        raise HTTPException(status_code=429, detail="Too many searches; try again in a minute.")
    pattern = f"%{_escape_like(term.lower())}%"
    rows = (await session.scalars(
        select(Institution)
        .where(
            Institution.status == InstitutionStatus.active.value,
            or_(
                func.upper(Institution.code) == term.upper(),
                func.lower(Institution.name).like(pattern, escape="\\"),
                func.lower(func.coalesce(Institution.city, "")).like(pattern, escape="\\"),
            ),
        )
        .order_by(Institution.name)
        .limit(SEARCH_LIMIT)
    )).all()
    return [_card(i) for i in rows]


@router.get("/{code}")
async def get_college(code: str, session: AsyncSession = Depends(get_session)) -> dict:
    inst = await _active_by_code(session, code)
    if inst is None:
        raise HTTPException(status_code=404, detail="College not found")
    return _card(inst)


@router.get("/{code}/logo")
async def get_college_logo(code: str, session: AsyncSession = Depends(get_session)) -> Response:
    inst = await _active_by_code(session, code)
    if inst is None or inst.logo_data is None:
        raise HTTPException(status_code=404, detail="No logo")
    return Response(
        content=inst.logo_data,
        media_type=inst.logo_content_type,
        headers={
            "Cache-Control": "public, max-age=300",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": "inline",
        },
    )

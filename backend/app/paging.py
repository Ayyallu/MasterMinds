"""Lists in pages (US-24)."""
from __future__ import annotations

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

MAX_ROWS = 200
PAGE_SIZE = 50


async def page_of(
    session: AsyncSession, stmt: Select, page: int | None, page_size: int
) -> tuple[Select, dict | None]:
    """The statement for one page, and what the answer says about the pages.

    Without a page number (clients from before US-24, which expect a plain
    list) it is the first MAX_ROWS rows. No client gets more than that at once.
    """
    if page is None:
        return stmt.limit(MAX_ROWS), None
    size = max(1, min(page_size, MAX_ROWS))
    total = await session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    return stmt.limit(size).offset((page - 1) * size), {
        "total": total, "page": page, "page_size": size,
        "next_page": page + 1 if page * size < total else None,
    }

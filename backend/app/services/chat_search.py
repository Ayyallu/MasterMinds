"""Find the pages of shared course material that match a question (ADR-0005).

PostgreSQL full-text search. The caller decides which documents may be read;
nothing outside ``document_ids`` is ever looked at.
"""
from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.answering import Source

MAX_PAGES = 6
MAX_CHARS = 24_000
MAX_TERMS = 12

# The stored column that makes search fast (17 ms instead of 502 ms over 1,000
# pages). It exists only on PostgreSQL, so it is not on the ORM model.
SEARCH_COLUMN = (
    "search tsvector GENERATED ALWAYS AS "
    "(to_tsvector('english'::regconfig, label || ' ' || text)) STORED"
)


async def find_pages(
    session: AsyncSession, document_ids: Sequence[int], terms: Sequence[str],
    *, limit: int = MAX_PAGES, max_chars: int = MAX_CHARS,
) -> list[Source]:
    """Best pages first. A page matches when any term does; all words of one
    term must be on the page. Terms are bound values, never query syntax."""
    terms = [t for t in (str(t).strip()[:80] for t in terms) if t][:MAX_TERMS]
    if not terms or not document_ids:
        return []
    query = " || ".join(f"plainto_tsquery('english', :t{i})" for i in range(len(terms)))
    rows = await session.execute(
        text(
            f"WITH q AS (SELECT {query} AS query) "
            "SELECT s.id, coalesce(d.title, d.filename) AS title, s.label, s.text, "
            "CASE WHEN d.for_college THEN d.shared_at END AS published "
            "FROM document_sections s JOIN documents d ON d.id = s.document_id, q "
            "WHERE s.document_id = ANY(:documents) AND s.search @@ q.query "
            "ORDER BY ts_rank(s.search, q.query, 1) DESC, s.document_id, s.position LIMIT :limit"
        ),
        {"documents": list(document_ids), "limit": limit, **{f"t{i}": t for i, t in enumerate(terms)}},
    )
    found, used = [], 0
    for row in rows:
        if found and used + len(row.text) > max_chars:
            break
        used += len(row.text)
        found.append(Source(section_id=row.id, title=row.title, label=row.label, text=row.text[:max_chars],
                            published=row.published))
    return found

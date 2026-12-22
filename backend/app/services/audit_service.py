"""Audit log viewer and export (US-08).

Read-only access to ``audit_events``: institution-scoped for Institution
Admins, platform-wide (optionally filtered by institution) for Super Admins.
Detail payloads are passed through a redaction filter so no secret-looking
field can ever be shown or exported, and CSV cells are neutralised against
spreadsheet formula injection.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models import AuditEvent, Institution, User

PAGE_SIZE = 50
EXPORT_MAX_ROWS = 10_000

# Any detail key matching this is replaced by "[redacted]" (defence in depth:
# no current event stores such values, but a future one must not leak).
_SECRET_KEY = re.compile(r"password|token|secret|hash|otp|totp|recovery|api_?key|answer|is_correct|correct_option", re.I)
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


@dataclass(frozen=True)
class AuditFilters:
    institution_id: int | None = None  # None = all (Super Admin only)
    action: str | None = None  # exact event type, or "exam." style prefix
    actor_user_id: int | None = None
    date_from: date | None = None
    date_to: date | None = None
    time_zone: str = "UTC"  # zone the dates are meant in


def redact(value):
    if isinstance(value, dict):
        return {
            k: ("[redacted]" if _SECRET_KEY.search(str(k)) else redact(v))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


def _bounds(f: AuditFilters) -> tuple[datetime | None, datetime | None]:
    zone = ZoneInfo(f.time_zone or "UTC")
    start = (
        datetime.combine(f.date_from, time.min, zone).astimezone(timezone.utc)
        if f.date_from else None
    )
    end = (
        datetime.combine(f.date_to + timedelta(days=1), time.min, zone).astimezone(timezone.utc)
        if f.date_to else None
    )
    return start, end


def _query(f: AuditFilters) -> Select:
    actor = aliased(User)
    q = (
        select(
            AuditEvent,
            actor.full_name.label("actor_name"),
            actor.email.label("actor_email"),
            Institution.name.label("institution_name"),
            Institution.time_zone.label("institution_tz"),
        )
        .outerjoin(actor, actor.id == AuditEvent.actor_user_id)
        .outerjoin(Institution, Institution.id == AuditEvent.institution_id)
    )
    if f.institution_id is not None:
        q = q.where(AuditEvent.institution_id == f.institution_id)
    if f.action:
        if f.action.endswith("."):
            q = q.where(AuditEvent.event_type.startswith(f.action, autoescape=True))
        else:
            q = q.where(AuditEvent.event_type == f.action)
    if f.actor_user_id is not None:
        q = q.where(AuditEvent.actor_user_id == f.actor_user_id)
    start, end = _bounds(f)
    if start is not None:
        q = q.where(AuditEvent.created_at >= start)
    if end is not None:
        q = q.where(AuditEvent.created_at < end)
    return q


def _row(r) -> dict:
    ev: AuditEvent = r[0]
    created = ev.created_at if ev.created_at.tzinfo else ev.created_at.replace(tzinfo=timezone.utc)
    detail = redact(ev.detail) if ev.detail else None
    reason = detail.get("reason") if isinstance(detail, dict) else None
    return {
        "id": ev.id,
        "created_at": created.isoformat(),
        "time_zone": r.institution_tz or "UTC",
        "event_type": ev.event_type,
        "actor_user_id": ev.actor_user_id,
        "actor_name": r.actor_name if ev.actor_user_id else None,
        "actor_email": r.actor_email if ev.actor_user_id else None,
        "institution_id": ev.institution_id,
        "institution_name": r.institution_name,
        "target": ev.target,
        "reason": reason if isinstance(reason, str) else None,
        "detail": detail,
        "ip": ev.ip,
    }


async def list_events(session: AsyncSession, f: AuditFilters, page: int = 1) -> dict:
    q = _query(f)
    total = await session.scalar(select(func.count()).select_from(q.order_by(None).subquery()))
    page = max(page, 1)
    rows = await session.execute(
        q.order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
        .offset((page - 1) * PAGE_SIZE)
        .limit(PAGE_SIZE)
    )
    return {
        "items": [_row(r) for r in rows],
        "total": total or 0,
        "page": page,
        "page_size": PAGE_SIZE,
    }


async def export_rows(session: AsyncSession, f: AuditFilters) -> list[dict]:
    rows = await session.execute(
        _query(f).order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc()).limit(EXPORT_MAX_ROWS)
    )
    return [_row(r) for r in rows]


async def event_types(session: AsyncSession, institution_id: int | None) -> list[str]:
    q = select(AuditEvent.event_type).distinct()
    if institution_id is not None:
        q = q.where(AuditEvent.institution_id == institution_id)
    return sorted((await session.execute(q)).scalars().all())


async def actors(session: AsyncSession, institution_id: int | None) -> list[dict]:
    q = (
        select(User.id, User.full_name, User.email)
        .join(AuditEvent, AuditEvent.actor_user_id == User.id)
        .distinct()
    )
    if institution_id is not None:
        q = q.where(AuditEvent.institution_id == institution_id)
    rows = (await session.execute(q.order_by(User.full_name))).all()
    return [{"id": r.id, "full_name": r.full_name, "email": r.email} for r in rows]


def _cell(value) -> str:
    text = "" if value is None else str(value)
    # A cell starting with = + - @ would run as a formula in a spreadsheet.
    return "'" + text if text.startswith(_FORMULA_START) else text


def to_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["time_local", "time_zone", "time_utc", "action", "actor", "actor_email",
                "institution", "target", "reason", "details", "ip"])
    for r in rows:
        utc = datetime.fromisoformat(r["created_at"])
        local = utc.astimezone(ZoneInfo(r["time_zone"]))
        details = r["detail"] or {}
        extra = "; ".join(f"{k}={v}" for k, v in details.items() if k != "reason") if isinstance(details, dict) else str(details)
        w.writerow([_cell(v) for v in (
            local.strftime("%Y-%m-%d %H:%M:%S"), r["time_zone"], utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
            r["event_type"], r["actor_name"] or ("System" if r["actor_user_id"] is None else ""),
            r["actor_email"], r["institution_name"], r["target"], r["reason"], extra, r["ip"],
        )])
    return buf.getvalue()


# --- Retention (owner decision 2026-12-22: keep the last 6 months) ---------
PURGE_BATCH = 5000
_last_purge: datetime | None = None


def retention_cutoff(now: datetime, months: int) -> datetime:
    """The same day and time `months` calendar months earlier (day clamped)."""
    year, month = divmod(now.year * 12 + (now.month - 1) - months, 12)
    month += 1
    for day in (now.day, 30, 29, 28):
        try:
            return now.replace(year=year, month=month, day=day)
        except ValueError:
            continue
    raise ValueError("unreachable")


async def purge_old_events(maker, now: datetime, *, force: bool = False) -> int:
    """Delete audit events older than the retention window, at most once a day
    per instance, in batches. Records one `audit.purged` event with the count."""
    global _last_purge
    from sqlalchemy import delete

    from app.config import get_settings

    months = get_settings().audit_retention_months
    if months <= 0:
        return 0
    if not force and _last_purge is not None and now - _last_purge < timedelta(days=1):
        return 0
    _last_purge = now
    cutoff = retention_cutoff(now, months)
    total = 0
    while True:
        async with maker() as session:
            ids = (await session.scalars(
                select(AuditEvent.id).where(AuditEvent.created_at < cutoff).limit(PURGE_BATCH)
            )).all()
            if not ids:
                break
            await session.execute(delete(AuditEvent).where(AuditEvent.id.in_(ids)))
            await session.commit()
            total += len(ids)
            if len(ids) < PURGE_BATCH:
                break
    if total:
        from app.services.auth_service import record_audit

        async with maker() as session:
            await record_audit(session, "audit.purged", detail={
                "deleted": total, "older_than": cutoff.isoformat(), "retention_months": months,
            })
            await session.commit()
    return total

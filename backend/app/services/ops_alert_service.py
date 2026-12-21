"""Exam-time error-rate alert (US-56).

Every API instance counts requests and server errors (5xx) per minute in
memory (``app.observability.metrics``). ``run_ops_tick`` adds those counts to
``api_minute_stats`` (one row per minute, summed over instances), then checks:
while an exam is live, if each of the last ``ALERT_WINDOW_MINUTES`` complete
minutes had an error rate above ``ALERT_ERROR_RATE`` and together at least
``ALERT_MIN_REQUESTS`` requests, the named owner (``ALERT_OWNER_EMAIL`` and/or
``ALERT_WEBHOOK_URL``) is alerted once per ``ALERT_COOLDOWN_MINUTES``. The
alert holds counts only, never names, emails or answers.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import and_, delete, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import get_settings
from app.email import send_email
from app.email.providers import EmailMessage
from app.models import ApiMinuteStat, Exam, ExamStatus, OpsAlert
from app.observability import metrics

logger = logging.getLogger("masterminds.ops")

KIND = "exam_error_rate"
RETENTION = timedelta(days=2)
_LOCK_ID = 56_000_056  # pg advisory lock for the alert check

_sessionmaker: async_sessionmaker[AsyncSession] | None = None


def use_sessionmaker(maker: async_sessionmaker[AsyncSession] | None) -> None:
    """Point the ops loop at another database (tests)."""
    global _sessionmaker
    _sessionmaker = maker


def _maker() -> async_sessionmaker[AsyncSession]:
    if _sessionmaker is not None:
        return _sessionmaker
    from app.db import SessionLocal

    return SessionLocal


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


async def flush_minutes(session: AsyncSession, rows: dict[datetime, tuple[int, int]]) -> None:
    """Add per-minute counts to the shared table (upsert, safe across instances)."""
    if not rows:
        return
    dialect = session.bind.dialect.name
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert
    for minute, (req, err) in sorted(rows.items()):
        stmt = insert(ApiMinuteStat).values(minute=minute, requests=req, errors=err)
        stmt = stmt.on_conflict_do_update(
            index_elements=[ApiMinuteStat.minute],
            set_={
                "requests": ApiMinuteStat.requests + stmt.excluded.requests,
                "errors": ApiMinuteStat.errors + stmt.excluded.errors,
            },
        )
        await session.execute(stmt)


async def live_exam_count(session: AsyncSession, now: datetime) -> int:
    """Exams being sat right now (status live, or scheduled and inside the window)."""
    return int((await session.execute(
        select(func.count()).select_from(Exam).where(
            or_(
                Exam.status == ExamStatus.live.value,
                and_(
                    Exam.status == ExamStatus.scheduled.value,
                    Exam.start_at <= now,
                    Exam.end_at > now,
                ),
            )
        )
    )).scalar_one())


async def window_stats(session: AsyncSession, now: datetime) -> list[tuple[datetime, int, int]]:
    """The last N complete minutes, oldest first; missing minutes count as zero."""
    s = get_settings()
    current = now.replace(second=0, microsecond=0)
    minutes = [current - timedelta(minutes=i) for i in range(s.alert_window_minutes, 0, -1)]
    found = {
        _aware(r.minute): (r.requests, r.errors)
        for r in (await session.execute(
            select(ApiMinuteStat).where(ApiMinuteStat.minute >= minutes[0], ApiMinuteStat.minute < current)
        )).scalars()
    }
    return [(m, *found.get(m, (0, 0))) for m in minutes]


def breached(stats: list[tuple[datetime, int, int]]) -> bool:
    s = get_settings()
    total = sum(r for _, r, _ in stats)
    if total < s.alert_min_requests:
        return False
    return all(req > 0 and err / req > s.alert_error_rate for _, req, err in stats)


def _message(detail: dict) -> str:
    pct = detail["error_rate"] * 100
    return (
        f"MasterMinds API error rate is {pct:.1f}% over the last {detail['window_minutes']} minutes "
        f"({detail['errors']} server errors in {detail['requests']} requests) while "
        f"{detail['live_exams']} exam(s) are live. Check the error tracker and logs "
        "(search by request ID) now."
    )


async def _deliver(detail: dict) -> bool:
    s = get_settings()
    text_body = _message(detail)
    delivered = False
    if s.alert_owner_email:
        msg = EmailMessage(
            to=s.alert_owner_email,
            subject=f"[MasterMinds] API errors {detail['error_rate'] * 100:.1f}% during a live exam",
            text=text_body + "\n\nYou get this at most once every "
            f"{s.alert_cooldown_minutes} minutes while it continues.",
        )
        delivered = await send_email(msg, kind="ops_alert") or delivered
    if s.alert_webhook_url:
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.post(s.alert_webhook_url, json={"text": text_body, "detail": detail})
            if resp.status_code < 300:
                delivered = True
            else:
                logger.warning("ops alert webhook answered %s", resp.status_code)
        except httpx.HTTPError as exc:
            logger.warning("ops alert webhook failed: %s", type(exc).__name__)
    if not delivered:
        logger.error("ops alert not delivered (no owner configured or delivery failed): %s", text_body)
    return delivered


async def check_alert(session: AsyncSession, now: datetime) -> OpsAlert | None:
    """Fire the exam error-rate alert if due. Caller commits."""
    s = get_settings()
    if session.bind.dialect.name == "postgresql":
        await session.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": _LOCK_ID})
    live = await live_exam_count(session, now)
    if not live:
        return None
    stats = await window_stats(session, now)
    if not breached(stats):
        return None
    last = (await session.execute(
        select(func.max(OpsAlert.fired_at)).where(OpsAlert.kind == KIND)
    )).scalar_one_or_none()
    if last is not None and _aware(last) > now - timedelta(minutes=s.alert_cooldown_minutes):
        return None
    requests = sum(r for _, r, _ in stats)
    errors = sum(e for _, _, e in stats)
    detail = {
        "window_minutes": s.alert_window_minutes,
        "requests": requests,
        "errors": errors,
        "error_rate": round(errors / requests, 4),
        "live_exams": live,
        "threshold": s.alert_error_rate,
    }
    alert = OpsAlert(kind=KIND, fired_at=now, detail=detail, delivered=False)
    session.add(alert)
    await session.flush()
    return alert


async def run_ops_tick(
    now: datetime | None = None,
    maker: async_sessionmaker[AsyncSession] | None = None,
) -> dict:
    """Flush this instance's minute counts, sweep old rows, check the alert."""
    now = now or _utcnow()
    maker = maker or _maker()
    rows = metrics.drain_minutes()
    try:
        async with maker() as session:
            await flush_minutes(session, rows)
            await session.execute(delete(ApiMinuteStat).where(ApiMinuteStat.minute < now - RETENTION))
            await session.commit()
    except Exception:
        metrics.restore_minutes(rows)
        raise
    async with maker() as session:
        alert = await check_alert(session, now)
        await session.commit()
        alert_id = alert.id if alert else None
        detail = dict(alert.detail) if alert else None
    delivered = False
    if detail is not None:
        delivered = await _deliver(detail)
        async with maker() as session:
            row = await session.get(OpsAlert, alert_id)
            if row is not None:
                row.delivered = delivered
                await session.commit()
    return {"flushed_minutes": len(rows), "alert": detail, "delivered": delivered}


async def run_forever(interval_seconds: float) -> None:
    """Background loop for one API instance; cancelled on shutdown."""
    while True:
        await asyncio.sleep(interval_seconds)
        try:
            await run_ops_tick()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("ops tick failed")

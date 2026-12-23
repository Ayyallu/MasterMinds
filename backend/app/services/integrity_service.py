"""US-18 (gap #10): integrity signals recorded during attempts.

Evidence for human review only: nothing here changes a score or an attempt.
Only College Admins (and the Super Admin) see the signals.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AttemptIntegrityEvent, AttemptStatus, ExamAttempt, InstitutionMembership, User
from app.services.auth_service import AuthError

MIN_SECONDS = 3            # shorter tab switches are not recorded (spec: "more than 3 seconds")
MAX_SECONDS = 6 * 3600
MAX_PER_ATTEMPT = 500
LATE_GRACE = timedelta(minutes=10)  # events queued offline may arrive just after submit
CLIENT_ID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


async def record_device(session: AsyncSession, attempt: ExamAttempt, ip: str | None, user_agent: str | None) -> None:
    """Record where the attempt was started or resumed from, when it differs from the last record."""
    ua = (user_agent or "")[:255] or None
    ip = (ip or "")[:64] or None
    last = await session.scalar(
        select(AttemptIntegrityEvent)
        .where(AttemptIntegrityEvent.attempt_id == attempt.id, AttemptIntegrityEvent.kind == "device")
        .order_by(AttemptIntegrityEvent.id.desc())
        .limit(1)
    )
    if last is not None and last.ip == ip and last.user_agent == ua:
        return
    session.add(AttemptIntegrityEvent(attempt_id=attempt.id, institution_id=attempt.institution_id,
                                      kind="device", occurred_at=_utcnow(), ip=ip, user_agent=ua))
    await session.flush()


async def record_client_events(session: AsyncSession, student_user_id: int, attempt_id: int, events: list) -> int:
    """Store "left exam tab" events reported by the student's browser; returns how many were new."""
    attempt = await session.get(ExamAttempt, attempt_id)
    if attempt is None or attempt.student_user_id != student_user_id:
        raise AuthError("Attempt not found", 404)
    now = _utcnow()
    if attempt.status != AttemptStatus.in_progress.value:
        ended = _aware(attempt.submitted_at) or _aware(attempt.deadline_at)
        if ended is None or now > ended + LATE_GRACE:
            raise AuthError("This attempt has ended", 409)
    started = _aware(attempt.started_at)
    existing = set((await session.execute(
        select(AttemptIntegrityEvent.client_event_id).where(
            AttemptIntegrityEvent.attempt_id == attempt.id,
            AttemptIntegrityEvent.client_event_id.is_not(None),
        )
    )).scalars().all())
    room = MAX_PER_ATTEMPT - await session.scalar(
        select(func.count()).select_from(AttemptIntegrityEvent).where(AttemptIntegrityEvent.attempt_id == attempt.id)
    )
    added = 0
    for ev in events:
        if added >= room:
            break
        if ev.client_event_id in existing or ev.duration_seconds < MIN_SECONDS:
            continue
        at = _aware(ev.started_at)
        if at < started - timedelta(minutes=1) or at > now + timedelta(minutes=1):
            continue
        session.add(AttemptIntegrityEvent(
            attempt_id=attempt.id, institution_id=attempt.institution_id, kind=ev.kind,
            occurred_at=at, duration_seconds=min(ev.duration_seconds, MAX_SECONDS),
            client_event_id=ev.client_event_id,
        ))
        existing.add(ev.client_event_id)
        added += 1
    await session.flush()
    return added


async def counts_for_exam(session: AsyncSession, exam_id: int) -> dict[int, int]:
    """Tab-leaving events per attempt of an exam (device records are not counted)."""
    res = await session.execute(
        select(AttemptIntegrityEvent.attempt_id, func.count())
        .join(ExamAttempt, ExamAttempt.id == AttemptIntegrityEvent.attempt_id)
        .where(ExamAttempt.exam_id == exam_id, AttemptIntegrityEvent.kind == "left_tab")
        .group_by(AttemptIntegrityEvent.attempt_id)
    )
    return {aid: n for aid, n in res.all()}


async def timeline(session: AsyncSession, institution_id: int, attempt_id: int) -> dict:
    attempt = await session.get(ExamAttempt, attempt_id)
    if attempt is None or attempt.institution_id != institution_id:
        raise AuthError("Attempt not found", 404)
    name, roll = (await session.execute(
        select(User.full_name, InstitutionMembership.register_number)
        .outerjoin(InstitutionMembership, (InstitutionMembership.user_id == User.id)
                   & (InstitutionMembership.institution_id == institution_id))
        .where(User.id == attempt.student_user_id)
    )).one()
    rows = (await session.execute(
        select(AttemptIntegrityEvent).where(AttemptIntegrityEvent.attempt_id == attempt_id)
        .order_by(AttemptIntegrityEvent.occurred_at, AttemptIntegrityEvent.id)
    )).scalars().all()
    events = [{"kind": e.kind, "at": _aware(e.occurred_at).isoformat(), "duration_seconds": e.duration_seconds,
               "ip": e.ip, "user_agent": e.user_agent} for e in rows]
    left = [e for e in events if e["kind"] == "left_tab"]
    return {
        "attempt_id": attempt.id, "exam_id": attempt.exam_id, "student_user_id": attempt.student_user_id,
        "student_name": name, "register_number": roll,
        "started_at": _aware(attempt.started_at).isoformat(),
        "submitted_at": _aware(attempt.submitted_at).isoformat() if attempt.submitted_at else None,
        "left_tab_count": len(left), "left_tab_seconds": sum(e["duration_seconds"] or 0 for e in left),
        "devices": len({(e["ip"], e["user_agent"]) for e in events if e["kind"] == "device"}),
        "events": events,
    }

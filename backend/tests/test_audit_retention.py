"""Owner decision: the audit log keeps the last 6 months."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.models import AuditEvent
from app.services import audit_service

NOW = datetime(2026, 12, 22, 10, 0, tzinfo=timezone.utc)


def test_cutoff_is_six_calendar_months_back():
    assert audit_service.retention_cutoff(NOW, 6) == datetime(2026, 6, 22, 10, 0, tzinfo=timezone.utc)
    aug31 = datetime(2026, 8, 31, tzinfo=timezone.utc)
    assert audit_service.retention_cutoff(aug31, 6) == datetime(2026, 2, 28, tzinfo=timezone.utc)
    jan = datetime(2027, 1, 15, tzinfo=timezone.utc)
    assert audit_service.retention_cutoff(jan, 6) == datetime(2026, 7, 15, tzinfo=timezone.utc)


async def test_old_events_are_deleted_and_the_purge_is_recorded(sessionmaker, monkeypatch):
    monkeypatch.setattr(audit_service, "PURGE_BATCH", 2)
    async with sessionmaker() as s:
        for days in (400, 300, 200, 190, 100, 1):
            s.add(AuditEvent(event_type=f"test.{days}", created_at=NOW - timedelta(days=days)))
        await s.commit()

    deleted = await audit_service.purge_old_events(sessionmaker, NOW, force=True)
    assert deleted == 4
    async with sessionmaker() as s:
        left = sorted((await s.scalars(select(AuditEvent.event_type))).all())
    assert left == ["audit.purged", "test.1", "test.100"]

    # At most once a day per instance unless forced.
    assert await audit_service.purge_old_events(sessionmaker, NOW + timedelta(hours=1)) == 0


async def test_zero_months_keeps_everything(sessionmaker, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "audit_retention_months", 0)
    async with sessionmaker() as s:
        s.add(AuditEvent(event_type="test.old", created_at=NOW - timedelta(days=900)))
        await s.commit()
    assert await audit_service.purge_old_events(sessionmaker, NOW, force=True) == 0

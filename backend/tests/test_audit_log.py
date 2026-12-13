"""US-08: audit log viewer and export."""
from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.models import AuditEvent, Institution, RoleName


async def _headers(client, email, password="Password123!"):
    r = await client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
async def world(factory, sessionmaker):
    a = await factory.institution("AUA", name="Alpha Academy")
    b = await factory.institution("AUB", name="Beta College")
    async with sessionmaker() as s:
        inst = await s.get(Institution, a.id)
        inst.time_zone = "Asia/Kolkata"
        await s.commit()
    admin_a = await factory.user(email="audit_a@example.com", full_name="Asha Admin",
                                 role=RoleName.institution_admin, institution=a)
    await factory.user(email="audit_b@example.com", role=RoleName.institution_admin, institution=b)
    teacher = await factory.user(email="audit_t@example.com", full_name="Tom Teacher",
                                 role=RoleName.teacher, institution=a)
    await factory.user(email="audit_root@example.com", is_super_admin=True)
    now = datetime.now(timezone.utc)
    async with sessionmaker() as s:
        s.add_all([
            AuditEvent(event_type="score.corrected", institution_id=a.id, actor_user_id=admin_a.id,
                       target="attempt:7", detail={"awarded": 8, "reason": "Marking error on Q3"},
                       created_at=now - timedelta(days=2)),
            AuditEvent(event_type="score.corrected", institution_id=a.id, actor_user_id=admin_a.id,
                       target="attempt:3", detail={"awarded": 5, "reason": "Old fix"},
                       created_at=now - timedelta(days=45)),
            AuditEvent(event_type="exam.created", institution_id=a.id, actor_user_id=teacher.id,
                       target="exam:1", created_at=now - timedelta(days=1)),
            AuditEvent(event_type="results.published", institution_id=a.id, actor_user_id=None,
                       target="exam:1", detail={"automatic": True}, created_at=now - timedelta(hours=1)),
            AuditEvent(event_type="score.corrected", institution_id=b.id, actor_user_id=None,
                       target="attempt:99", detail={"reason": "Beta secret matter"},
                       created_at=now - timedelta(days=1)),
            AuditEvent(event_type="exam.created", institution_id=a.id, actor_user_id=teacher.id,
                       target="=HYPERLINK(\"http://evil\")",
                       detail={"reset_token": "abc123", "nested": {"password": "pw"}, "ok": 1},
                       created_at=now - timedelta(minutes=5)),
        ])
        await s.commit()
    return a, b, admin_a, teacher


async def test_filter_by_action_and_last_30_days(client, world):
    a, _, admin_a, _ = world
    h = await _headers(client, "audit_a@example.com")
    since = (datetime.now(timezone.utc) - timedelta(days=30)).date().isoformat()
    r = await client.get(f"/institutions/{a.id}/audit-events?action=score.corrected&date_from={since}", headers=h)
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 1 and body["page_size"] == 50 and body["time_zone"] == "Asia/Kolkata"
    [ev] = body["items"]
    assert ev["actor_name"] == "Asha Admin" and ev["target"] == "attempt:7"
    assert ev["reason"] == "Marking error on Q3" and ev["time_zone"] == "Asia/Kolkata"


async def test_newest_first_and_category_and_actor_filters(client, world):
    a, _, _, teacher = world
    h = await _headers(client, "audit_a@example.com")
    items = (await client.get(f"/institutions/{a.id}/audit-events", headers=h)).json()["items"]
    times = [i["created_at"] for i in items]
    assert times == sorted(times, reverse=True)
    assert items[0]["event_type"] == "exam.created"
    system = next(i for i in items if i["event_type"] == "results.published")
    assert system["actor_user_id"] is None and system["actor_name"] is None
    exams = (await client.get(f"/institutions/{a.id}/audit-events?action=exam.", headers=h)).json()
    assert {i["event_type"] for i in exams["items"]} == {"exam.created"}
    by_t = (await client.get(f"/institutions/{a.id}/audit-events?actor_user_id={teacher.id}", headers=h)).json()
    assert by_t["total"] == 2


async def test_pagination_50_per_page(client, world, sessionmaker):
    a, *_ = world
    async with sessionmaker() as s:
        s.add_all([AuditEvent(event_type="bulk.event", institution_id=a.id, target=str(i)) for i in range(60)])
        await s.commit()
    h = await _headers(client, "audit_a@example.com")
    p1 = (await client.get(f"/institutions/{a.id}/audit-events?action=bulk.event", headers=h)).json()
    p2 = (await client.get(f"/institutions/{a.id}/audit-events?action=bulk.event&page=2", headers=h)).json()
    assert p1["total"] == 60 and len(p1["items"]) == 50 and len(p2["items"]) == 10


async def test_tenant_isolation(client, world):
    a, b, _, _ = world
    h = await _headers(client, "audit_a@example.com")
    mine = (await client.get(f"/institutions/{a.id}/audit-events", headers=h)).json()["items"]
    assert all(i["institution_id"] == a.id for i in mine)
    assert "Beta secret matter" not in str(mine)
    for path in ("audit-events", "audit-events.csv", "audit-events/filters"):
        assert (await client.get(f"/institutions/{b.id}/{path}", headers=h)).status_code == 403
    assert (await client.get("/admin/audit-events", headers=h)).status_code == 403


async def test_teachers_cannot_view(client, world):
    a, *_ = world
    h = await _headers(client, "audit_t@example.com")
    assert (await client.get(f"/institutions/{a.id}/audit-events", headers=h)).status_code == 403


async def test_export_csv_filtered_redacted_and_formula_safe(client, world, sessionmaker):
    a, _, admin_a, _ = world
    h = await _headers(client, "audit_a@example.com")
    r = await client.get(f"/institutions/{a.id}/audit-events.csv?action=exam.created", headers=h)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert len(rows) == 2 and {x["action"] for x in rows} == {"exam.created"}
    assert "abc123" not in r.text and "pw" not in r.text.split("ip")[-1]
    assert "[redacted]" in r.text
    evil = next(x for x in rows if "HYPERLINK" in x["target"])
    assert evil["target"].startswith("'=")
    # Local time is shown in the institution's zone next to UTC.
    assert all(x["time_zone"] == "Asia/Kolkata" for x in rows)
    async with sessionmaker() as s:
        ex = (await s.execute(select(AuditEvent).where(AuditEvent.event_type == "audit.exported"))).scalar_one()
    assert ex.actor_user_id == admin_a.id and ex.institution_id == a.id and ex.detail["rows"] == 2


async def test_json_view_redacts_detail(client, world):
    a, *_ = world
    h = await _headers(client, "audit_a@example.com")
    items = (await client.get(f"/institutions/{a.id}/audit-events?action=exam.created", headers=h)).json()["items"]
    leaky = next(i for i in items if i["detail"])
    assert leaky["detail"] == {"reset_token": "[redacted]", "nested": {"password": "[redacted]"}, "ok": 1}


async def test_super_admin_platform_view_filters_and_is_audited(client, world, sessionmaker):
    a, b, _, _ = world
    h = await _headers(client, "audit_root@example.com")
    allr = (await client.get("/admin/audit-events?action=score.corrected", headers=h)).json()
    assert allr["total"] == 3 and allr["time_zone"] == "UTC"
    assert {i["institution_name"] for i in allr["items"]} == {"Alpha Academy", "Beta College"}
    only_b = (await client.get(f"/admin/audit-events?institution_id={b.id}", headers=h)).json()
    assert {i["institution_id"] for i in only_b["items"]} == {b.id}
    csv_r = await client.get(f"/admin/audit-events.csv?institution_id={a.id}", headers=h)
    assert csv_r.status_code == 200
    async with sessionmaker() as s:
        seen = (await s.execute(select(AuditEvent).where(AuditEvent.event_type.in_(["audit.viewed", "audit.exported"])))).scalars().all()
    kinds = sorted((e.event_type, e.institution_id or 0) for e in seen)
    assert kinds == [("audit.exported", a.id), ("audit.viewed", 0), ("audit.viewed", b.id)]
    assert all(e.detail["scope"] == "platform" for e in seen)


async def test_date_range_uses_institution_time_zone(client, world, sessionmaker):
    a, *_ = world
    # 2026-03-10 23:30 in Kolkata is 18:00 UTC the same day; 00:30 next day is 19:00 UTC.
    async with sessionmaker() as s:
        s.add_all([
            AuditEvent(event_type="tz.check", institution_id=a.id, target="late-on-10th",
                       created_at=datetime(2026, 3, 10, 18, 0, tzinfo=timezone.utc)),
            AuditEvent(event_type="tz.check", institution_id=a.id, target="early-on-11th",
                       created_at=datetime(2026, 3, 10, 19, 0, tzinfo=timezone.utc)),
        ])
        await s.commit()
    h = await _headers(client, "audit_a@example.com")
    day10 = (await client.get(f"/institutions/{a.id}/audit-events?action=tz.check&date_from=2026-03-10&date_to=2026-03-10", headers=h)).json()
    assert [i["target"] for i in day10["items"]] == ["late-on-10th"]
    bad = await client.get(f"/institutions/{a.id}/audit-events?date_from=2026-03-11&date_to=2026-03-10", headers=h)
    assert bad.status_code == 422


async def test_filter_options(client, world):
    a, *_ = world
    h = await _headers(client, "audit_a@example.com")
    f = (await client.get(f"/institutions/{a.id}/audit-events/filters", headers=h)).json()
    assert "score.corrected" in f["actions"] and "exam.created" in f["actions"]
    assert {x["full_name"] for x in f["actors"]} == {"Asha Admin", "Tom Teacher"}

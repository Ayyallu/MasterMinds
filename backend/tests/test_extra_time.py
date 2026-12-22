"""US-17 (gap #7): per-student extra time."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.models import AuditEvent, ClassGroup, Enrollment, EnrollmentStatus, ExamAttempt, RoleName
from app.services import scheduler_service
from tests.test_scoring import _approved_mcq, _headers


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(s: str) -> datetime:
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


@pytest.fixture
async def env(client, factory, sessionmaker):
    inst = await factory.institution("XT")
    await factory.user(email="xtadmin@example.com", role=RoleName.institution_admin, institution=inst)
    await factory.user(email="xtfac@example.com", role=RoleName.teacher, institution=inst)
    a = await factory.user(email="xta@example.com", role=RoleName.student, institution=inst)
    b = await factory.user(email="xtb@example.com", role=RoleName.student, institution=inst)
    async with sessionmaker() as s:
        cg = ClassGroup(institution_id=inst.id, name="C", kind="class")
        s.add(cg)
        await s.flush()
        for stu in (a, b):
            s.add(Enrollment(institution_id=inst.id, student_user_id=stu.id, class_group_id=cg.id,
                             status=EnrollmentStatus.active.value))
        await s.commit()
        cg_id = cg.id
    await _approved_mcq(sessionmaker, inst.id, 2)
    admin = await _headers(client, "xtadmin@example.com")
    return {"inst": inst, "cg": cg_id, "a": a, "b": b, "admin": admin, "base": f"/institutions/{inst.id}"}


async def _exam(client, env, *, start, end, rule="manual"):
    base, admin = env["base"], env["admin"]
    r = await client.post(f"{base}/exams", json={
        "title": "T", "class_group_id": env["cg"], "duration_minutes": 60, "result_release_rule": rule,
        "distribution": [{"type": "single_mcq", "count": 2}]}, headers=admin)
    eid = r.json()["id"]
    await client.post(f"{base}/exams/{eid}/submit", headers=admin)
    await client.post(f"{base}/exams/{eid}/approve", headers=admin)
    r = await client.post(f"{base}/exams/{eid}/schedule",
                          json={"start_at": _iso(start), "end_at": _iso(end)}, headers=admin)
    assert r.status_code == 200, r.text
    return eid


async def test_extra_time_lengthens_the_attempt(client, env):
    base, admin = env["base"], env["admin"]
    now = datetime.now(timezone.utc)
    eid = await _exam(client, env, start=now - timedelta(minutes=5), end=now + timedelta(hours=5))
    # All exams +10%, this exam +25%: the exam-specific one wins.
    r = await client.put(f"{base}/accommodations", json={"student_user_id": env["a"].id, "extra_percent": 10},
                         headers=admin)
    assert r.status_code == 200, r.text
    r = await client.put(f"{base}/accommodations",
                         json={"student_user_id": env["a"].id, "exam_id": eid, "extra_percent": 25}, headers=admin)
    assert r.json()["exam_title"] == "T" and r.json()["extra_percent"] == 25

    sa = await _headers(client, "xta@example.com")
    sb = await _headers(client, "xtb@example.com")
    ra = (await client.post(f"/exams/{eid}/attempts/start", headers=sa)).json()
    rb = (await client.post(f"/exams/{eid}/attempts/start", headers=sb)).json()
    assert 74 * 60 <= ra["seconds_remaining"] <= 75 * 60
    assert 59 * 60 <= rb["seconds_remaining"] <= 60 * 60
    assert _parse(ra["deadline_at"]) - _parse(ra["started_at"]) == timedelta(minutes=75)

    listed = (await client.get(f"{base}/accommodations?exam_id={eid}", headers=admin)).json()
    assert sorted(x["extra_percent"] for x in listed) == [10, 25]


async def test_window_end_stops_others_but_not_extra_time(client, env, sessionmaker):
    base, admin = env["base"], env["admin"]
    now = datetime.now(timezone.utc)
    end = now + timedelta(minutes=20)
    eid = await _exam(client, env, start=now - timedelta(minutes=10), end=end, rule="after_close")
    await client.put(f"{base}/accommodations", json={"student_user_id": env["a"].id, "extra_percent": 25},
                     headers=admin)
    sa = await _headers(client, "xta@example.com")
    sb = await _headers(client, "xtb@example.com")
    ra = (await client.post(f"/exams/{eid}/attempts/start", headers=sa)).json()
    await client.post(f"/exams/{eid}/attempts/start", headers=sb)
    # A: min(start + 75, end + 15) = end + 15.  B: capped at end.
    assert abs((_parse(ra["deadline_at"]) - (end + timedelta(minutes=15))).total_seconds()) < 2

    await scheduler_service.run_tick(now=end + timedelta(minutes=1), maker=sessionmaker)
    async with sessionmaker() as s:
        status = dict((await s.execute(select(ExamAttempt.student_user_id, ExamAttempt.status)
                                       .where(ExamAttempt.exam_id == eid))).all())
    assert status == {env["a"].id: "in_progress", env["b"].id: "submitted"}
    exam = (await client.get(f"{base}/exams/{eid}", headers=admin)).json()
    assert exam["status"] == "closed" and exam["results_published"] is False

    await scheduler_service.run_tick(now=end + timedelta(minutes=16), maker=sessionmaker)
    async with sessionmaker() as s:
        status = dict((await s.execute(select(ExamAttempt.student_user_id, ExamAttempt.status)
                                       .where(ExamAttempt.exam_id == eid))).all())
    assert status[env["a"].id] == "submitted"
    # Results publish once the last extended attempt has ended.
    await scheduler_service.run_tick(now=end + timedelta(minutes=17), maker=sessionmaker)
    exam = (await client.get(f"{base}/exams/{eid}", headers=admin)).json()
    assert exam["results_published"] is True


async def test_manual_publish_waits_for_extra_time(client, env, sessionmaker):
    base, admin = env["base"], env["admin"]
    now = datetime.now(timezone.utc)
    end = now + timedelta(minutes=20)
    eid = await _exam(client, env, start=now - timedelta(minutes=10), end=end)
    await client.put(f"{base}/accommodations", json={"student_user_id": env["a"].id, "extra_percent": 50},
                     headers=admin)
    sa = await _headers(client, "xta@example.com")
    await client.post(f"/exams/{eid}/attempts/start", headers=sa)
    await scheduler_service.run_tick(now=end + timedelta(minutes=1), maker=sessionmaker)
    r = await client.post(f"{base}/exams/{eid}/publish-results", headers=admin)
    assert r.status_code == 409
    assert r.json()["detail"].startswith("Some students are still writing with extra time")


async def test_only_admins_and_validation(client, env, factory):
    base, admin = env["base"], env["admin"]
    fac = await _headers(client, "xtfac@example.com")
    assert (await client.get(f"{base}/accommodations", headers=fac)).status_code == 403
    r = await client.put(f"{base}/accommodations", json={"student_user_id": env["a"].id, "extra_percent": 25},
                         headers=fac)
    assert r.status_code == 403
    r = await client.put(f"{base}/accommodations", json={"student_user_id": env["a"].id, "extra_percent": 0},
                         headers=admin)
    assert r.status_code == 422 and "Enter extra time between 1 and 200 percent" in r.text
    staff = await factory.user(email="xtstaff@example.com", role=RoleName.teacher, institution=env["inst"])
    r = await client.put(f"{base}/accommodations", json={"student_user_id": staff.id, "extra_percent": 25},
                         headers=admin)
    assert r.status_code == 422 and r.json()["detail"] == "Choose an active student of this college"

    row = (await client.put(f"{base}/accommodations", json={"student_user_id": env["a"].id, "extra_percent": 25},
                            headers=admin)).json()
    again = await client.put(f"{base}/accommodations", json={"student_user_id": env["a"].id, "extra_percent": 30},
                             headers=admin)
    assert again.json()["id"] == row["id"]  # one all-exams row per student
    assert (await client.delete(f"{base}/accommodations/{row['id']}", headers=admin)).status_code == 204
    assert (await client.get(f"{base}/accommodations", headers=admin)).json() == []
    other = await factory.institution("XU")
    await factory.user(email="xuadmin@example.com", role=RoleName.institution_admin, institution=other)
    oh = await _headers(client, "xuadmin@example.com")
    r = await client.put(f"/institutions/{other.id}/accommodations",
                         json={"student_user_id": env["a"].id, "extra_percent": 25}, headers=oh)
    assert r.status_code == 422


async def test_changes_are_audited(client, env, sessionmaker):
    base, admin = env["base"], env["admin"]
    row = (await client.put(f"{base}/accommodations", json={"student_user_id": env["a"].id, "extra_percent": 25},
                            headers=admin)).json()
    await client.delete(f"{base}/accommodations/{row['id']}", headers=admin)
    async with sessionmaker() as s:
        events = (await s.execute(select(AuditEvent.event_type, AuditEvent.detail).where(
            AuditEvent.event_type.like("accommodation.%")).order_by(AuditEvent.id))).all()
    assert [e for e, _ in events] == ["accommodation.set", "accommodation.removed"]
    assert events[0][1]["extra_percent"] == 25

"""Gap #1 (2026-12-22): exam, result, review and registration emails via the outbox."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.email import set_email_provider
from app.email.providers import CapturingProvider
from app.models import Exam, InstitutionMembership, Notification, RoleName, User, UserStatus
from app.services import notification_service, scheduler_service

from tests.test_exam_scheduler import _end_window
from tests.test_questions import _single_mcq
from tests.test_scoring import _complete_attempt, _headers, _set_rule, scored_env  # noqa: F401


@pytest.fixture
def outbox():
    box = CapturingProvider()
    set_email_provider(box)
    return box


async def _rows(sessionmaker, kind=None):
    async with sessionmaker() as s:
        stmt = select(Notification).order_by(Notification.id)
        if kind:
            stmt = stmt.where(Notification.kind == kind)
        return list((await s.execute(stmt)).scalars())


def _subjects(box):
    return [m.subject for m in box.sent]


async def test_scheduling_emails_the_exams_students_once(client, scored_env, sessionmaker, outbox):
    _inst, _eid = scored_env  # scheduled by the fixture for one enrolled student
    [row] = await _rows(sessionmaker, "exam_scheduled")
    assert row.payload == {"exam_id": _eid, "start_at": row.payload["start_at"]}  # ids only

    result = await scheduler_service.run_tick()
    assert result["notifications_sent"] == 1
    [msg] = outbox.sent
    assert msg.to == "scstudent@example.com" and msg.subject == "Exam scheduled: T"
    assert "college=SC" in msg.text and "60 minutes" in msg.text

    again = await scheduler_service.run_tick()
    assert again["notifications_sent"] == 0 and len(outbox.sent) == 1
    [row] = await _rows(sessionmaker, "exam_scheduled")
    assert row.status == "sent" and row.sent_at is not None


async def test_automatic_release_emails_students_who_sat_it(client, scored_env, sessionmaker, outbox):
    _inst, eid = scored_env
    sh = await _headers(client, "scstudent@example.com")
    await _complete_attempt(client, eid, sh)
    await _set_rule(sessionmaker, eid, "after_close")
    await _end_window(sessionmaker, eid)

    await scheduler_service.run_tick()  # closes, publishes and sends in one tick
    assert "Results released: T" in _subjects(outbox)
    # The scheduled-exam notice is dropped once the exam has closed.
    [sched] = await _rows(sessionmaker, "exam_scheduled")
    assert sched.status == "skipped"


async def test_manual_publish_emails_once(client, scored_env, sessionmaker, outbox):
    inst, eid = scored_env
    admin = await _headers(client, "scadmin@example.com")
    sh = await _headers(client, "scstudent@example.com")
    await _complete_attempt(client, eid, sh)
    assert (await client.post(f"/institutions/{inst.id}/exams/{eid}/close", headers=admin)).status_code == 200
    await client.post(f"/institutions/{inst.id}/exams/{eid}/score", headers=admin)
    for _ in range(2):  # publishing is idempotent, and so is the notice
        r = await client.post(f"/institutions/{inst.id}/exams/{eid}/publish-results", headers=admin)
        assert r.status_code == 200, r.text
    assert len(await _rows(sessionmaker, "results_published")) == 1


async def test_email_off_marks_rows_skipped(client, scored_env, sessionmaker):
    result = await scheduler_service.run_tick()  # conftest uses the console provider
    assert result["notifications_sent"] == 0
    [row] = await _rows(sessionmaker, "exam_scheduled")
    assert row.status == "skipped" and "not set up" in row.last_error


async def test_failed_delivery_retries_then_gives_up(client, scored_env, sessionmaker):
    set_email_provider(CapturingProvider(fail=True))
    now = datetime.now(timezone.utc)
    await notification_service.deliver_pending(sessionmaker, now)
    [row] = await _rows(sessionmaker, "exam_scheduled")
    assert row.status == "pending" and row.attempts == 1
    assert row.not_before.replace(tzinfo=timezone.utc) > now
    for i in range(1, notification_service.MAX_ATTEMPTS):
        await notification_service.deliver_pending(sessionmaker, now + timedelta(hours=i))
    [row] = await _rows(sessionmaker, "exam_scheduled")
    assert row.status == "failed" and row.attempts == notification_service.MAX_ATTEMPTS


async def test_exam_sent_back_emails_the_author(client, scored_env, factory, sessionmaker, outbox):
    inst, eid = scored_env
    teacher = await factory.user(email="sctutor@example.com", role=RoleName.teacher, institution=inst)
    admin = await _headers(client, "scadmin@example.com")
    async with sessionmaker() as s:
        cg_id = (await s.get(Exam, eid)).class_group_id
    new = await client.post(
        f"/institutions/{inst.id}/exams",
        json={"title": "T", "class_group_id": cg_id, "duration_minutes": 60,
              "distribution": [{"type": "single_mcq", "count": 2}]},
        headers=admin,
    )
    eid = new.json()["id"]
    async with sessionmaker() as s:
        (await s.get(Exam, eid)).created_by_user_id = teacher.id
        await s.commit()
    await client.post(f"/institutions/{inst.id}/exams/{eid}/submit", headers=admin)
    r = await client.post(f"/institutions/{inst.id}/exams/{eid}/reject", json={"reason": "Add CO2 questions"}, headers=admin)
    assert r.status_code == 200, r.text

    await scheduler_service.run_tick()
    [msg] = [m for m in outbox.sent if m.to == "sctutor@example.com"]
    assert msg.subject == "Exam sent back: T" and f"/admin/exams/{eid}" in msg.text
    assert "Reason: Add CO2 questions" in msg.text


async def test_question_reviews_are_combined_per_author(client, factory, sessionmaker, outbox):
    inst = await factory.institution("NQ", name="Notice College")
    await factory.user(email="nqadmin@example.com", role=RoleName.institution_admin, institution=inst)
    await factory.user(email="nqteacher@example.com", role=RoleName.teacher, institution=inst)
    teacher = await _headers(client, "nqteacher@example.com")
    admin = await _headers(client, "nqadmin@example.com")
    for approve in (True, True, False):
        vid = (await client.post(f"/institutions/{inst.id}/questions", json=_single_mcq(), headers=teacher)).json()["version_id"]
        await client.post(f"/institutions/{inst.id}/versions/{vid}/submit", headers=teacher)
        r = await client.post(f"/institutions/{inst.id}/versions/{vid}/review?approve={str(approve).lower()}",
                              json=None if approve else {"reason": "Two options are correct"}, headers=admin)
        assert r.status_code == 200, r.text

    now = datetime.now(timezone.utc)
    assert await notification_service.deliver_pending(sessionmaker, now) == 0  # still waiting
    sent = await notification_service.deliver_pending(sessionmaker, now + notification_service.QUESTION_DELAY + timedelta(seconds=5))
    assert sent == 1
    [msg] = outbox.sent
    assert msg.to == "nqteacher@example.com" and "2 approved and 1 sent back" in msg.text
    assert 'Sent back: "2 + 2 = ?". Reason: Two options are correct' in msg.text
    assert all(r.status == "sent" for r in await _rows(sessionmaker, "question_reviewed"))


async def test_reviewing_your_own_question_sends_nothing(client, factory, sessionmaker):
    inst = await factory.institution("NS")
    await factory.user(email="nsadmin@example.com", role=RoleName.institution_admin, institution=inst)
    admin = await _headers(client, "nsadmin@example.com")
    vid = (await client.post(f"/institutions/{inst.id}/questions", json=_single_mcq(), headers=admin)).json()["version_id"]
    await client.post(f"/institutions/{inst.id}/versions/{vid}/submit", headers=admin)
    await client.post(f"/institutions/{inst.id}/versions/{vid}/review?approve=true", headers=admin)
    assert await _rows(sessionmaker, "question_reviewed") == []


@pytest.mark.parametrize("approve", [True, False])
async def test_registration_decision_is_emailed(client, factory, sessionmaker, outbox, approve):
    inst = await factory.institution("NR", name="Ruby College")
    await factory.user(email="nradmin@example.com", role=RoleName.institution_admin, institution=inst)
    student = await factory.user(
        email="newbie@example.com", role=RoleName.student, institution=inst,
        register_number="NR-1", status=UserStatus.pending.value,
    )
    async with sessionmaker() as s:
        m = (await s.execute(select(InstitutionMembership).where(InstitutionMembership.user_id == student.id))).scalar_one()
        m.status = UserStatus.pending.value
        await s.commit()
    admin = await _headers(client, "nradmin@example.com")
    path = "/memberships/approve" if approve else "/memberships/reject"
    r = await client.post(f"/institutions/{inst.id}{path}", json={"user_id": student.id}, headers=admin)
    assert r.status_code == 200, r.text

    await scheduler_service.run_tick()
    [msg] = outbox.sent
    assert msg.to == "newbie@example.com"
    assert msg.subject == (
        "Your registration at Ruby College is approved" if approve
        else "Your registration at Ruby College was not approved"
    )
    async with sessionmaker() as s:
        assert (await s.get(User, student.id)).status == (
            UserStatus.active.value if approve else UserStatus.disabled.value
        )

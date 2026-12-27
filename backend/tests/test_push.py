"""US-104: messages on the phone, next to the emails."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import select, update

from app import push
from app.models import Department, Exam, ExamAttempt, Notification, PushDevice, RoleName, User
from app.push import FcmSender, Outcome, set_push_sender
from app.services import notification_service, push_service, scheduler_service

from tests.test_scoring import _complete_attempt, _headers, _set_rule, scored_env  # noqa: F401
from tests.test_exam_scheduler import _end_window

STUDENT, ADMIN, AUTHOR = "scstudent@example.com", "scadmin@example.com", "scauthor@example.com"
ALL = ["exams", "results", "approvals"]


class FakePhones:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str, dict]] = []
        self.answers: dict[str, Outcome] = {}

    async def send(self, device_id, title, body, data):
        outcome = self.answers.get(device_id, Outcome.sent)
        if outcome is Outcome.sent:
            self.sent.append((device_id, title, body, data))
        return outcome


@pytest.fixture
def phones():
    fake = FakePhones()
    set_push_sender(fake)
    yield fake
    set_push_sender(None)


async def _register(client, headers, device="phone-1", kinds=ALL, language="en"):
    r = await client.put(
        "/auth/me/push-device", headers=headers,
        json={"device_id": device, "kinds": kinds, "language": language},
    )
    assert r.status_code == 204, r.text


async def _queue(sessionmaker, kind, exam_id, **more):
    """The event again, now that phones are registered."""
    async with sessionmaker() as s:
        exam = await s.get(Exam, exam_id)
        n = await getattr(notification_service, kind)(s, exam, **more)
        await s.commit()
        return n


async def _push_rows(sessionmaker):
    async with sessionmaker() as s:
        return list((await s.scalars(
            select(Notification).where(Notification.channel == "push").order_by(Notification.id))).all())


async def _devices(sessionmaker):
    async with sessionmaker() as s:
        return {d.device_id: d.user_id for d in (await s.scalars(select(PushDevice))).all()}


async def test_an_exam_is_told_in_the_language_of_the_phone(client, scored_env, sessionmaker, phones):
    inst, eid = scored_env
    sh = await _headers(client, STUDENT)
    await _register(client, sh, language="es")
    await _queue(sessionmaker, "exam_scheduled", eid)
    await scheduler_service.run_tick()
    [(device, title, body, data)] = phones.sent
    assert device == "phone-1" and title == "T" and body.startswith("Examen el ")
    assert data["kind"] == "exam_scheduled" and data["exam"] == str(eid) and data["college"] == str(inst.id)
    await _queue(sessionmaker, "exam_scheduled", eid)
    await scheduler_service.run_tick()
    assert len(phones.sent) == 1  # once


async def test_a_moved_exam_is_told_with_the_new_time_only(client, scored_env, sessionmaker, phones):
    _, eid = scored_env
    await _register(client, await _headers(client, STUDENT))
    await _queue(sessionmaker, "exam_scheduled", eid)
    async with sessionmaker() as s:
        exam = await s.get(Exam, eid)
        exam.start_at = datetime.now(timezone.utc) + timedelta(hours=3)
        exam.end_at = exam.start_at + timedelta(hours=2)
        exam.status, exam.timezone = "scheduled", "Asia/Kolkata"
        await s.commit()
    await _queue(sessionmaker, "exam_scheduled", eid)
    await scheduler_service.run_tick()
    [(_, _, body, _)] = phones.sent
    assert "Asia/Kolkata" in body
    assert [r.status for r in await _push_rows(sessionmaker)] == ["skipped", "sent"]


async def test_a_result_is_told_without_marks_and_waits_for_the_end_of_an_exam(
    client, scored_env, sessionmaker, phones
):
    _, eid = scored_env
    sh = await _headers(client, STUDENT)
    await _register(client, sh)
    await _complete_attempt(client, eid, sh)
    await _set_rule(sessionmaker, eid, "after_close")
    await _end_window(sessionmaker, eid)
    async with sessionmaker() as s:  # writing another attempt at that moment
        attempt = (await s.scalars(select(ExamAttempt))).one()
        exam2 = Exam(**{c.name: getattr(await s.get(Exam, eid), c.name) for c in Exam.__table__.columns
                        if c.name not in ("id",)})
        exam2.title, exam2.status, exam2.release_rule = "Other", "live", "manual"
        exam2.end_at = datetime.now(timezone.utc) + timedelta(hours=1)
        s.add(exam2)
        await s.flush()
        s.add(ExamAttempt(**{c.name: getattr(attempt, c.name) for c in ExamAttempt.__table__.columns
                             if c.name not in ("id", "exam_id", "status", "deadline_at", "submitted_at")},
                          exam_id=exam2.id, status="in_progress",
                          deadline_at=datetime.now(timezone.utc) + timedelta(minutes=30)))
        await s.commit()
    await scheduler_service.run_tick()
    assert phones.sent == []
    [row] = await _push_rows(sessionmaker)
    assert row.status == "pending" and row.attempts == 0

    async with sessionmaker() as s:
        await s.execute(update(ExamAttempt).where(ExamAttempt.status == "in_progress").values(status="submitted"))
        await s.commit()
    await notification_service.deliver_push(sessionmaker, datetime.now(timezone.utc) + timedelta(minutes=2))
    [(_, title, body, data)] = phones.sent
    assert title == "T" and body == "Your result is ready." and data["attempt"] == str(attempt.id)


async def test_the_head_of_the_exams_department_may_approve(client, scored_env, factory, sessionmaker):
    inst, eid = scored_env
    head = await factory.user(email="head@example.com", role=RoleName.teacher, institution=inst)
    await factory.user(email="other@example.com", role=RoleName.teacher, institution=inst)
    async with sessionmaker() as s:
        admin = await s.scalar(select(User.id).where(User.email == ADMIN))
        dept = Department(institution_id=inst.id, name="CSE", hod_user_id=head.id)
        s.add(dept)
        await s.flush()
        exam = await s.get(Exam, eid)
        assert await push_service.approver_ids(s, exam, dept.id) == {admin, head.id}
        assert await push_service.approver_ids(s, exam, None) == {admin}


async def test_approvers_and_authors_are_told(client, scored_env, factory, sessionmaker, phones):
    inst, eid = scored_env
    await factory.user(email=AUTHOR, role=RoleName.institution_admin, institution=inst)
    ah, th = await _headers(client, ADMIN), await _headers(client, AUTHOR)
    await _register(client, ah, "admin-phone")
    await _register(client, th, "author-phone")
    async with sessionmaker() as s:
        author = await s.scalar(select(User).where(User.email == AUTHOR))
        exam = await s.get(Exam, eid)
        exam.status, exam.created_by_user_id = "draft", author.id
        await s.commit()
    r = await client.post(f"/institutions/{inst.id}/exams/{eid}/submit", headers=th)
    assert r.status_code == 200, r.text
    await scheduler_service.run_tick()
    assert [(d, b) for d, _, b, _ in phones.sent] == [("admin-phone", "Waits for your approval.")]
    async with sessionmaker() as s:  # phones only: there is no email about it
        assert await s.scalar(select(Notification.id).where(
            Notification.kind == "exam_waiting", Notification.channel == "email")) is None

    r = await client.post(
        f"/institutions/{inst.id}/exams/{eid}/reject", headers=ah, json={"reason": "Too few questions"})
    assert r.status_code == 200, r.text
    await scheduler_service.run_tick()
    device, _, body, data = phones.sent[-1]
    assert (device, body, data["exam"]) == ("author-phone", "Your exam was sent back.", str(eid))
    assert "Too few" not in json.dumps(phones.sent)


async def test_an_exam_decided_meanwhile_is_not_announced(client, scored_env, sessionmaker, phones):
    _, eid = scored_env
    await _register(client, await _headers(client, ADMIN))
    await _queue(sessionmaker, "exam_waiting", eid, department_id=None, actor_id=0)
    await scheduler_service.run_tick()
    [row] = await _push_rows(sessionmaker)
    assert row.status == "skipped" and phones.sent == []


async def test_a_kind_that_is_off_is_not_pushed_and_the_email_stays(client, scored_env, sessionmaker, phones):
    _, eid = scored_env
    await _register(client, await _headers(client, STUDENT), kinds=["results"])
    await _queue(sessionmaker, "exam_scheduled", eid)
    await scheduler_service.run_tick()
    assert phones.sent == []
    async with sessionmaker() as s:
        assert len((await s.scalars(select(Notification).where(Notification.channel == "email"))).all()) == 1


async def test_signing_out_and_a_new_password_stop_the_messages(client, scored_env, sessionmaker, phones):
    _, eid = scored_env
    login = (await client.post(
        "/auth/login", json={"email": STUDENT, "password": "Password123!"})).json()
    sh = {"Authorization": f"Bearer {login['access_token']}"}
    await _register(client, sh)
    await _queue(sessionmaker, "exam_scheduled", eid)
    r = await client.post(
        "/auth/logout", json={"refresh_token": login["refresh_token"], "push_device": "phone-1"})
    assert r.status_code == 204
    assert await _devices(sessionmaker) == {}
    await scheduler_service.run_tick()
    assert phones.sent == []

    sh = await _headers(client, STUDENT)
    await _register(client, sh)
    r = await client.post("/auth/password/change", headers=sh, json={
        "current_password": "Password123!", "new_password": "password456"})
    assert r.status_code in (200, 204), r.text
    assert await _devices(sessionmaker) == {}


async def test_signing_out_does_not_touch_another_persons_phone(client, scored_env, sessionmaker, phones):
    await _register(client, await _headers(client, ADMIN), "admin-phone")
    login = (await client.post("/auth/login", json={"email": STUDENT, "password": "Password123!"})).json()
    await client.post(
        "/auth/logout", json={"refresh_token": login["refresh_token"], "push_device": "admin-phone"})
    assert list(await _devices(sessionmaker)) == ["admin-phone"]


async def test_a_phone_belongs_to_whoever_signed_in_last(client, scored_env, sessionmaker, phones):
    await _register(client, await _headers(client, STUDENT))
    ah = await _headers(client, ADMIN)
    await _register(client, ah)
    async with sessionmaker() as s:
        admin = await s.scalar(select(User.id).where(User.email == ADMIN))
    assert await _devices(sessionmaker) == {"phone-1": admin}
    await _register(client, ah, kinds=[])
    assert await _devices(sessionmaker) == {}


async def test_an_expired_session_gets_nothing(client, scored_env, sessionmaker, phones):
    from app.models import RefreshToken

    _, eid = scored_env
    await _register(client, await _headers(client, STUDENT))
    await _queue(sessionmaker, "exam_scheduled", eid)
    async with sessionmaker() as s:
        await s.execute(update(RefreshToken).values(expires_at=datetime.now(timezone.utc) - timedelta(hours=1)))
        await s.commit()
    await scheduler_service.run_tick()
    [row] = await _push_rows(sessionmaker)
    assert row.status == "skipped" and row.last_error == "signed out"


async def test_removed_apps_are_forgotten_and_failures_tried_again(client, scored_env, sessionmaker, phones):
    _, eid = scored_env
    sh = await _headers(client, STUDENT)
    await _register(client, sh, "old-phone")
    await _register(client, sh, "phone-1")
    phones.answers = {"old-phone": Outcome.gone, "phone-1": Outcome.retry}
    await _queue(sessionmaker, "exam_scheduled", eid)
    await scheduler_service.run_tick()
    assert list(await _devices(sessionmaker)) == ["phone-1"]
    [row] = await _push_rows(sessionmaker)
    assert row.status == "pending" and row.attempts == 1
    phones.answers = {}
    await notification_service.deliver_push(sessionmaker, datetime.now(timezone.utc) + timedelta(minutes=5))
    assert len(phones.sent) == 1


async def test_without_a_key_nothing_is_queued(client, scored_env, sessionmaker):
    set_push_sender(None)
    _, eid = scored_env
    await _register(client, await _headers(client, STUDENT))
    await _queue(sessionmaker, "exam_scheduled", eid)
    assert await _push_rows(sessionmaker) == []


async def test_bad_input_is_refused(client, scored_env):
    sh = await _headers(client, STUDENT)
    for body in ({"device_id": "a b", "kinds": ALL, "language": "en"},
                 {"device_id": "x", "kinds": ["marks"], "language": "en"}):
        assert (await client.put("/auth/me/push-device", headers=sh, json=body)).status_code == 422
    assert (await client.put("/auth/me/push-device", json={
        "device_id": "x", "kinds": [], "language": "en"})).status_code == 401


async def test_the_request_to_firebase(monkeypatch, caplog):
    monkeypatch.setattr(logging.getLogger("masterminds"), "propagate", True)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    calls, answers = [], []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if str(request.url) == push.TOKEN_URL:
            assert b"jwt-bearer" in request.content
            return httpx.Response(200, json={"access_token": "at", "expires_in": 3600})
        return answers.pop(0)

    real = httpx.AsyncClient
    monkeypatch.setattr(push.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    sender = FcmSender({"project_id": "demo", "client_email": "x@demo.example", "private_key": key})
    error = {"error": {"details": [{"@type": push.FCM_ERROR, "errorCode": "UNREGISTERED"}]}}
    answers += [httpx.Response(200, json={}), httpx.Response(404, json=error), httpx.Response(503),
                httpx.Response(404, text="<html>")]
    got = [await sender.send("device-secret", "T", "B", {"kind": "k", "exam": "1"}) for _ in range(4)]
    assert got == [Outcome.sent, Outcome.gone, Outcome.retry, Outcome.retry]
    assert sum(str(c.url) == push.TOKEN_URL for c in calls) == 1  # the access token is reused
    assert str(calls[1].url) == "https://fcm.googleapis.com/v1/projects/demo/messages:send"
    message = json.loads(calls[1].content)["message"]
    assert message["fid"] == "device-secret" and message["notification"] == {"title": "T", "body": "B"}
    assert "push not sent" in caplog.text
    assert "device-secret" not in caplog.text and "PRIVATE" not in caplog.text


def test_a_wrong_key_turns_it_off_without_showing_it(monkeypatch, caplog):
    monkeypatch.setattr(logging.getLogger("masterminds"), "propagate", True)

    class S:
        fcm_service_account = '{"private_key": "very-secret"}'

    monkeypatch.setattr(push, "get_settings", lambda: S)
    set_push_sender(None, ready=False)
    assert push.get_push_sender() is None
    assert "phone messages are off" in caplog.text and "very-secret" not in caplog.text
    set_push_sender(None)

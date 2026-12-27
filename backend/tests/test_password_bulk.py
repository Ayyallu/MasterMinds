"""US-58: the Super Admin resets the passwords of a whole college."""
from __future__ import annotations

import asyncio
import csv
import io
import os
import re
import uuid
from datetime import datetime, timedelta, timezone

import pyotp
import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.email import set_email_provider
from app.email.providers import CapturingProvider
from app.models import (
    AuditEvent, Exam, ExamAttempt, InstitutionMembership, Notification, PasswordReset, PasswordResetToken,
    Role, RoleName, User, UserRole,
)
from app.services import notification_service, password_bulk_service, scheduler_service

OLD = "Password123!"
OWN = "My-own-pass-88"
SECRET = pyotp.random_base32()
REASON = "Passwords leaked"


async def _login(client, email, password=OLD, **more):
    return await client.post("/auth/login", json={"email": email, "password": password, **more})


@pytest.fixture
def mail():
    provider = CapturingProvider()
    set_email_provider(provider)
    yield provider
    set_email_provider(None)


@pytest.fixture
async def ids(factory, sessionmaker):
    a, b = await factory.institution("BRA", "Alpha College"), await factory.institution("BRB")
    out = {"a": a.id, "b": b.id}

    async def add(key, role=None, inst=None, email=True, **kw):
        user = await factory.user(
            email=f"{key}@example.com" if email else None, full_name=key, role=role, institution=inst, **kw)
        out[key] = user.id

    await add("root", is_super_admin=True)
    await add("admin", RoleName.institution_admin, a)
    await add("fac", RoleName.teacher, a)
    await add("stu", RoleName.student, a, register_number="R1")
    await add("noemail", RoleName.student, a, email=False, register_number="=R2")
    await add("off", RoleName.student, a, register_number="R3", status="disabled")
    await add("wait", RoleName.student, a, register_number="R4", status="pending")
    await add("root2", RoleName.teacher, a, is_super_admin=True)
    await add("other", RoleName.student, b, register_number="R1")
    return out


@pytest.fixture
async def root(client, ids, sessionmaker):
    """The Super Admin's headers; the second factor is switched on after signing in."""
    r = await _login(client, "root@example.com")
    async with sessionmaker() as s:
        await s.execute(update(User).where(User.id == ids["root"]).values(mfa_enabled=True, totp_secret=SECRET))
        await s.commit()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _url(iid, tail=""):
    return f"/admin/institutions/{iid}/password-resets{tail}"


def _body(**more):
    return {"scope": "all", "reason": REASON, "college_code": "bra ", "totp_code": pyotp.TOTP(SECRET).now(),
            "idempotency_key": uuid.uuid4().hex, **more}


async def _works(client, *keys):
    return [(await _login(client, f"{k}@example.com")).status_code == 200 for k in keys]


async def _exam(sessionmaker, iid, author, **kw):
    now = datetime.now(timezone.utc)
    async with sessionmaker() as s:
        exam = Exam(**{
            "institution_id": iid, "title": "Mid-semester maths", "created_by_user_id": author, "status": "scheduled",
            "start_at": now + timedelta(hours=5), "end_at": now + timedelta(hours=7), "duration_minutes": 60, **kw})
        s.add(exam)
        await s.commit()
        return exam.id


async def test_preview_counts_and_changes_nothing(client, ids, root, mail):
    r = await client.post(_url(ids["a"], "/preview"), json={"scope": "all"}, headers=root)
    assert r.status_code == 200, r.text
    assert r.json() == {
        "scope": "all", "accounts": 4, "emailed": 3, "links": 1, "without_email": 1,
        "skipped": {"disabled": 1, "pending": 1, "super_admin": 1}, "email_ready": True,
        "blocking_exams": [], "active": True}
    students = (await client.post(_url(ids["a"], "/preview"), json={"scope": "students"}, headers=root)).json()
    staff = (await client.post(_url(ids["a"], "/preview"), json={"scope": "staff"}, headers=root)).json()
    assert (students["accounts"], staff["accounts"]) == (2, 2)
    assert await _works(client, "admin", "fac", "stu") == [True] * 3


async def test_reset_ends_passwords_and_sessions_and_emails_links(client, ids, root, mail, sessionmaker):
    before = (await _login(client, "stu@example.com")).json()
    r = await client.post(_url(ids["a"]), json=_body(), headers=root)
    assert r.status_code == 201, r.text
    run = r.json()
    assert (run["accounts"], run["delivery"]["waiting"], run["links_ready"]) == (4, 3, True)
    assert await _works(client, "admin", "fac", "stu", "other") == [False, False, False, True]
    assert (await client.post("/auth/refresh", json={"refresh_token": before["refresh_token"]})).status_code == 401
    old = {"Authorization": f"Bearer {before['access_token']}"}
    assert (await client.get("/student/exams", headers=old)).status_code == 403

    # Ids only in the outbox, and no link before the email is sent.
    async with sessionmaker() as s:
        assert await s.scalar(select(func.count()).select_from(PasswordResetToken)) == 0
        rows = (await s.scalars(select(Notification))).all()
        assert {tuple(n.payload) for n in rows} == {("reset_id",)}
        off = await s.get(User, ids["off"])
        assert off.must_change_password is False
    await scheduler_service.run_tick(maker=sessionmaker)
    assert sorted(m.to for m in mail.sent) == ["admin@example.com", "fac@example.com", "stu@example.com"]
    message = next(m for m in mail.sent if m.to == "stu@example.com")
    assert "Alpha College" in message.text and REASON not in message.text
    raw = re.search(r"token=([\w-]+)", message.text).group(1)
    ok = await client.post("/auth/password/reset-confirm", json={"token": raw, "new_password": OWN})
    assert ok.status_code == 204
    assert (await _login(client, "stu@example.com", OWN)).status_code == 200
    seen = (await client.get(_url(ids["a"], f"/{run['id']}"), headers=root)).json()
    assert seen["delivery"] == {"sent": 3, "waiting": 0, "failed": 0, "not_sent": 0}
    assert [x["id"] for x in (await client.get(_url(ids["a"]), headers=root)).json()] == [run["id"]]


async def test_someone_with_a_new_password_gets_no_second_link(client, ids, root, mail, sessionmaker):
    run = (await client.post(_url(ids["a"]), json=_body(scope="staff"), headers=root)).json()
    async with sessionmaker() as s:
        await s.execute(update(User).where(User.id == ids["fac"]).values(must_change_password=False))
        await s.commit()
    await scheduler_service.run_tick(maker=sessionmaker)
    assert [m.to for m in mail.sent] == ["admin@example.com"]
    seen = (await client.get(_url(ids["a"], f"/{run['id']}"), headers=root)).json()
    assert (seen["delivery"]["sent"], seen["delivery"]["not_sent"]) == (1, 1)


async def test_failed_emails_are_counted(client, ids, root, mail, sessionmaker, monkeypatch):
    run = (await client.post(_url(ids["a"]), json=_body(scope="staff"), headers=root)).json()

    async def fails(message, *, kind):
        return False

    monkeypatch.setattr(notification_service, "send_email", fails)
    for i in range(notification_service.MAX_ATTEMPTS):
        await notification_service.deliver_pending(sessionmaker, datetime.now(timezone.utc) + timedelta(hours=i + 1))
    seen = (await client.get(_url(ids["a"], f"/{run['id']}"), headers=root)).json()
    assert seen["delivery"] == {"sent": 0, "waiting": 0, "failed": 2, "not_sent": 0}


@pytest.mark.parametrize("wrong, says", [
    ({"college_code": "BRB"}, "college code"), ({"totp_code": "000000"}, "authenticator code")])
async def test_a_wrong_confirmation_changes_nothing(client, ids, root, mail, sessionmaker, wrong, says):
    r = await client.post(_url(ids["a"]), json=_body(**wrong), headers=root)
    assert r.status_code == 400 and says in r.json()["detail"]
    assert await _works(client, "admin", "stu") == [True, True]
    async with sessionmaker() as s:
        assert await s.scalar(select(func.count()).select_from(PasswordReset)) == 0


async def test_an_authenticator_code_confirms_only_once(client, ids, root, mail):
    code = pyotp.TOTP(SECRET).now()
    assert (await client.post(_url(ids["a"]), json=_body(totp_code=code), headers=root)).status_code == 201
    again = await client.post(_url(ids["b"]), json=_body(totp_code=code, college_code="BRB"), headers=root)
    assert again.status_code == 400 and "already been used" in again.json()["detail"]
    assert await _works(client, "other") == [True]


async def test_needs_a_second_factor_and_a_reason(client, ids, root, mail, sessionmaker):
    assert (await client.post(_url(ids["a"]), json=_body(reason=" x "), headers=root)).status_code == 422
    async with sessionmaker() as s:
        await s.execute(update(User).where(User.id == ids["root"]).values(mfa_enabled=False, totp_secret=None))
        await s.commit()
    assert (await client.post(_url(ids["a"]), json=_body(), headers=root)).status_code == 403


@pytest.mark.parametrize("when, blocks", [
    ({}, True),
    ({"status": "live", "start_at": datetime.now(timezone.utc) - timedelta(hours=1)}, True),
    ({"start_at": datetime.now(timezone.utc) + timedelta(hours=30),
      "end_at": datetime.now(timezone.utc) + timedelta(hours=31)}, False),
    ({"status": "cancelled"}, False),
])
async def test_exams_are_protected(client, ids, root, mail, sessionmaker, when, blocks):
    await _exam(sessionmaker, ids["a"], ids["admin"], **when)
    seen = (await client.post(_url(ids["a"], "/preview"), json={"scope": "students"}, headers=root)).json()
    assert [e["title"] for e in seen["blocking_exams"]] == (["Mid-semester maths"] if blocks else [])
    assert (await client.post(_url(ids["a"], "/preview"), json={"scope": "staff"}, headers=root)
            ).json()["blocking_exams"] == []
    r = await client.post(_url(ids["a"]), json=_body(scope="students"), headers=root)
    if blocks:
        assert r.status_code == 409 and "Mid-semester maths" in r.json()["detail"]
        assert await _works(client, "stu") == [True]
        assert (await client.post(_url(ids["a"]), json=_body(scope="staff"), headers=root)).status_code == 201
    else:
        assert r.status_code == 201


async def test_writing_with_extra_time_or_in_another_college(client, ids, root, mail, sessionmaker):
    now = datetime.now(timezone.utc)
    over = {"status": "closed", "start_at": now - timedelta(hours=2), "end_at": now - timedelta(minutes=5)}
    there = await _exam(sessionmaker, ids["b"], ids["admin"], **over)
    async with sessionmaker() as s:
        s.add(ExamAttempt(exam_id=there, institution_id=ids["b"], student_user_id=ids["stu"], attempt_no=1,
                          status="in_progress", started_at=now, deadline_at=now + timedelta(minutes=20), snapshot={}))
        await s.commit()
    seen = (await client.post(_url(ids["a"], "/preview"), json={"scope": "students"}, headers=root)).json()
    assert (seen["accounts"], seen["skipped"]["writing_exam"], seen["blocking_exams"]) == (1, 1, [])
    own = (await client.post(_url(ids["b"], "/preview"), json={"scope": "students"}, headers=root)).json()
    assert len(own["blocking_exams"]) == 1


async def test_links_for_people_without_email_are_given_once(client, ids, root, mail, sessionmaker):
    run = (await client.post(_url(ids["a"]), json=_body(), headers=root)).json()
    r = await client.post(_url(ids["a"], f"/{run['id']}/links"), headers=root)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    rows = list(csv.DictReader(io.StringIO(r.json()["csv"])))
    assert [(x["roll_number"], x["full_name"]) for x in rows] == [("'=R2", "noemail")]
    raw = rows[0]["link"].split("token=")[1]
    assert (await client.post("/auth/password/reset-confirm", json={"token": raw, "new_password": OWN})
            ).status_code == 204
    signed_in = await client.post(
        "/auth/login", json={"institution_code": "BRA", "register_number": "=R2", "password": OWN})
    assert signed_in.status_code == 200, signed_in.text
    assert (await client.post(_url(ids["a"], f"/{run['id']}/links"), headers=root)).status_code == 409
    assert (await client.get(_url(ids["a"], f"/{run['id']}"), headers=root)).json()["links_ready"] is False
    async with sessionmaker() as s:
        saved = await s.get(PasswordReset, run["id"])
        assert saved.link_user_ids == []
        details = str([(e.event_type, e.detail) for e in (await s.scalars(select(AuditEvent))).all()])
        assert raw not in details and "noemail" not in details


async def test_without_email_on_the_server_everyone_is_on_the_list(client, ids, root):
    run = (await client.post(_url(ids["a"]), json=_body(), headers=root)).json()
    assert (run["emailed"], run["links"], run["delivery"]["waiting"]) == (0, 4, 0)
    text = (await client.post(_url(ids["a"], f"/{run['id']}/links"), headers=root)).json()["csv"]
    assert len(list(csv.DictReader(io.StringIO(text)))) == 4


async def test_the_same_request_twice_gives_the_first_result(client, ids, root, mail, sessionmaker):
    body = _body()
    first = (await client.post(_url(ids["a"]), json=body, headers=root)).json()
    async with sessionmaker() as s:
        hashed = (await s.get(User, ids["stu"])).hashed_password
    again = await client.post(_url(ids["a"]), json=body, headers=root)
    assert again.status_code == 201 and again.json() == first
    async with sessionmaker() as s:
        assert (await s.get(User, ids["stu"])).hashed_password == hashed
        assert await s.scalar(select(func.count()).select_from(Notification)) == 3
        assert await s.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.event_type == "users.password_reset_bulk")) == 1


async def test_other_colleges_of_an_account_see_it_without_the_reason(client, ids, root, mail, sessionmaker):
    async with sessionmaker() as s:
        s.add(InstitutionMembership(user_id=ids["fac"], institution_id=ids["b"], status="active"))
        await s.commit()
    await client.post(_url(ids["a"]), json=_body(), headers=root)
    async with sessionmaker() as s:
        events = {e.institution_id: e for e in (await s.scalars(
            select(AuditEvent).where(AuditEvent.event_type.like("user%.password_reset%")))).all()}
    assert events[ids["a"]].detail["reason"] == REASON and events[ids["a"]].detail["accounts"] == 4
    assert events[ids["b"]].target == str(ids["fac"]) and "reason" not in events[ids["b"]].detail


async def test_only_a_super_admin_and_only_a_college_that_is_active(client, ids, root, mail, sessionmaker):
    admin = {"Authorization": f"Bearer {(await _login(client, 'admin@example.com')).json()['access_token']}"}
    assert (await client.post(_url(ids["a"]), json=_body(), headers=admin)).status_code == 403
    for method, tail in (("POST", "/preview"), ("GET", ""), ("GET", "/1"), ("POST", "/1/links")):
        body = {"json": {"scope": "all"}} if tail == "/preview" else {}
        assert (await client.request(method, _url(ids["a"], tail), headers=admin, **body)).status_code == 403
    assert (await client.post(_url(9999), json=_body(), headers=root)).status_code == 404
    run = (await client.post(_url(ids["a"]), json=_body(), headers=root)).json()
    assert (await client.get(_url(ids["b"], f"/{run['id']}"), headers=root)).status_code == 404
    async with sessionmaker() as s:
        await s.execute(update(password_bulk_service.Institution)
                        .where(password_bulk_service.Institution.id == ids["b"]).values(status="disabled"))
        await s.commit()
    r = await client.post(_url(ids["b"]), json=_body(college_code="BRB"), headers=root)
    assert r.status_code == 409 and "not active" in r.json()["detail"]


PG = os.getenv("PG_TEST_DATABASE_URL")


@pytest.mark.skipif(not PG, reason="needs PostgreSQL")
async def test_a_large_college_and_two_confirmations_at_once(client, mail, monkeypatch):
    """More people than one PostgreSQL statement takes, reset exactly once."""
    async def accepts(user, code):
        return None

    monkeypatch.setattr(password_bulk_service.auth_service, "confirm_authenticator", accepts)
    engine = create_async_engine(PG)
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    tag, people = uuid.uuid4().hex[:8], 4500
    async with maker() as s:
        college = password_bulk_service.Institution(name=tag, code=f"BULK{tag}", status="active")
        actor = User(full_name="Root", email=f"root-{tag}@example.com", hashed_password="x", status="active",
                     is_super_admin=True)
        users = [User(full_name="S", email=f"s{i}-{tag}@example.com", hashed_password="x", status="active")
                 for i in range(people)]
        role = await s.scalar(select(Role).where(Role.name == "student"))
        s.add_all([college, actor, *users])
        await s.flush()
        s.add_all([InstitutionMembership(user_id=u.id, institution_id=college.id, status="active",
                                         register_number=str(i)) for i, u in enumerate(users)])
        s.add_all([UserRole(user_id=u.id, role_id=role.id, institution_id=college.id) for u in users])
        await s.commit()
    everyone = [actor.id, *(u.id for u in users)]
    try:
        async def confirm():
            async with maker() as s:
                run = await password_bulk_service.reset_college(
                    s, college.id, actor.id, scope="all", reason=REASON, college_code=college.code,
                    totp_code="123456", key="the-same-key")
                await s.commit()
                return run.id, run.counts["accounts"]

        first, second = await asyncio.gather(confirm(), confirm())
        assert first == second and first[1] == people
        async with maker() as s:
            assert await s.scalar(select(func.count()).select_from(Notification).where(
                Notification.institution_id == college.id)) == people
            assert await s.scalar(select(func.count()).select_from(User).where(
                User.id.in_(select(InstitutionMembership.user_id).where(
                    InstitutionMembership.institution_id == college.id)),
                User.must_change_password.is_(True))) == people
    finally:
        async with maker() as s:
            from sqlalchemy import delete
            await s.execute(delete(AuditEvent).where(AuditEvent.institution_id == college.id))
            await s.execute(delete(password_bulk_service.Institution).where(
                password_bulk_service.Institution.id == college.id))
            await s.execute(delete(User).where(User.id >= min(everyone), User.id <= max(everyone),
                                               User.email.like(f"%-{tag}@example.com")))
            await s.commit()
        await engine.dispose()

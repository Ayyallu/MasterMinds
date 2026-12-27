"""US-105 (B1): a person asks for their account to be deleted, the college decides."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.email import set_email_provider
from app.email.providers import CapturingProvider
from app.models import (
    AttemptIntegrityEvent, AuditEvent, ChatThread, ChatTurn, CourseRegistration, Exam, ExamAttempt,
    InstitutionMembership, RoleName, StudentAccommodation, User, UserRole,
)
from tests.test_extra_time import _exam, env  # noqa: F401  (fixture)
from tests.test_scoring import _headers

PW = {"password": "Password123!"}
MINE = "/auth/me/deletion"


async def _requests(client, env, status="open"):
    r = await client.get(f"{env['base']}/deletion-requests?status={status}", headers=env["admin"])
    assert r.status_code == 200, r.text
    return r.json()["items"]


async def test_ask_and_withdraw(client, env, sessionmaker):
    h = await _headers(client, "xta@example.com")
    before = (await client.get(MINE, headers=h)).json()
    assert [c["status"] for c in before] == [None]
    assert (await client.post(MINE, json={"password": "wrong"}, headers=h)).status_code == 400
    assert (await client.post(MINE, json=PW, headers=h)).json()[0]["status"] == "open"
    assert (await client.post(MINE, json=PW, headers=h)).status_code == 201  # sent twice: still one
    items = await _requests(client, env)
    assert len(items) == 1 and items[0]["user_id"] == env["a"].id
    dash = await client.get(f"{env['base']}/dashboard", headers=env["admin"])
    assert dash.json()["deletion_requests"] == 1
    assert (await client.delete(MINE, headers=h)).json()[0]["status"] == "withdrawn"
    assert await _requests(client, env) == []
    r = await client.post(f"{env['base']}/deletion-requests/{items[0]['id']}/complete", headers=env["admin"])
    assert r.status_code == 409


async def test_password_guesses_are_limited(client, env):
    h = await _headers(client, "xta@example.com")
    codes = [(await client.post(MINE, json={"password": "wrong"}, headers=h)).status_code for _ in range(11)]
    assert codes[-1] == 429


async def test_not_during_an_exam(client, env):
    now = datetime.now(timezone.utc)
    eid = await _exam(client, env, start=now - timedelta(minutes=5), end=now + timedelta(hours=2))
    h = await _headers(client, "xta@example.com")
    assert (await client.post(MINE, json=PW, headers=h)).status_code == 201
    assert (await client.post(f"/exams/{eid}/attempts/start", headers=h)).status_code == 200
    rid = (await _requests(client, env))[0]["id"]
    r = await client.post(f"{env['base']}/deletion-requests/{rid}/complete", headers=env["admin"])
    assert r.status_code == 409 and "in progress" in r.json()["detail"]
    other = await _headers(client, "xtb@example.com")
    assert (await client.post(f"/exams/{eid}/attempts/start", headers=other)).status_code == 200
    assert (await client.post(MINE, json=PW, headers=other)).status_code == 409


async def test_completed_keeps_results_and_empties_the_account(client, env, sessionmaker):
    now = datetime.now(timezone.utc)
    eid = await _exam(client, env, start=now - timedelta(minutes=5), end=now + timedelta(hours=2))
    h = await _headers(client, "xta@example.com")
    aid = (await client.post(f"/exams/{eid}/attempts/start", headers=h)).json()["id"]
    assert (await client.post(f"/attempts/{aid}/submit", headers=h)).status_code == 200
    async with sessionmaker() as s:
        uid = await s.scalar(select(User.id).where(User.email == "xta@example.com"))
        iid = (await s.get(Exam, eid)).institution_id
        member = await s.scalar(select(InstitutionMembership).where(InstitutionMembership.user_id == uid))
        member.register_number = "21CS777"
        s.add(StudentAccommodation(institution_id=iid, student_user_id=uid, extra_percent=25))
        thread = ChatThread(institution_id=iid, user_id=uid)
        s.add(thread)
        await s.flush()
        s.add(ChatTurn(thread_id=thread.id, user_id=uid, client_id="c-1", question="q", status="answered"))
        await s.commit()
    await client.post(MINE, json=PW, headers=h)

    mail = CapturingProvider()
    set_email_provider(mail)
    # Somebody else's college, and faculty, cannot decide.
    rid = (await _requests(client, env))[0]["id"]
    url = f"{env['base']}/deletion-requests/{rid}"
    assert (await client.post(f"{url}/complete", headers=await _headers(client, "xtfac@example.com"))).status_code == 403
    r = await client.post(f"{url}/complete", headers=env["admin"])
    assert r.status_code == 200 and r.json()["account_emptied"] is True
    assert [m.to for m in mail.sent] == ["xta@example.com"]

    assert (await client.get("/auth/me", headers=h)).status_code in (401, 403)
    login = await client.post("/auth/login", json={"email": "xta@example.com", **PW})
    assert login.status_code == 401
    async with sessionmaker() as s:
        user = await s.get(User, uid)
        assert (user.full_name, user.email, user.status) == ("Deleted user", None, "disabled")
        for model, column in (
            (ChatThread, ChatThread.user_id), (ChatTurn, ChatTurn.user_id), (UserRole, UserRole.user_id),
            (StudentAccommodation, StudentAccommodation.student_user_id),
        ):
            assert await s.scalar(select(func.count(model.id)).where(column == uid)) == 0, model
        assert await s.scalar(select(func.count(AttemptIntegrityEvent.id)).where(
            AttemptIntegrityEvent.attempt_id == aid)) == 0
        assert await s.scalar(select(func.count(CourseRegistration.id)).where(
            CourseRegistration.student_user_id == uid, CourseRegistration.status == "active")) == 0
        assert await s.get(ExamAttempt, aid) is not None
        event = await s.scalar(select(AuditEvent).where(AuditEvent.event_type == "account.deletion_completed"))
        assert "@" not in str(event.detail)
    row = next(x for x in (await client.get(f"{env['base']}/exams/{eid}/report", headers=env["admin"])).json()["rows"]
               if x["attempt_id"] == aid)
    assert "21CS777" in row.values() and "Deleted user" in row.values()


async def test_declined_with_a_reason(client, env):
    h = await _headers(client, "xta@example.com")
    await client.post(MINE, json=PW, headers=h)
    rid = (await _requests(client, env))[0]["id"]
    url = f"{env['base']}/deletion-requests/{rid}/decline"
    assert (await client.post(url, json={"reason": " "}, headers=env["admin"])).status_code == 422
    r = await client.post(url, json={"reason": "Results are not final yet"}, headers=env["admin"])
    assert r.status_code == 200
    mine = (await client.get(MINE, headers=h)).json()[0]
    assert (mine["status"], mine["reason"]) == ("declined", "Results are not final yet")
    assert (await client.post(MINE, json=PW, headers=h)).json()[0]["status"] == "open"  # may ask again


async def test_each_college_decides_for_itself(client, factory, sessionmaker):
    a, b = await factory.institution("DEA"), await factory.institution("DEB")
    for inst, who in ((a, "da"), (b, "db")):
        await factory.user(email=f"{who}@example.com", role=RoleName.institution_admin, institution=inst)
        await factory.user(email=f"{who}2@example.com", role=RoleName.institution_admin, institution=inst)
    user = await factory.user(email="both@example.com", role=RoleName.teacher, institution=a)
    async with sessionmaker() as s:
        role = await s.scalar(select(UserRole.role_id).where(UserRole.user_id == user.id))
        s.add(InstitutionMembership(user_id=user.id, institution_id=b.id, status="active"))
        s.add(UserRole(user_id=user.id, role_id=role, institution_id=b.id))
        await s.commit()
    h = await _headers(client, "both@example.com")
    assert len((await client.post(MINE, json=PW, headers=h)).json()) == 2
    for inst, who, emptied in ((a, "da", False), (b, "db", True)):
        admin = await _headers(client, f"{who}@example.com")
        base = f"/institutions/{inst.id}/deletion-requests"
        items = (await client.get(base, headers=admin)).json()["items"]
        assert len(items) == 1
        r = await client.post(f"{base}/{items[0]['id']}/complete", headers=admin)
        assert r.json()["account_emptied"] is emptied
        if not emptied:
            left = (await client.get(MINE, headers=h)).json()
            assert [c["institution_id"] for c in left] == [b.id]


async def test_platform_accounts_and_the_last_admin(client, factory):
    await factory.user(email="root@example.com", is_super_admin=True)
    r = await client.post(MINE, json=PW, headers=await _headers(client, "root@example.com"))
    assert r.status_code == 409
    inst = await factory.institution("DEC")
    await factory.user(email="only@example.com", role=RoleName.institution_admin, institution=inst)
    h = await _headers(client, "only@example.com")
    await client.post(MINE, json=PW, headers=h)
    base = f"/institutions/{inst.id}/deletion-requests"
    rid = (await client.get(base, headers=h)).json()["items"][0]["id"]
    r = await client.post(f"{base}/{rid}/complete", headers=h)
    assert r.status_code == 409 and "only active College Admin" in r.json()["detail"]


@pytest.mark.parametrize(("years", "code"), [(5, 200), (None, 200), (0, 422), (100, 422)])
async def test_how_long_records_are_kept(client, env, years, code):
    url = f"{env['base']}/deletion-requests/records-kept"
    assert (await client.put(url, json={"years": years}, headers=env["admin"])).status_code == code
    if code == 200:
        h = await _headers(client, "xta@example.com")
        assert (await client.get(MINE, headers=h)).json()[0]["records_kept_years"] == years
        assert (await client.put(url, json={"years": 3}, headers=h)).status_code == 403

"""US-57: the Super Admin resets any user's password, a College Admin a student's."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.email import set_email_provider
from app.email.providers import CapturingProvider
from app.models import AuditEvent, Exam, ExamAttempt, InstitutionMembership, Role, RoleName, User, UserRole

OLD = "Password123!"
TEMP = "Temp-pass-77"
OWN = "My-own-pass-88"
REASON = "Forgot password"


async def _login(client, email, password=OLD):
    return await client.post("/auth/login", json={"email": email, "password": password})


async def _h(client, email, password=OLD):
    r = await _login(client, email, password)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
async def ids(factory):
    a, b = await factory.institution("PWA"), await factory.institution("PWB")
    out = {"a": a.id, "b": b.id}

    async def add(key, role=None, inst=None, **kw):
        out[key] = (await factory.user(email=f"{key}@example.com", role=role, institution=inst, **kw)).id

    await add("root", is_super_admin=True)
    await add("root2", is_super_admin=True)
    await add("admin", RoleName.institution_admin, a)
    await add("fac", RoleName.teacher, a)
    await add("stu", RoleName.student, a, register_number="R1")
    await add("other", RoleName.student, b, register_number="R1")
    return out


def _any(uid):
    return f"/admin/users/{uid}/reset-password"


def _student(iid, uid):
    return f"/institutions/{iid}/students/{uid}/reset-password"


@pytest.mark.parametrize("key", ["fac", "admin", "stu"])
async def test_super_admin_resets_any_user_with_a_link(client, ids, key):
    root = await _h(client, "root@example.com")
    before = (await _login(client, f"{key}@example.com")).json()
    r = await client.post(_any(ids[key]), json={"reason": REASON}, headers=root)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["method"] == "link" and body["email_sent"] is False and body["token"]
    # Old password, refresh token and access token all stop at once.
    assert (await _login(client, f"{key}@example.com")).status_code == 401
    assert (await client.post("/auth/refresh", json={"refresh_token": before["refresh_token"]})).status_code == 401
    old = {"Authorization": f"Bearer {before['access_token']}"}
    assert (await client.put("/auth/me/language", json={"language": "hi"}, headers=old)).status_code == 403
    done = await client.post("/auth/password/reset-confirm", json={"token": body["token"], "new_password": OWN})
    assert done.status_code == 204
    me = await client.get("/auth/me", headers=await _h(client, f"{key}@example.com", OWN))
    assert me.json()["must_change_password"] is False


async def test_a_password_set_by_an_admin_must_be_replaced(client, ids):
    admin = await _h(client, "admin@example.com")
    r = await client.post(_student(ids["a"], ids["stu"]), json={"reason": REASON, "new_password": TEMP}, headers=admin)
    assert r.status_code == 200, r.text
    assert r.json()["method"] == "set_by_admin" and "token" not in r.json() and TEMP not in r.text
    assert (await _login(client, "stu@example.com")).status_code == 401
    h = await _h(client, "stu@example.com", TEMP)
    assert (await client.get("/auth/me", headers=h)).json()["must_change_password"] is True
    blocked = await client.get("/student/exams", headers=h)
    assert blocked.status_code == 403 and "Choose a new password" in blocked.json()["detail"]
    same = await client.post("/auth/password/change", headers=h,
                             json={"current_password": TEMP, "new_password": TEMP})
    assert same.status_code == 400
    ok = await client.post("/auth/password/change", headers=h, json={"current_password": TEMP, "new_password": OWN})
    assert ok.status_code == 204
    assert (await client.get("/student/exams", headers=h)).status_code == 200


async def test_college_admin_scope(client, ids, factory, sessionmaker):
    admin = await _h(client, "admin@example.com")
    body = {"reason": REASON, "new_password": TEMP}
    # Own faculty, itself, and another college's student (through either route).
    for iid, key, code in (("a", "fac", 404), ("a", "admin", 404), ("a", "other", 404), ("b", "other", 403)):
        r = await client.post(_student(ids[iid], ids[key]), json=body, headers=admin)
        assert r.status_code == code, (iid, key, r.text)
    assert (await client.post(_any(ids["stu"]), json=body, headers=admin)).status_code == 403
    # Faculty and students cannot reset anyone.
    for who in ("fac", "stu"):
        r = await client.post(_student(ids["a"], ids["stu"]), json=body, headers=await _h(client, f"{who}@example.com"))
        assert r.status_code == 403
    # A student who is also faculty elsewhere: only the Super Admin.
    async with sessionmaker() as s:
        teacher = await s.scalar(select(Role.id).where(Role.name == RoleName.teacher.value))
        s.add(InstitutionMembership(user_id=ids["stu"], institution_id=ids["b"], status="active"))
        s.add(UserRole(user_id=ids["stu"], role_id=teacher, institution_id=ids["b"]))
        await s.commit()
    shared = await client.post(_student(ids["a"], ids["stu"]), json=body, headers=admin)
    assert shared.status_code == 403 and "Ask the Super Admin" in shared.json()["detail"]
    root = await _h(client, "root@example.com")
    assert (await client.post(_any(ids["stu"]), json=body, headers=root)).status_code == 200


async def test_refusals_change_nothing(client, ids, sessionmaker):
    root = await _h(client, "root@example.com")
    ok = {"reason": REASON}
    assert (await client.post(_any(ids["root"]), json=ok, headers=root)).status_code == 400
    assert (await client.post(_any(ids["root2"]), json=ok, headers=root)).status_code == 403
    assert (await client.post(_any(999999), json=ok, headers=root)).status_code == 404
    assert (await client.post(_any(ids["stu"]), json={"reason": " a "}, headers=root)).status_code == 422
    assert (await client.post(_any(ids["stu"]), json={**ok, "new_password": "short"}, headers=root)).status_code == 422
    for status in ("disabled", "pending"):
        async with sessionmaker() as s:
            (await s.get(User, ids["fac"])).status = status
            await s.commit()
        assert (await client.post(_any(ids["fac"]), json=ok, headers=root)).status_code == 409
    assert (await _login(client, "stu@example.com")).status_code == 200
    async with sessionmaker() as s:
        events = await s.scalars(select(AuditEvent).where(AuditEvent.event_type == "user.password_reset"))
        assert events.all() == []


async def test_a_student_writing_an_exam_is_not_locked_out(client, ids, sessionmaker):
    now = datetime.now(timezone.utc)
    async with sessionmaker() as s:
        exam = Exam(institution_id=ids["a"], title="T", created_by_user_id=ids["admin"], duration_minutes=60)
        s.add(exam)
        await s.flush()
        attempt = ExamAttempt(exam_id=exam.id, institution_id=ids["a"], student_user_id=ids["stu"], snapshot={},
                              started_at=now, deadline_at=now + timedelta(hours=1), status="in_progress")
        s.add(attempt)
        await s.commit()
        aid = attempt.id
    root, admin = await _h(client, "root@example.com"), await _h(client, "admin@example.com")
    for url, h in ((_any(ids["stu"]), root), (_student(ids["a"], ids["stu"]), admin)):
        r = await client.post(url, json={"reason": REASON}, headers=h)
        assert r.status_code == 409 and "writing an exam" in r.json()["detail"]
    async with sessionmaker() as s:
        (await s.get(ExamAttempt, aid)).deadline_at = now - timedelta(minutes=1)
        await s.commit()
    assert (await client.post(_any(ids["stu"]), json={"reason": REASON}, headers=root)).status_code == 200


async def test_emails_and_audit_never_carry_the_password(client, ids, sessionmaker):
    mail = CapturingProvider()
    set_email_provider(mail)
    root = await _h(client, "root@example.com")
    link = (await client.post(_any(ids["fac"]), json={"reason": REASON}, headers=root)).json()
    assert link["email_sent"] is True and link["sent_to"] == "fac@example.com" and "token" not in link
    await client.post(_any(ids["stu"]), json={"reason": REASON, "new_password": TEMP}, headers=root)
    assert len(mail.sent) == 2
    assert "token=" in mail.sent[0].text and TEMP not in mail.sent[1].text and "was reset" in mail.sent[1].subject
    async with sessionmaker() as s:
        events = (await s.scalars(select(AuditEvent).where(
            AuditEvent.event_type == "user.password_reset").order_by(AuditEvent.id))).all()
    assert [e.detail["method"] for e in events] == ["link", "set_by_admin"]
    assert all(e.institution_id == ids["a"] and e.actor_user_id == ids["root"]
               and e.detail["reason"] == REASON and TEMP not in str(e.detail) for e in events)


async def test_changing_your_password_keeps_this_browser_signed_in(client, ids):
    cookie = {"X-Refresh-Cookie": "1"}
    other = (await _login(client, "fac@example.com")).json()["refresh_token"]
    r = await client.post("/auth/login", json={"email": "fac@example.com", "password": OLD}, headers=cookie)
    mine = r.cookies["mm_refresh"]
    r = await client.post(
        "/auth/password/change", json={"current_password": OLD, "new_password": OWN},
        headers={"Authorization": f"Bearer {r.json()['access_token']}", "Cookie": f"mm_refresh={mine}"},
    )
    assert r.status_code == 204, r.text
    client.cookies.clear()
    assert (await client.post("/auth/refresh", json={"refresh_token": mine})).status_code == 200
    assert (await client.post("/auth/refresh", json={"refresh_token": other})).status_code == 401

"""US-44: Super Admin creates staff or students in any college."""
from __future__ import annotations

import re

import pytest
from sqlalchemy import select

from app.email import set_email_provider
from app.email.providers import CapturingProvider
from app.models import (
    AuditEvent, InstitutionMembership, Role, RoleName, StudentProfile, UserRole,
)

TOKEN_RE = re.compile(r"\?token=([A-Za-z0-9_\-%]+)")


async def _headers(client, email, password="Password123!"):
    r = await client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
async def setup(client, factory):
    """College ABC with a CSE department, programme BTCSE, batch 2023-27 and sections A/B."""
    inst = await factory.institution("ABC", name="ABC Engineering")
    await factory.user(email="admin@abc.edu", role=RoleName.institution_admin, institution=inst)
    await factory.user(email="root@platform.example.com", is_super_admin=True)
    ah = await _headers(client, "admin@abc.edu")
    base = f"/institutions/{inst.id}"
    dept = (await client.post(f"{base}/departments", json={"name": "CSE"}, headers=ah)).json()["id"]
    pid = (await client.post(f"{base}/programmes", json={"department_id": dept, "name": "B.Tech CSE",
                                                         "code": "BTCSE", "level": "ug", "semesters": 8},
                             headers=ah)).json()["id"]
    batch = (await client.post(f"{base}/batches", json={"programme_id": pid, "name": "2023-27",
                                                        "current_semester": 3, "sections": ["A", "B"]},
                               headers=ah)).json()
    sh = await _headers(client, "root@platform.example.com")
    return {"inst": inst, "sh": sh, "ah": ah, "dept": dept, "pid": pid, "batch": batch,
            "url": f"/admin/institutions/{inst.id}/users"}


def _student(s, roll="23CS001", **kw):
    body = {"full_name": "Asha Rao", "roles": ["student"], "roll_number": roll, "programme_id": s["pid"],
            "batch_id": s["batch"]["id"], "section_id": s["batch"]["sections"][0]["id"]}
    body.update(kw)
    return body


async def test_create_faculty_emails_link_and_audits(client, setup, sessionmaker):
    box = CapturingProvider()
    set_email_provider(box)
    s = setup
    r = await client.post(s["url"], json={"full_name": "Dr.  Rao", "email": "Rao@ABC.edu", "roles": ["teacher"],
                                         "department_id": s["dept"]}, headers=s["sh"])
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["email_sent"] is True and body["sent_to"] == "rao@abc.edu" and "token" not in body
    assert body["full_name"] == "Dr. Rao"
    msg = box.sent[-1]
    assert msg.to == "rao@abc.edu" and "ABC Engineering" in msg.subject
    token = TOKEN_RE.search(msg.text).group(1)
    ok = await client.post("/auth/password/reset-confirm", json={"token": token, "new_password": "Faculty#Rao2026"})
    assert ok.status_code == 204, ok.text
    login = await client.post("/auth/login", json={"email": "rao@abc.edu", "password": "Faculty#Rao2026"})
    assert login.status_code == 200
    async with sessionmaker() as db:
        m = await db.scalar(select(InstitutionMembership).where(InstitutionMembership.user_id == body["user_id"]))
        assert m.institution_id == s["inst"].id and m.department_id == s["dept"] and m.register_number is None
        roles = (await db.scalars(select(Role.name).join(UserRole, UserRole.role_id == Role.id)
                                  .where(UserRole.user_id == body["user_id"]))).all()
        assert roles == ["teacher"]
        ev = await db.scalar(select(AuditEvent).where(AuditEvent.event_type == "user.created_by_platform"))
        assert ev.institution_id == s["inst"].id and ev.target == str(body["user_id"])
        assert ev.detail["roles"] == ["teacher"] and ev.detail["department_id"] == s["dept"]
        assert "rao" not in str(ev.detail).lower()


async def test_create_student_link_shown_and_roll_number_login(client, setup, sessionmaker):
    s = setup
    r = await client.post(s["url"], json=_student(s), headers=s["sh"])
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["email_sent"] is False and body["token"] and body["roll_number"] == "23CS001"
    assert body["institution_code"] == "ABC"
    ok = await client.post("/auth/password/reset-confirm",
                           json={"token": body["token"], "new_password": "Student#Asha2026"})
    assert ok.status_code == 204, ok.text
    login = await client.post("/auth/login", json={"institution_code": "abc", "register_number": "23CS001",
                                                   "password": "Student#Asha2026"})
    assert login.status_code == 200, login.text
    async with sessionmaker() as db:
        p = await db.scalar(select(StudentProfile).where(StudentProfile.user_id == body["user_id"]))
        assert (p.programme_id, p.batch_id, p.section_id) == (s["pid"], s["batch"]["id"], s["batch"]["sections"][0]["id"])
        assert p.current_semester == 3 and p.legacy_derived is False
    # The student shows up in the college admin's student records.
    listed = (await client.get(f"/institutions/{s['inst'].id}/students", headers=s["ah"])).json()
    assert any(row.get("roll_number") == "23CS001" for row in listed["items"])


async def test_duplicate_roll_number_refused(client, setup):
    s = setup
    assert (await client.post(s["url"], json=_student(s), headers=s["sh"])).status_code == 201
    for roll in ("23CS001", "23cs001", " 23CS001 "):
        r = await client.post(s["url"], json=_student(s, roll=roll, full_name="Other"), headers=s["sh"])
        assert r.status_code == 409 and r.json()["detail"] == "This roll number is already used in this college"


async def test_duplicate_email_refused(client, setup):
    s = setup
    r = await client.post(s["url"], json={"full_name": "X", "email": "admin@abc.edu", "roles": ["teacher"]},
                          headers=s["sh"])
    assert r.status_code == 409 and r.json()["detail"].startswith("An account with this email already exists. Invite this email")


async def test_validation_rules(client, setup, factory):
    s = setup
    other = await factory.institution("OTH")
    cases = [
        ({"full_name": "X", "email": "x@abc.edu", "roles": []}, "Choose at least one role"),
        ({"full_name": "X", "roles": ["teacher"]}, "Staff accounts need an email address"),
        ({"full_name": "X", "email": "x@abc.edu", "roles": ["teacher"], "roll_number": "1"}, "Only students have a roll number"),
        (_student(s, roles=["student", "teacher"], email="x@abc.edu"), "A student cannot also have a staff or reviewer role"),
        ({"full_name": "X", "roles": ["student"], "roll_number": "9"}, "A student needs a programme, batch, section"),
        (_student(s, section_id=s["batch"]["sections"][1]["id"] + 999), "Choose a section of that batch"),
        (_student(s, current_semester=9), "Semester must be a number from 1 to 8"),
        ({"full_name": "X", "email": "x@abc.edu", "roles": ["teacher"], "department_id": 99999}, "Choose a department of this college"),
    ]
    for body, detail in cases:
        r = await client.post(s["url"], json=body, headers=s["sh"])
        assert r.status_code == 422, (body, r.text)
        assert r.json()["detail"] == detail
    # Another college's programme cannot be used.
    r = await client.post(f"/admin/institutions/{other.id}/users", json=_student(s), headers=s["sh"])
    assert r.status_code == 422 and r.json()["detail"] == "Choose a programme of this college"
    assert (await client.post("/admin/institutions/999999/users", json=_student(s), headers=s["sh"])).status_code == 404


async def test_multiple_roles_and_central_reviewer(client, setup, sessionmaker):
    s = setup
    r = await client.post(s["url"], json={"full_name": "Dr. Iyer", "email": "iyer@abc.edu",
                                         "roles": ["institution_admin", "teacher"], "central_reviewer": True},
                          headers=s["sh"])
    assert r.status_code == 201, r.text
    uid = r.json()["user_id"]
    # Reviewer only: platform account with no college membership.
    r2 = await client.post(s["url"], json={"full_name": "Reviewer", "email": "rev@platform.example.com",
                                          "central_reviewer": True}, headers=s["sh"])
    assert r2.status_code == 201, r2.text
    async with sessionmaker() as db:
        rows = (await db.execute(select(Role.name, UserRole.institution_id).join(UserRole, UserRole.role_id == Role.id)
                                 .where(UserRole.user_id == uid))).all()
        assert set(rows) == {("institution_admin", s["inst"].id), ("teacher", s["inst"].id),
                             ("central_academic_reviewer", None)}
        assert await db.scalar(select(InstitutionMembership).where(
            InstitutionMembership.user_id == r2.json()["user_id"])) is None


async def test_only_super_admin(client, setup):
    s = setup
    assert (await client.post(s["url"], json=_student(s), headers=s["ah"])).status_code == 403
    assert (await client.get(s["url"].replace("/users", "/user-options"), headers=s["ah"])).status_code == 403
    assert (await client.post(s["url"], json=_student(s))).status_code == 401


async def test_user_options(client, setup):
    s = setup
    r = await client.get(s["url"].replace("/users", "/user-options"), headers=s["sh"])
    assert r.status_code == 200
    data = r.json()
    assert [d["name"] for d in data["departments"]] == ["CSE"]
    prog = data["programmes"][0]
    assert prog["code"] == "BTCSE" and prog["semesters"] == 8
    assert prog["batches"][0]["name"] == "2023-27"
    assert [x["name"] for x in prog["batches"][0]["sections"]] == ["A", "B"]


async def test_department_in_use_by_member_cannot_be_deleted(client, setup):
    s = setup
    # Programme also references the department; check the member is named too.
    await client.post(s["url"], json={"full_name": "Dr. Rao", "email": "rao@abc.edu", "roles": ["teacher"],
                                     "department_id": s["dept"]}, headers=s["sh"])
    r = await client.delete(f"/institutions/{s['inst'].id}/departments/{s['dept']}", headers=s["ah"])
    assert r.status_code == 409 and "institution memberships" in r.json()["detail"]

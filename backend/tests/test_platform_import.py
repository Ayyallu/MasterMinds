"""US-45: Super Admin bulk-imports students or staff into a chosen college."""
from __future__ import annotations

import pytest
from sqlalchemy import func, select

from app.email import set_email_provider
from app.email.providers import CapturingProvider
from app.models import AuditEvent, InstitutionMembership, Role, RoleName, StudentProfile, User, UserRole


async def _headers(client, email, password="Password123!"):
    r = await client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
async def setup(client, factory):
    inst = await factory.institution("ABC", name="ABC Engineering")
    await factory.user(email="admin@abc.edu", role=RoleName.institution_admin, institution=inst)
    await factory.user(email="root@platform.example.com", is_super_admin=True)
    ah = await _headers(client, "admin@abc.edu")
    base = f"/institutions/{inst.id}"
    dept = (await client.post(f"{base}/departments", json={"name": "Computer Science", "code": "CSE"}, headers=ah)).json()["id"]
    pid = (await client.post(f"{base}/programmes", json={"department_id": dept, "name": "B.Tech CSE",
                                                         "code": "BTCSE", "level": "ug", "semesters": 8},
                             headers=ah)).json()["id"]
    await client.post(f"{base}/batches", json={"programme_id": pid, "name": "2023-27", "current_semester": 3,
                                               "sections": ["A", "B"]}, headers=ah)
    sh = await _headers(client, "root@platform.example.com")
    return {"inst": inst, "sh": sh, "ah": ah, "dept": dept, "url": f"/admin/institutions/{inst.id}/import"}


def _students(n: int, bad: int = 0) -> str:
    lines = ["roll_number,full_name,email,programme_code,batch,section"]
    lines += [f"23CS{i:03d},Student {i},,BTCSE,2023-27,{'A' if i % 2 else 'B'}" for i in range(1, n + 1)]
    lines += [f"23ZZ{i:03d},Bad {i},,MBA,2023-27,A" for i in range(1, bad + 1)]
    return "\n".join(lines) + "\n"


STAFF = (
    "full_name,email,role,department\n"
    "Dr. Rao,Rao@abc.edu,Faculty,CSE\n"
    "Ms. Iyer,iyer@abc.edu,Faculty;College Admin,Computer Science\n"
    "Mr. Bad,bad@abc.edu,Dean,CSE\n"
    "Mr. Dept,dept@abc.edu,Faculty,MECH\n"
    "Dup Rao,rao@abc.edu,Faculty,\n"
    "Admin Again,admin@abc.edu,Faculty,CSE\n"
)


async def _count(sessionmaker, model, *where):
    async with sessionmaker() as db:
        return await db.scalar(select(func.count()).select_from(model).where(*where))


async def test_student_preview_then_import_then_retry(client, setup, sessionmaker):
    s = setup
    csv_text = _students(500, bad=3)
    r = await client.post(s["url"], json={"kind": "students", "csv_text": csv_text}, headers=s["sh"])
    assert r.status_code == 200, r.text
    p = r.json()
    assert (p["committed"], p["created"], p["updated"], p["error_rows"]) == (False, 500, 0, 3)
    assert await _count(sessionmaker, StudentProfile, StudentProfile.institution_id == s["inst"].id) == 0

    # A half-finished import: the first 200 rows were saved.
    first = "\n".join(csv_text.splitlines()[:201]) + "\n"
    r = await client.post(s["url"], json={"kind": "students", "csv_text": first, "commit": True}, headers=s["sh"])
    assert r.json()["created"] == 200
    # Running the full file again creates the rest and only updates the first 200.
    r = await client.post(s["url"], json={"kind": "students", "csv_text": csv_text, "commit": True}, headers=s["sh"])
    out = r.json()
    assert (out["committed"], out["created"], out["updated"], out["error_rows"]) == (True, 300, 200, 3)
    assert await _count(sessionmaker, InstitutionMembership, InstitutionMembership.institution_id == s["inst"].id,
                        InstitutionMembership.register_number.is_not(None)) == 500
    async with sessionmaker() as db:
        events = (await db.scalars(select(AuditEvent).where(AuditEvent.event_type == "students.imported")
                                   .order_by(AuditEvent.id))).all()
        assert len(events) == 2 and events[-1].institution_id == s["inst"].id
        assert events[-1].detail == {"created": 300, "updated": 200, "errors": 3}


async def test_staff_preview_import_and_retry(client, setup, sessionmaker):
    box = CapturingProvider()
    set_email_provider(box)
    s = setup
    r = await client.post(s["url"], json={"kind": "staff", "csv_text": STAFF}, headers=s["sh"])
    p = r.json()
    assert (p["committed"], p["created"], p["updated"], p["error_rows"]) == (False, 2, 1, 3)
    messages = {e["message"] for e in p["errors"]}
    assert "Unknown role: Dean (use Faculty or College Admin)" in messages
    assert "Department MECH not found in this college" in messages
    assert "Email rao@abc.edu appears more than once in the file" in messages
    assert box.sent == []

    r = await client.post(s["url"], json={"kind": "staff", "csv_text": STAFF, "commit": True}, headers=s["sh"])
    out = r.json()
    assert (out["committed"], out["created"], out["updated"]) == (True, 2, 1)
    assert out["emails_sent"] == 2 and out["emails_not_sent"] == 0 and "token" not in str(out)
    assert sorted(m.to for m in box.sent) == ["iyer@abc.edu", "rao@abc.edu"]
    async with sessionmaker() as db:
        iyer = await db.scalar(select(User).where(User.email == "iyer@abc.edu"))
        roles = set((await db.scalars(select(Role.name).join(UserRole, UserRole.role_id == Role.id)
                                      .where(UserRole.user_id == iyer.id))).all())
        assert roles == {"teacher", "institution_admin"}
        m = await db.scalar(select(InstitutionMembership).where(InstitutionMembership.user_id == iyer.id))
        assert m.department_id == s["dept"] and m.institution_id == s["inst"].id
        admin = await db.scalar(select(User).where(User.email == "admin@abc.edu"))
        assert admin.full_name == "Admin Again"
        ev = (await db.scalars(select(AuditEvent).where(AuditEvent.event_type == "staff.imported"))).all()
        assert len(ev) == 1 and ev[0].institution_id == s["inst"].id
        assert ev[0].detail == {"created": 2, "updated": 1, "errors": 3, "by_platform": True}
        assert "abc.edu" not in str(ev[0].detail)

    # Same file again: nothing new, no more emails.
    r = await client.post(s["url"], json={"kind": "staff", "csv_text": STAFF, "commit": True}, headers=s["sh"])
    assert (r.json()["created"], r.json()["updated"]) == (0, 3)
    assert len(box.sent) == 2
    assert await _count(sessionmaker, User, User.email == "rao@abc.edu") == 1


async def test_staff_rows_refused_for_other_accounts(client, setup, factory):
    s = setup
    other = await factory.institution("OTH")
    await factory.user(email="elsewhere@oth.edu", role=RoleName.teacher, institution=other)
    await factory.user(email="stud@abc.edu", role=RoleName.student, institution=s["inst"], register_number="S1")
    csv_text = ("name,email,role\nX,elsewhere@oth.edu,faculty\nY,stud@abc.edu,faculty\n"
                "Z,root@platform.example.com,faculty\nW,not-an-email,faculty\n")
    r = await client.post(s["url"], json={"kind": "staff", "csv_text": csv_text}, headers=s["sh"])
    assert [e["message"] for e in r.json()["errors"]] == [
        "Email elsewhere@oth.edu belongs to an account outside this college",
        "Email stud@abc.edu belongs to a student of this college",
        "Email root@platform.example.com belongs to a platform account",
        "Invalid email: not-an-email",
    ]
    r = await client.post(s["url"], json={"kind": "staff", "csv_text": "full_name,email\nA,a@abc.edu\n"}, headers=s["sh"])
    assert r.json()["errors"] == [{"row": 0, "message": "Missing columns: role"}]


async def test_only_super_admin_and_unknown_college(client, setup):
    s = setup
    body = {"kind": "staff", "csv_text": STAFF}
    assert (await client.post(s["url"], json=body, headers=s["ah"])).status_code == 403
    assert (await client.post("/admin/institutions/99999/import", json=body, headers=s["sh"])).status_code == 404
    assert (await client.post(s["url"], json={"kind": "parents", "csv_text": "x"}, headers=s["sh"])).status_code == 422

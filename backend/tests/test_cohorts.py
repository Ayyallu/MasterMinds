"""US-30: batches, sections, student academic details, CSV import and promotion."""
from __future__ import annotations

from sqlalchemy import select

from app.models import (
    AuditEvent, Batch, CourseOffering, CourseRegistration, OfferingSection, Programme, RoleName,
    StudentProfile, User,
)


async def _headers(client, email, password="Password123!"):
    r = await client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def _setup(client, factory, code="COL1"):
    inst = await factory.institution(code)
    await factory.user(email=f"admin@{code}.edu", role=RoleName.institution_admin, institution=inst)
    h = await _headers(client, f"admin@{code}.edu")
    base = f"/institutions/{inst.id}"
    dept = (await client.post(f"{base}/departments", json={"name": "CSE"}, headers=h)).json()["id"]
    prog = await client.post(f"{base}/programmes", json={"department_id": dept, "name": "B.Tech CSE", "code": "BTCSE",
                                                         "level": "ug", "semesters": 8}, headers=h)
    return inst, h, base, prog.json()["id"]


async def _batch(client, base, h, pid, **kw):
    body = {"programme_id": pid, "name": "2023-27", "start_year": 2023, "end_year": 2027,
            "current_semester": 4, "sections": ["A", "B", "C"]}
    body.update(kw)
    r = await client.post(f"{base}/batches", json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


CSV = (
    "roll_number,full_name,email,programme_code,batch,section,current_semester\n"
    "23CS001,Asha Rao,asha@student.example.com,BTCSE,2023-27,A,4\n"
    "23CS002,Bala K,,btcse,2023-27,b,\n"
    "23CS003,Chitra S,chitra@student.example.com,MBA,2023-27,A,4\n"
    "23CS004,Dev P,dev@student.example.com,BTCSE,2023-27,D,4\n"
    "23CS005,Esha M,not-an-email,BTCSE,2023-27,A,4\n"
    "23CS001,Asha Again,,BTCSE,2023-27,A,4\n"
    "23CS006,Farah N,,BTCSE,2023-27,A,9\n"
    "23CS007,,,BTCSE,2023-27,A,4\n"
)


async def test_create_batch_with_sections(client, factory):
    inst, h, base, pid = await _setup(client, factory)
    b = await _batch(client, base, h, pid)
    assert [s["name"] for s in b["sections"]] == ["A", "B", "C"]
    assert b["programme_code"] == "BTCSE" and b["current_semester"] == 4
    listed = (await client.get(f"{base}/batches", params={"programme_id": pid}, headers=h)).json()
    assert [x["name"] for x in listed] == ["2023-27"]
    # Duplicate batch name in the programme, semester out of range, bad years.
    assert (await client.post(f"{base}/batches", json={"programme_id": pid, "name": "2023-27"}, headers=h)).status_code == 409
    assert (await client.post(f"{base}/batches", json={"programme_id": pid, "name": "X", "current_semester": 9}, headers=h)).status_code == 422
    assert (await client.post(f"{base}/batches", json={"programme_id": pid, "name": "Y", "start_year": 2027, "end_year": 2023}, headers=h)).status_code == 422
    # Add, rename and remove a section.
    d = await client.post(f"{base}/batches/{b['id']}/sections", json={"name": "D"}, headers=h)
    assert d.status_code == 201
    assert (await client.post(f"{base}/batches/{b['id']}/sections", json={"name": "a"}, headers=h)).status_code == 409
    assert (await client.put(f"{base}/batches/{b['id']}/sections/{d.json()['id']}", json={"name": "B"}, headers=h)).status_code == 409
    assert (await client.put(f"{base}/batches/{b['id']}/sections/{d.json()['id']}", json={"name": "E"}, headers=h)).status_code == 200
    assert (await client.delete(f"{base}/batches/{b['id']}/sections/{d.json()['id']}", headers=h)).status_code == 204


async def test_import_creates_valid_rows_and_reports_invalid(client, factory, sessionmaker):
    inst, h, base, pid = await _setup(client, factory)
    await _batch(client, base, h, pid)
    url = f"{base}/students/import"
    preview = (await client.post(url, json={"csv_text": CSV}, headers=h)).json()
    assert preview["committed"] is False and preview["created"] == 2 and preview["valid_rows"] == 2
    msgs = {e["row"]: e["message"] for e in preview["errors"]}
    assert msgs == {
        3: "Unknown programme code: MBA",
        4: "Section D not found in batch 2023-27",
        5: "Invalid email: not-an-email",
        6: "Roll number 23CS001 appears more than once in the file",
        7: "Semester must be a number from 1 to 8",
        8: "Missing full_name",
    }
    async with sessionmaker() as s:
        assert (await s.scalar(select(User).where(User.full_name == "Asha Rao"))) is None  # preview writes nothing

    done = (await client.post(url, json={"csv_text": CSV, "commit": True}, headers=h)).json()
    assert done["committed"] is True and done["created"] == 2 and done["error_rows"] == 6
    students = (await client.get(f"{base}/students", headers=h)).json()
    rows = {s["roll_number"]: s for s in students["items"]}
    assert set(rows) == {"23CS001", "23CS002"}
    assert rows["23CS001"]["section"] == "A" and rows["23CS001"]["current_semester"] == 4
    assert rows["23CS002"]["section"] == "B" and rows["23CS002"]["current_semester"] == 4  # batch default
    assert rows["23CS001"]["programme_code"] == "BTCSE" and rows["23CS001"]["batch"] == "2023-27"
    async with sessionmaker() as s:
        ev = (await s.scalars(select(AuditEvent).where(AuditEvent.event_type == "students.imported"))).one()
        assert ev.detail == {"created": 2, "updated": 0, "errors": 6}


async def test_import_updates_existing_students(client, factory, sessionmaker):
    inst, h, base, pid = await _setup(client, factory)
    await _batch(client, base, h, pid)
    url = f"{base}/students/import"
    first = "roll_number,name,email,programme,batch,section,semester\n23CS001,Asha Rao,,BTCSE,2023-27,A,4\n"
    assert (await client.post(url, json={"csv_text": first, "commit": True}, headers=h)).json()["created"] == 1
    again = "roll_number,name,email,programme,batch,section,semester\n23cs001,Asha R,asha@student.example.com,BTCSE,2023-27,C,5\n"
    out = (await client.post(url, json={"csv_text": again, "commit": True}, headers=h)).json()
    assert out["created"] == 0 and out["updated"] == 1, out
    item = (await client.get(f"{base}/students", params={"q": "asha"}, headers=h)).json()["items"][0]
    assert item["full_name"] == "Asha R" and item["section"] == "C" and item["current_semester"] == 5
    assert item["email"] == "asha@student.example.com"
    # A different email for the same roll number is not silently changed.
    other = "roll_number,name,email,programme,batch,section\n23CS001,Asha R,new@student.example.com,BTCSE,2023-27,C\n"
    res = (await client.post(url, json={"csv_text": other, "commit": True}, headers=h)).json()
    assert res["errors"][0]["message"].startswith("Roll number 23CS001 already has a different email")


async def test_import_refuses_staff_roll_numbers_and_taken_emails(client, factory):
    inst, h, base, pid = await _setup(client, factory)
    await _batch(client, base, h, pid)
    await factory.user(email="fac@col1.edu", role=RoleName.teacher, institution=inst, register_number="EMP01")
    await factory.user(email="taken@example.com")
    csv_text = ("roll_number,full_name,email,programme_code,batch,section\n"
                "EMP01,Fake,,BTCSE,2023-27,A\n"
                "23CS010,New,taken@example.com,BTCSE,2023-27,A\n")
    out = (await client.post(f"{base}/students/import", json={"csv_text": csv_text, "commit": True}, headers=h)).json()
    assert [e["message"] for e in out["errors"]] == [
        "Roll number EMP01 belongs to a staff account",
        "Email taken@example.com already belongs to another account",
    ]
    assert out["committed"] is False and out["status"] == "failed"
    missing = (await client.post(f"{base}/students/import", json={"csv_text": "roll_number,full_name\n1,A\n"}, headers=h)).json()
    assert missing["errors"][0]["message"] == "Missing columns: programme_code, batch, section"


async def test_promote_moves_students_and_keeps_earlier_records(client, factory, sessionmaker):
    inst, h, base, pid = await _setup(client, factory)
    b = await _batch(client, base, h, pid)
    csv_text = ("roll_number,full_name,programme_code,batch,section,current_semester\n"
                "23CS001,Asha,BTCSE,2023-27,A,4\n23CS002,Bala,BTCSE,2023-27,B,4\n23CS003,Chitra,BTCSE,2023-27,A,3\n")
    await client.post(f"{base}/students/import", json={"csv_text": csv_text, "commit": True}, headers=h)
    # A semester-4 registration that must survive promotion untouched.
    async with sessionmaker() as s:
        asha = await s.scalar(select(User).where(User.full_name == "Asha"))
        off = CourseOffering(institution_id=inst.id, name="CS401 2025 odd")
        s.add(off)
        await s.flush()
        reg = CourseRegistration(institution_id=inst.id, offering_id=off.id, student_user_id=asha.id, status="active")
        s.add(reg)
        await s.commit()
        reg_id = reg.id

    url = f"{base}/batches/{b['id']}/promote"
    r = await client.post(url, json={"from_semester": 4}, headers=h)
    assert r.status_code == 200 and r.json() == {"batch_id": b["id"], "from_semester": 4, "to_semester": 5,
                                                 "promoted": 2, "not_moved": 1}
    # Repeating the same click is refused rather than promoting twice.
    again = await client.post(url, json={"from_semester": 4}, headers=h)
    assert again.status_code == 409 and "semester 5" in again.json()["detail"]
    sems = {s["roll_number"]: s["current_semester"] for s in (await client.get(f"{base}/students", headers=h)).json()["items"]}
    assert sems == {"23CS001": 5, "23CS002": 5, "23CS003": 3}
    async with sessionmaker() as s:
        reg = await s.get(CourseRegistration, reg_id)
        assert reg.status == "active" and reg.ended_at is None
        assert (await s.get(Batch, b["id"])).current_semester == 5
        ev = (await s.scalars(select(AuditEvent).where(AuditEvent.event_type == "batch.promoted"))).one()
        assert ev.detail["from"] == 4 and ev.detail["to"] == 5


async def test_cannot_promote_past_final_semester(client, factory):
    inst, h, base, pid = await _setup(client, factory)
    b = await _batch(client, base, h, pid, name="2021-25", current_semester=8, sections=[])
    r = await client.post(f"{base}/batches/{b['id']}/promote", json={"from_semester": 8}, headers=h)
    assert r.status_code == 409 and "final semester" in r.json()["detail"]


async def test_batches_and_sections_in_use_cannot_be_deleted(client, factory, sessionmaker):
    inst, h, base, pid = await _setup(client, factory)
    b = await _batch(client, base, h, pid)
    await client.post(f"{base}/students/import", json={"csv_text": "roll_number,full_name,programme_code,batch,section\n1,Asha,BTCSE,2023-27,A\n", "commit": True}, headers=h)
    sec_a = next(s for s in b["sections"] if s["name"] == "A")
    sec_b = next(s for s in b["sections"] if s["name"] == "B")
    r = await client.delete(f"{base}/batches/{b['id']}/sections/{sec_a['id']}", headers=h)
    assert r.status_code == 409 and "1 student" in r.json()["detail"]
    async with sessionmaker() as s:
        off = CourseOffering(institution_id=inst.id, name="CS401")
        s.add(off)
        await s.flush()
        s.add(OfferingSection(offering_id=off.id, section_id=sec_b["id"]))
        await s.commit()
    r = await client.delete(f"{base}/batches/{b['id']}/sections/{sec_b['id']}", headers=h)
    assert r.status_code == 409 and "1 course offering" in r.json()["detail"]
    r = await client.delete(f"{base}/batches/{b['id']}", headers=h)
    assert r.status_code == 409 and "1 student" in r.json()["detail"]
    # The programme now counts the batch and the student.
    prog = (await client.get(f"{base}/programmes", headers=h)).json()[0]
    assert prog["batch_count"] == 1 and prog["student_count"] == 1
    empty = await _batch(client, base, h, pid, name="2024-28", sections=["A"])
    assert (await client.delete(f"{base}/batches/{empty['id']}", headers=h)).status_code == 204


async def test_student_filters(client, factory):
    inst, h, base, pid = await _setup(client, factory)
    b = await _batch(client, base, h, pid)
    rows = "".join(f"23CS{i:03d},Student {i},BTCSE,2023-27,{'AB'[i % 2]},4\n" for i in range(1, 6))
    await client.post(f"{base}/students/import", json={"csv_text": "roll_number,full_name,programme_code,batch,section\n" + rows, "commit": True}, headers=h)
    sec_b = next(s for s in b["sections"] if s["name"] == "B")["id"]
    got = (await client.get(f"{base}/students", params={"section_id": sec_b}, headers=h)).json()
    assert got["total"] == 3 and {i["section"] for i in got["items"]} == {"B"}
    assert (await client.get(f"{base}/students", params={"q": "23cs004"}, headers=h)).json()["total"] == 1
    assert (await client.get(f"{base}/students", params={"semester": 5}, headers=h)).json()["total"] == 0
    batches = (await client.get(f"{base}/batches", headers=h)).json()
    assert {s["name"]: s["student_count"] for s in batches[0]["sections"]} == {"A": 2, "B": 3, "C": 0}


async def test_isolation_roles_and_legacy(client, factory, sessionmaker):
    inst1, h1, base1, p1 = await _setup(client, factory, "COLA")
    inst2, h2, base2, p2 = await _setup(client, factory, "COLB")
    b1 = await _batch(client, base1, h1, p1)
    # College B cannot touch college A's batch or programme.
    assert (await client.post(f"{base2}/batches", json={"programme_id": p1, "name": "X"}, headers=h2)).status_code == 404
    assert (await client.post(f"{base2}/batches/{b1['id']}/promote", json={"from_semester": 4}, headers=h2)).status_code == 404
    assert (await client.get(f"{base1}/students", headers=h2)).status_code == 403
    # College B's import cannot use A's programme code to reach A's batches.
    await _batch(client, base2, h2, p2, name="2022-26")
    out = (await client.post(f"{base2}/students/import", json={"csv_text": "roll_number,full_name,programme_code,batch,section\n1,X,BTCSE,2023-27,A\n"}, headers=h2)).json()
    assert out["errors"][0]["message"] == "Batch 2023-27 not found in programme BTCSE"
    # Faculty may list batches but not change them or see the student list.
    await factory.user(email="fac@cola.edu", role=RoleName.teacher, institution=inst1)
    hf = await _headers(client, "fac@cola.edu")
    assert (await client.get(f"{base1}/batches", headers=hf)).status_code == 200
    assert (await client.post(f"{base1}/batches/{b1['id']}/promote", json={"from_semester": 4}, headers=hf)).status_code == 403
    assert (await client.get(f"{base1}/students", headers=hf)).status_code == 403
    # Migrated batches are read-only.
    async with sessionmaker() as s:
        legacy = Programme(institution_id=inst1.id, name="Unassigned programme", code="_LEGACY",
                           level="legacy", semesters=8, is_legacy=True)
        s.add(legacy)
        await s.flush()
        lb = Batch(institution_id=inst1.id, programme_id=legacy.id, name="Year 2", current_semester=3)
        s.add(lb)
        await s.commit()
        lbid, lpid = lb.id, legacy.id
    assert (await client.post(f"{base1}/batches/{lbid}/promote", json={"from_semester": 3}, headers=h1)).status_code == 409
    assert (await client.post(f"{base1}/batches", json={"programme_id": lpid, "name": "New"}, headers=h1)).status_code == 409
    listed = (await client.get(f"{base1}/batches", headers=h1)).json()
    assert listed[-1]["is_legacy"] is True and listed[-1]["programme_code"] is None

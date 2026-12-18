"""US-28: programmes under departments."""
from __future__ import annotations

from sqlalchemy import select

from app.models import AuditEvent, Batch, Course, Programme, ProgrammeCourse, RoleName


async def _headers(client, email):
    r = await client.post("/auth/login", json={"email": email, "password": "Password123!"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def _setup(client, factory, code="COL1"):
    inst = await factory.institution(code)
    await factory.user(email=f"admin@{code}.edu", role=RoleName.institution_admin, institution=inst)
    h = await _headers(client, f"admin@{code}.edu")
    dept = await client.post(f"/institutions/{inst.id}/departments", json={"name": "Computer Science", "code": "CSE"}, headers=h)
    assert dept.status_code == 201, dept.text
    return inst, h, dept.json()["id"]


def _body(dept_id, **kw):
    body = {"department_id": dept_id, "name": "B.Tech Computer Science", "code": "btcse",
            "level": "ug", "semesters": 8, "regulation": "R2023"}
    body.update(kw)
    return body


async def test_create_programme_lists_under_department(client, factory, sessionmaker):
    inst, h, dept = await _setup(client, factory)
    r = await client.post(f"/institutions/{inst.id}/programmes", json=_body(dept), headers=h)
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["code"] == "BTCSE" and p["department_name"] == "Computer Science"
    assert p["semester_list"] == [1, 2, 3, 4, 5, 6, 7, 8]
    assert p["regulation"] == "R2023" and p["is_legacy"] is False

    lst = await client.get(f"/institutions/{inst.id}/programmes", params={"department_id": dept}, headers=h)
    assert [x["code"] for x in lst.json()] == ["BTCSE"]
    other = await client.get(f"/institutions/{inst.id}/programmes", params={"department_id": dept + 999}, headers=h)
    assert other.json() == []
    async with sessionmaker() as s:
        ev = (await s.scalars(select(AuditEvent).where(AuditEvent.event_type == "programme.created"))).all()
        assert len(ev) == 1 and ev[0].institution_id == inst.id


async def test_validation_rules(client, factory):
    inst, h, dept = await _setup(client, factory)
    url = f"/institutions/{inst.id}/programmes"
    assert (await client.post(url, json=_body(dept, semesters=0), headers=h)).status_code == 422
    assert (await client.post(url, json=_body(dept, semesters=13), headers=h)).status_code == 422
    assert (await client.post(url, json=_body(dept, level="legacy"), headers=h)).status_code == 422
    assert (await client.post(url, json=_body(dept, code="_LEGACY"), headers=h)).status_code == 422
    assert (await client.post(url, json=_body(dept, code="BT CSE"), headers=h)).status_code == 422
    for n in (1, 12):
        r = await client.post(url, json=_body(dept, code=f"P{n}", semesters=n), headers=h)
        assert r.status_code == 201 and len(r.json()["semester_list"]) == n


async def test_duplicate_code_refused(client, factory):
    inst, h, dept = await _setup(client, factory)
    url = f"/institutions/{inst.id}/programmes"
    assert (await client.post(url, json=_body(dept), headers=h)).status_code == 201
    dup = await client.post(url, json=_body(dept, code="BTCSE", name="Other"), headers=h)
    assert dup.status_code == 409 and dup.json()["detail"] == "A programme with this code already exists"
    # Case-insensitive, and also on edit.
    second = await client.post(url, json=_body(dept, code="MTCSE", level="pg", semesters=4), headers=h)
    edit = await client.put(f"{url}/{second.json()['id']}", json=_body(dept, code="BtCse"), headers=h)
    assert edit.status_code == 409 and edit.json()["detail"] == "A programme with this code already exists"


async def test_same_code_allowed_in_another_college(client, factory):
    inst1, h1, d1 = await _setup(client, factory, "COLA")
    inst2, h2, d2 = await _setup(client, factory, "COLB")
    assert (await client.post(f"/institutions/{inst1.id}/programmes", json=_body(d1), headers=h1)).status_code == 201
    assert (await client.post(f"/institutions/{inst2.id}/programmes", json=_body(d2), headers=h2)).status_code == 201


async def test_programme_in_use_cannot_be_deleted(client, factory, sessionmaker):
    inst, h, dept = await _setup(client, factory)
    url = f"/institutions/{inst.id}/programmes"
    pid = (await client.post(url, json=_body(dept), headers=h)).json()["id"]
    async with sessionmaker() as s:
        course = Course(institution_id=inst.id, name="Data Structures", code="CS201")
        s.add(course)
        await s.flush()
        s.add(ProgrammeCourse(programme_id=pid, course_id=course.id, semester=3))
        s.add(Batch(institution_id=inst.id, programme_id=pid, name="2023-27", start_year=2023, end_year=2027, current_semester=5))
        await s.commit()
    r = await client.delete(f"{url}/{pid}", headers=h)
    assert r.status_code == 409
    assert "1 batch" in r.json()["detail"] and "1 course" in r.json()["detail"]
    # Fewer semesters than the batch / course placement is refused too.
    r = await client.put(f"{url}/{pid}", json=_body(dept, semesters=4), headers=h)
    assert r.status_code == 409 and "semester 5" in r.json()["detail"]
    r = await client.put(f"{url}/{pid}", json=_body(dept, semesters=2), headers=h)
    assert r.status_code == 409 and "semester 3" in r.json()["detail"]
    # Edit that keeps every semester works.
    r = await client.put(f"{url}/{pid}", json=_body(dept, semesters=6, name="B.Tech CSE"), headers=h)
    assert r.status_code == 200 and r.json()["name"] == "B.Tech CSE" and r.json()["batch_count"] == 1


async def test_unused_programme_deleted(client, factory):
    inst, h, dept = await _setup(client, factory)
    url = f"/institutions/{inst.id}/programmes"
    pid = (await client.post(url, json=_body(dept), headers=h)).json()["id"]
    assert (await client.delete(f"{url}/{pid}", headers=h)).status_code == 204
    assert (await client.delete(f"{url}/{pid}", headers=h)).status_code == 404


async def test_department_with_programmes_cannot_be_deleted(client, factory):
    inst, h, dept = await _setup(client, factory)
    await client.post(f"/institutions/{inst.id}/programmes", json=_body(dept), headers=h)
    r = await client.delete(f"/institutions/{inst.id}/departments/{dept}", headers=h)
    assert r.status_code == 409 and "programmes" in r.json()["detail"]


async def test_legacy_programme_is_read_only(client, factory, sessionmaker):
    inst, h, dept = await _setup(client, factory)
    async with sessionmaker() as s:
        legacy = Programme(institution_id=inst.id, name="Unassigned programme", code="_LEGACY",
                           level="legacy", semesters=8, is_legacy=True)
        s.add(legacy)
        await s.commit()
        lid = legacy.id
    url = f"/institutions/{inst.id}/programmes"
    lst = (await client.get(url, headers=h)).json()
    assert lst[-1]["is_legacy"] is True
    assert (await client.put(f"{url}/{lid}", json=_body(dept), headers=h)).status_code == 409
    assert (await client.delete(f"{url}/{lid}", headers=h)).status_code == 409


async def test_tenant_and_role_isolation(client, factory):
    inst1, h1, d1 = await _setup(client, factory, "COLA")
    inst2, h2, d2 = await _setup(client, factory, "COLB")
    pid = (await client.post(f"/institutions/{inst1.id}/programmes", json=_body(d1), headers=h1)).json()["id"]
    # Another college's admin cannot read, edit or delete it, nor use its department.
    assert (await client.get(f"/institutions/{inst1.id}/programmes", headers=h2)).status_code == 403
    assert (await client.put(f"/institutions/{inst2.id}/programmes/{pid}", json=_body(d2), headers=h2)).status_code == 404
    assert (await client.delete(f"/institutions/{inst2.id}/programmes/{pid}", headers=h2)).status_code == 404
    assert (await client.post(f"/institutions/{inst2.id}/programmes", json=_body(d1), headers=h2)).status_code == 404
    # Faculty may read but not write; students may not read.
    await factory.user(email="fac@cola.edu", role=RoleName.teacher, institution=inst1)
    await factory.user(email="stu@cola.edu", role=RoleName.student, institution=inst1)
    hf = await _headers(client, "fac@cola.edu")
    hs = await _headers(client, "stu@cola.edu")
    assert (await client.get(f"/institutions/{inst1.id}/programmes", headers=hf)).status_code == 200
    assert (await client.post(f"/institutions/{inst1.id}/programmes", json=_body(d1, code="X1"), headers=hf)).status_code == 403
    assert (await client.get(f"/institutions/{inst1.id}/programmes", headers=hs)).status_code == 403

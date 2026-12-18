"""US-29: course catalogue with credits, types and programme semesters."""
from __future__ import annotations

from sqlalchemy import func, select

from app.models import Course, Programme, RoleName


async def _headers(client, email):
    r = await client.post("/auth/login", json={"email": email, "password": "Password123!"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def _setup(client, factory, code="COL1"):
    inst = await factory.institution(code)
    await factory.user(email=f"admin@{code}.edu", role=RoleName.institution_admin, institution=inst)
    h = await _headers(client, f"admin@{code}.edu")
    base = f"/institutions/{inst.id}"
    dept = (await client.post(f"{base}/departments", json={"name": "CSE", "code": "CSE"}, headers=h)).json()["id"]

    async def programme(code, name, semesters=8):
        r = await client.post(f"{base}/programmes", json={"department_id": dept, "name": name, "code": code,
                                                          "level": "ug", "semesters": semesters, "regulation": "R2023"}, headers=h)
        assert r.status_code == 201, r.text
        return r.json()["id"]

    return inst, h, base, dept, programme


OS = {"code": "CS301", "name": "Operating Systems", "credits": 4, "course_type": "theory", "regulation": "R2023"}


async def test_add_new_course_to_programme_semester(client, factory):
    inst, h, base, dept, programme = await _setup(client, factory)
    btech = await programme("BTCSE", "B.Tech CSE")
    r = await client.post(f"{base}/programmes/{btech}/courses", json={"semester": 5, "new_course": OS}, headers=h)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["code"] == "CS301" and body["semester"] == 5 and float(body["credits"]) == 4.0
    assert body["course_type"] == "theory"

    sem5 = (await client.get(f"{base}/programmes/{btech}/courses", params={"semester": 5}, headers=h)).json()
    assert [c["code"] for c in sem5] == ["CS301"]
    assert (await client.get(f"{base}/programmes/{btech}/courses", params={"semester": 4}, headers=h)).json() == []
    # The catalogue lists the course with its new fields.
    cat = (await client.get(f"{base}/courses", headers=h)).json()
    assert cat[0]["regulation"] == "R2023" and cat[0]["course_type"] == "theory"
    # The programme now counts one course.
    progs = (await client.get(f"{base}/programmes", headers=h)).json()
    assert progs[0]["course_count"] == 1


async def test_shared_course_has_one_record(client, factory, sessionmaker):
    inst, h, base, dept, programme = await _setup(client, factory)
    cse = await programme("BTCSE", "B.Tech CSE")
    ece = await programme("BTECE", "B.Tech ECE")
    maths = await client.post(f"{base}/courses", json={"code": "MA101", "name": "Engineering Mathematics",
                                                        "credits": 4, "course_type": "theory"}, headers=h)
    assert maths.status_code == 201, maths.text
    mid = maths.json()["id"]
    for p in (cse, ece):
        r = await client.post(f"{base}/programmes/{p}/courses", json={"semester": 1, "course_id": mid}, headers=h)
        assert r.status_code == 201, r.text
    for p in (cse, ece):
        sem1 = (await client.get(f"{base}/programmes/{p}/courses", params={"semester": 1}, headers=h)).json()
        assert [c["course_id"] for c in sem1] == [mid]
    async with sessionmaker() as s:
        assert await s.scalar(select(func.count()).select_from(Course).where(Course.code == "MA101")) == 1
    # Linking it twice to the same programme is refused.
    dup = await client.post(f"{base}/programmes/{cse}/courses", json={"semester": 2, "course_id": mid}, headers=h)
    assert dup.status_code == 409 and "semester 1" in dup.json()["detail"]


async def test_course_code_unique_per_regulation(client, factory):
    inst, h, base, dept, programme = await _setup(client, factory)
    url = f"{base}/courses"
    assert (await client.post(url, json=OS, headers=h)).status_code == 201
    msg = "This course code already exists for this regulation"
    dup = await client.post(url, json={**OS, "name": "OS again", "code": "cs301"}, headers=h)
    assert dup.status_code == 409 and dup.json()["detail"] == msg
    # Through a programme too.
    btech = await programme("BTCSE", "B.Tech CSE")
    r = await client.post(f"{base}/programmes/{btech}/courses", json={"semester": 5, "new_course": OS}, headers=h)
    assert r.status_code == 409 and r.json()["detail"] == msg
    # Same code under another regulation, or with none, is a different course.
    r19 = await client.post(url, json={**OS, "regulation": "R2019"}, headers=h)
    assert r19.status_code == 201
    assert (await client.post(url, json={**OS, "regulation": None}, headers=h)).status_code == 201
    assert (await client.post(url, json={**OS, "regulation": "  "}, headers=h)).status_code == 409
    # Editing the R2019 course into R2023 collides.
    edit = await client.put(f"{url}/{r19.json()['id']}", json={**OS, "regulation": "R2023"}, headers=h)
    assert edit.status_code == 409 and edit.json()["detail"] == msg
    ok = await client.put(f"{url}/{r19.json()['id']}", json={**OS, "regulation": "R2019", "credits": 3.5}, headers=h)
    assert ok.status_code == 200 and float(ok.json()["credits"]) == 3.5


async def test_course_field_validation(client, factory):
    inst, h, base, dept, programme = await _setup(client, factory)
    url = f"{base}/courses"
    assert (await client.post(url, json={**OS, "credits": 3.3}, headers=h)).status_code == 422
    assert (await client.post(url, json={**OS, "credits": -1}, headers=h)).status_code == 422
    assert (await client.post(url, json={**OS, "course_type": "seminar"}, headers=h)).status_code == 422
    assert (await client.post(url, json={**OS, "code": "   "}, headers=h)).status_code == 422
    # Old clients that send only name/code still work.
    assert (await client.post(url, json={"code": "HS100", "name": "English"}, headers=h)).status_code == 201


async def test_semester_must_exist_in_programme(client, factory):
    inst, h, base, dept, programme = await _setup(client, factory)
    mba = await programme("MBA", "MBA", semesters=4)
    r = await client.post(f"{base}/programmes/{mba}/courses", json={"semester": 5, "new_course": OS}, headers=h)
    assert r.status_code == 422 and "1 to 4" in r.json()["detail"]
    both = await client.post(f"{base}/programmes/{mba}/courses",
                             json={"semester": 1, "new_course": OS, "course_id": 1}, headers=h)
    assert both.status_code == 422


async def test_move_and_remove_keep_the_course(client, factory, sessionmaker):
    inst, h, base, dept, programme = await _setup(client, factory)
    btech = await programme("BTCSE", "B.Tech CSE")
    pc = (await client.post(f"{base}/programmes/{btech}/courses", json={"semester": 5, "new_course": OS}, headers=h)).json()
    mv = await client.put(f"{base}/programmes/{btech}/courses/{pc['id']}", json={"semester": 6}, headers=h)
    assert mv.status_code == 200 and mv.json()["semester"] == 6
    assert (await client.put(f"{base}/programmes/{btech}/courses/{pc['id']}", json={"semester": 9}, headers=h)).status_code == 422
    # A placed course cannot be deleted from the catalogue.
    blocked = await client.delete(f"{base}/courses/{pc['course_id']}", headers=h)
    assert blocked.status_code == 409 and "programme courses" in blocked.json()["detail"]
    assert (await client.delete(f"{base}/programmes/{btech}/courses/{pc['id']}", headers=h)).status_code == 204
    assert (await client.get(f"{base}/programmes/{btech}/courses", headers=h)).json() == []
    async with sessionmaker() as s:
        assert await s.get(Course, pc["course_id"]) is not None


async def test_isolation_and_legacy(client, factory, sessionmaker):
    inst1, h1, base1, d1, programme1 = await _setup(client, factory, "COLA")
    inst2, h2, base2, d2, programme2 = await _setup(client, factory, "COLB")
    p1 = await programme1("BTCSE", "B.Tech CSE")
    p2 = await programme2("BTCSE", "B.Tech CSE")
    c1 = (await client.post(f"{base1}/courses", json=OS, headers=h1)).json()["id"]
    # College B cannot place college A's course or read A's programme.
    r = await client.post(f"{base2}/programmes/{p2}/courses", json={"semester": 1, "course_id": c1}, headers=h2)
    assert r.status_code == 404
    assert (await client.get(f"{base2}/programmes/{p1}/courses", headers=h2)).status_code == 404
    # Same code is fine in another college.
    assert (await client.post(f"{base2}/courses", json=OS, headers=h2)).status_code == 201
    # Faculty can read but not change placements.
    await factory.user(email="fac@cola.edu", role=RoleName.teacher, institution=inst1)
    hf = await _headers(client, "fac@cola.edu")
    assert (await client.get(f"{base1}/programmes/{p1}/courses", headers=hf)).status_code == 200
    assert (await client.post(f"{base1}/programmes/{p1}/courses", json={"semester": 1, "course_id": c1}, headers=hf)).status_code == 403
    # The migrated programme takes no placements.
    async with sessionmaker() as s:
        legacy = Programme(institution_id=inst1.id, name="Unassigned programme", code="_LEGACY",
                           level="legacy", semesters=8, is_legacy=True)
        s.add(legacy)
        await s.commit()
        lid = legacy.id
    r = await client.post(f"{base1}/programmes/{lid}/courses", json={"semester": 1, "course_id": c1}, headers=h1)
    assert r.status_code == 409

"""US-31: course offerings, faculty and registrations."""
from __future__ import annotations

from sqlalchemy import select

from app.models import AuditEvent, CourseRegistration, Exam, RoleName


async def _headers(client, email):
    r = await client.post("/auth/login", json={"email": email, "password": "Password123!"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def _college(client, factory, code="COL1"):
    """Programme B.Tech CSE, batch 2023-27 with sections A, B, C, term Odd 2026, courses CS301 + CS351."""
    inst = await factory.institution(code)
    await factory.user(email=f"admin@{code}.edu", role=RoleName.institution_admin, institution=inst)
    h = await _headers(client, f"admin@{code}.edu")
    base = f"/institutions/{inst.id}"
    dept = (await client.post(f"{base}/departments", json={"name": "CSE"}, headers=h)).json()["id"]
    pid = (await client.post(f"{base}/programmes", json={"department_id": dept, "name": "B.Tech CSE", "code": "BTCSE",
                                                         "level": "ug", "semesters": 8}, headers=h)).json()["id"]
    batch = (await client.post(f"{base}/batches", json={"programme_id": pid, "name": "2023-27", "current_semester": 5,
                                                        "sections": ["A", "B", "C"]}, headers=h)).json()
    sec = {s["name"]: s["id"] for s in batch["sections"]}
    year = (await client.post(f"{base}/academic-years", json={"name": "2026-27", "start_date": "2026-06-01",
                                                              "end_date": "2027-05-31"}, headers=h))
    assert year.status_code == 201, year.text
    term = (await client.post(f"{base}/terms", json={"academic_year_id": year.json()["id"], "name": "Odd 2026"}, headers=h))
    assert term.status_code == 201, term.text
    cs301 = (await client.post(f"{base}/courses", json={"code": "CS301", "name": "Operating Systems", "course_type": "theory"}, headers=h)).json()["id"]
    cs351 = (await client.post(f"{base}/courses", json={"code": "CS351", "name": "Machine Learning", "course_type": "elective"}, headers=h)).json()["id"]
    rows = "".join(f"23CS{i:03d},Student {i},BTCSE,2023-27,{'ABC'[i % 3]}\n" for i in range(1, 13))
    imp = await client.post(f"{base}/students/import", json={"csv_text": "roll_number,full_name,programme_code,batch,section\n" + rows, "commit": True}, headers=h)
    assert imp.json()["created"] == 12, imp.json()
    rao = await factory.user(email=f"rao@{code}.edu", full_name="Dr. Rao", role=RoleName.teacher, institution=inst)
    iyer = await factory.user(email=f"iyer@{code}.edu", full_name="Dr. Iyer", role=RoleName.teacher, institution=inst)
    return {"inst": inst, "h": h, "base": base, "sec": sec, "term": term.json()["id"], "cs301": cs301, "cs351": cs351,
            "rao": rao, "iyer": iyer, "batch": batch["id"]}


async def _students(client, c, section=None):
    params = {"section_id": c["sec"][section]} if section else {}
    return {s["roll_number"]: s["user_id"] for s in (await client.get(f"{c['base']}/students", params=params, headers=c["h"])).json()["items"]}


async def test_core_offering_registers_whole_sections(client, factory, sessionmaker):
    c = await _college(client, factory)
    r = await client.post(f"{c['base']}/offerings", json={
        "course_id": c["cs301"], "term_id": c["term"], "section_ids": [c["sec"]["A"], c["sec"]["B"]],
        "faculty_user_ids": [c["rao"].id]}, headers=c["h"])
    assert r.status_code == 201, r.text
    off = r.json()
    assert off["registered_count"] == 8 and off["registration_mode"] == "section"
    assert off["name"] == "CS301 Operating Systems (Odd 2026)" and off["term_name"] == "Odd 2026 2026-27"
    assert [f["full_name"] for f in off["faculty"]] == ["Dr. Rao"]
    assert {s["name"] for s in off["sections"]} == {"A", "B"}
    detail = (await client.get(f"{c['base']}/offerings/{off['id']}", headers=c["h"])).json()
    ab = {**await _students(client, c, "A"), **await _students(client, c, "B")}
    assert {s["student_user_id"] for s in detail["students"]} == set(ab.values())
    async with sessionmaker() as s:
        ev = (await s.scalars(select(AuditEvent).where(AuditEvent.event_type == "offering.created"))).one()
        assert ev.detail["registered"] == 8

    # Rao sees the offering; Iyer does not.
    hr = await _headers(client, "rao@COL1.edu")
    hi = await _headers(client, "iyer@COL1.edu")
    assert [o["course_code"] for o in (await client.get(f"{c['base']}/offerings", headers=hr)).json()] == ["CS301"]
    assert (await client.get(f"{c['base']}/offerings", headers=hi)).json() == []
    assert (await client.get(f"{c['base']}/offerings/{off['id']}", headers=hr)).status_code == 200
    assert (await client.get(f"{c['base']}/offerings/{off['id']}", headers=hi)).status_code == 404


async def test_elective_registers_chosen_students_only(client, factory):
    c = await _college(client, factory)
    r = await client.post(f"{c['base']}/offerings", json={
        "course_id": c["cs351"], "term_id": c["term"], "registration_mode": "selected",
        "section_ids": list(c["sec"].values()), "faculty_user_ids": [c["iyer"].id]}, headers=c["h"])
    assert r.status_code == 201 and r.json()["registered_count"] == 0
    oid = r.json()["id"]
    eligible = (await client.get(f"{c['base']}/offerings/{oid}/eligible-students", headers=c["h"])).json()
    assert len(eligible) == 12
    chosen = [e["student_user_id"] for e in eligible if e["section"] in ("A", "B", "C")][:5]
    one = await client.post(f"{c['base']}/offerings/{oid}/registrations", json={"student_user_ids": chosen[:1]}, headers=c["h"])
    assert one.json() == {"registered": 1, "already_registered": 0}
    add = await client.post(f"{c['base']}/offerings/{oid}/registrations", json={"student_user_ids": chosen + chosen[:1]}, headers=c["h"])
    assert add.status_code == 200 and add.json() == {"registered": 4, "already_registered": 1}
    detail = (await client.get(f"{c['base']}/offerings/{oid}", headers=c["h"])).json()
    assert sorted(s["student_user_id"] for s in detail["students"]) == sorted(chosen)
    assert len((await client.get(f"{c['base']}/offerings/{oid}/eligible-students", headers=c["h"])).json()) == 7
    # Electives do not pull in whole sections.
    assert (await client.post(f"{c['base']}/offerings/{oid}/registrations/sync-sections", headers=c["h"])).status_code == 409


async def test_registration_outside_offering_sections_refused(client, factory):
    c = await _college(client, factory)
    oid = (await client.post(f"{c['base']}/offerings", json={
        "course_id": c["cs351"], "term_id": c["term"], "registration_mode": "selected",
        "section_ids": [c["sec"]["A"]]}, headers=c["h"])).json()["id"]
    b_student = next(iter((await _students(client, c, "B")).values()))
    r = await client.post(f"{c['base']}/offerings/{oid}/registrations", json={"student_user_ids": [b_student]}, headers=c["h"])
    assert r.status_code == 422 and "not in this offering's sections" in r.json()["detail"]


async def test_section_cannot_have_two_offerings_of_a_course_in_a_term(client, factory):
    c = await _college(client, factory)
    body = {"course_id": c["cs301"], "term_id": c["term"], "section_ids": [c["sec"]["A"]]}
    assert (await client.post(f"{c['base']}/offerings", json=body, headers=c["h"])).status_code == 201
    dup = await client.post(f"{c['base']}/offerings", json={**body, "section_ids": [c["sec"]["A"], c["sec"]["B"]]}, headers=c["h"])
    assert dup.status_code == 409 and dup.json()["detail"] == "Section A already has an offering of CS301 for Odd 2026"
    # Another section is fine.
    assert (await client.post(f"{c['base']}/offerings", json={**body, "section_ids": [c["sec"]["B"]]}, headers=c["h"])).status_code == 201


async def test_edit_sections_and_faculty_keeps_history(client, factory, sessionmaker):
    c = await _college(client, factory)
    oid = (await client.post(f"{c['base']}/offerings", json={
        "course_id": c["cs301"], "term_id": c["term"], "section_ids": [c["sec"]["A"], c["sec"]["B"]],
        "faculty_user_ids": [c["rao"].id]}, headers=c["h"])).json()["id"]
    r = await client.put(f"{c['base']}/offerings/{oid}", json={
        "name": "CS301 OS", "section_ids": [c["sec"]["A"], c["sec"]["C"]], "faculty_user_ids": [c["iyer"].id]}, headers=c["h"])
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["registered"] == 4 and out["dropped"] == 4 and out["registered_count"] == 8
    assert [f["full_name"] for f in out["faculty"]] == ["Dr. Iyer"]
    async with sessionmaker() as s:
        rows = (await s.scalars(select(CourseRegistration).where(CourseRegistration.offering_id == oid))).all()
        assert len(rows) == 12  # 4 dropped rows kept as history
        assert sum(1 for x in rows if x.status == "inactive" and x.ended_at is not None) == 4
    hr = await _headers(client, "rao@COL1.edu")
    assert (await client.get(f"{c['base']}/offerings", headers=hr)).json() == []
    # Drop one student explicitly.
    first = (await client.get(f"{c['base']}/offerings/{oid}", headers=c["h"])).json()["students"][0]["student_user_id"]
    assert (await client.delete(f"{c['base']}/offerings/{oid}/registrations/{first}", headers=c["h"])).status_code == 204
    assert (await client.delete(f"{c['base']}/offerings/{oid}/registrations/{first}", headers=c["h"])).status_code == 404
    assert (await client.get(f"{c['base']}/offerings/{oid}", headers=c["h"])).json()["registered_count"] == 7


async def test_students_joining_a_section_later_are_picked_up(client, factory):
    c = await _college(client, factory)
    oid = (await client.post(f"{c['base']}/offerings", json={
        "course_id": c["cs301"], "term_id": c["term"], "section_ids": [c["sec"]["A"]]}, headers=c["h"])).json()["id"]
    await client.post(f"{c['base']}/students/import", json={
        "csv_text": "roll_number,full_name,programme_code,batch,section\n23CS099,Late Joiner,BTCSE,2023-27,A\n",
        "commit": True}, headers=c["h"])
    r = await client.post(f"{c['base']}/offerings/{oid}/registrations/sync-sections", headers=c["h"])
    assert r.json() == {"registered": 1}
    assert (await client.post(f"{c['base']}/offerings/{oid}/registrations/sync-sections", headers=c["h"])).json() == {"registered": 0}


async def test_validation_and_delete(client, factory, sessionmaker):
    c = await _college(client, factory)
    base, h = c["base"], c["h"]
    student = next(iter((await _students(client, c, "A")).values()))
    bad_fac = await client.post(f"{base}/offerings", json={"course_id": c["cs301"], "term_id": c["term"],
                                                           "section_ids": [c["sec"]["A"]], "faculty_user_ids": [student]}, headers=h)
    assert bad_fac.status_code == 422 and bad_fac.json()["detail"] == "Faculty must be active staff of this college"
    assert (await client.post(f"{base}/offerings", json={"course_id": c["cs301"], "term_id": c["term"], "section_ids": []}, headers=h)).status_code == 422
    oid = (await client.post(f"{base}/offerings", json={"course_id": c["cs301"], "term_id": c["term"],
                                                         "section_ids": [c["sec"]["A"]]}, headers=h)).json()["id"]
    # In use by a section: the section cannot be deleted.
    r = await client.delete(f"{base}/batches/{c['batch']}/sections/{c['sec']['A']}", headers=h)
    assert r.status_code == 409
    async with sessionmaker() as s:
        s.add(Exam(institution_id=c["inst"].id, title="CIA-1", course_offering_id=oid, status="draft"))
        await s.commit()
    r = await client.delete(f"{base}/offerings/{oid}", headers=h)
    assert r.status_code == 409 and "1 exam use it" in r.json()["detail"]
    oid2 = (await client.post(f"{base}/offerings", json={"course_id": c["cs351"], "term_id": c["term"],
                                                          "section_ids": [c["sec"]["B"]]}, headers=h)).json()["id"]
    assert (await client.delete(f"{base}/offerings/{oid2}", headers=h)).status_code == 204
    assert (await client.get(f"{base}/offerings/{oid2}", headers=h)).status_code == 404


async def test_isolation_and_roles(client, factory):
    a = await _college(client, factory, "COLA")
    b = await _college(client, factory, "COLB")
    # B cannot use A's course, term or sections, nor read A's offerings.
    r = await client.post(f"{b['base']}/offerings", json={"course_id": a["cs301"], "term_id": b["term"],
                                                           "section_ids": [b["sec"]["A"]]}, headers=b["h"])
    assert r.status_code == 404
    r = await client.post(f"{b['base']}/offerings", json={"course_id": b["cs301"], "term_id": b["term"],
                                                           "section_ids": [a["sec"]["A"]]}, headers=b["h"])
    assert r.status_code == 404
    oid = (await client.post(f"{a['base']}/offerings", json={"course_id": a["cs301"], "term_id": a["term"],
                                                              "section_ids": [a["sec"]["A"]], "faculty_user_ids": [a["rao"].id]}, headers=a["h"])).json()["id"]
    assert (await client.get(f"{a['base']}/offerings", headers=b["h"])).status_code == 403
    assert (await client.get(f"{b['base']}/offerings/{oid}", headers=b["h"])).status_code == 404
    # Faculty in B (another college) assigned nowhere in A.
    r = await client.post(f"{a['base']}/offerings", json={"course_id": a["cs351"], "term_id": a["term"],
                                                           "section_ids": [a["sec"]["B"]], "faculty_user_ids": [b["rao"].id]}, headers=a["h"])
    assert r.status_code == 422
    # Faculty cannot create, edit or register; students cannot list.
    hr = await _headers(client, "rao@COLA.edu")
    assert (await client.post(f"{a['base']}/offerings", json={"course_id": a["cs351"], "term_id": a["term"], "section_ids": [a["sec"]["B"]]}, headers=hr)).status_code == 403
    assert (await client.post(f"{a['base']}/offerings/{oid}/registrations/sync-sections", headers=hr)).status_code == 403
    await factory.user(email="stu@cola.edu", role=RoleName.student, institution=a["inst"])
    hs = await _headers(client, "stu@cola.edu")
    assert (await client.get(f"{a['base']}/offerings", headers=hs)).status_code == 403

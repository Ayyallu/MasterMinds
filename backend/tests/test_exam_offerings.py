"""US-32: exams target a course offering, with an exam type and weightage."""
from __future__ import annotations

from sqlalchemy import select, update

from app.models import (
    AuditEvent,
    ClassGroup,
    CourseOffering,
    Enrollment,
    EnrollmentStatus,
    Exam,
    RoleName,
    TeacherAssignment,
    User,
)
from app.security import hash_password
from tests.test_attempts import _approved_questions
from tests.test_offerings import _college, _headers, _students

WINDOW = {"start_at": "2020-01-01T00:00:00Z", "end_at": "2035-01-01T00:00:00Z"}


def _exam(offering_id, **extra):
    return {"title": "CIA-1 Test", "course_offering_id": offering_id, "exam_type": "CIA-1",
            "weightage": 20, "duration_minutes": 30,
            "distribution": [{"type": "single_mcq", "count": 2}], **extra}


async def _give_passwords(sessionmaker, user_ids):
    async with sessionmaker() as s:
        await s.execute(update(User).where(User.id.in_(user_ids)).values(hashed_password=hash_password("Password123!")))
        await s.commit()


async def _student_headers(client, code, roll):
    r = await client.post("/auth/login", json={"institution_code": code, "register_number": roll,
                                               "password": "Password123!"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def _schedule(client, c, exam_id):
    base = f"{c['base']}/exams/{exam_id}"
    assert (await client.post(f"{base}/submit", headers=c["h"])).status_code == 200
    r = await client.post(f"{base}/approve", headers=c["h"])
    assert r.status_code == 200, r.text
    r = await client.post(f"{base}/schedule", json=WINDOW, headers=c["h"])
    assert r.status_code == 200, r.text


async def _visible(client, headers):
    return {e["id"] for e in (await client.get("/student/exams", headers=headers)).json()}


async def test_core_offering_exam_reaches_exactly_its_sections(client, factory, sessionmaker):
    c = await _college(client, factory)
    await _approved_questions(sessionmaker, c["inst"].id, 3, c["cs301"])
    off = (await client.post(f"{c['base']}/offerings", json={
        "course_id": c["cs301"], "term_id": c["term"], "section_ids": [c["sec"]["A"], c["sec"]["B"]],
        "faculty_user_ids": [c["rao"].id]}, headers=c["h"])).json()
    r = await client.post(f"{c['base']}/exams", json=_exam(off["id"]), headers=c["h"])
    assert r.status_code == 201, r.text
    ex = r.json()
    assert ex["course_offering_id"] == off["id"] and ex["exam_type"] == "CIA-1" and ex["weightage"] == 20.0
    assert ex["offering_name"] == off["name"]
    async with sessionmaker() as s:
        row = await s.get(Exam, ex["id"])
        assert row.course_id == c["cs301"] and row.term_id == c["term"] and row.class_group_id is None
    await _schedule(client, c, ex["id"])

    ab = {**await _students(client, c, "A"), **await _students(client, c, "B")}
    cc = await _students(client, c, "C")
    await _give_passwords(sessionmaker, list(ab.values()) + list(cc.values()))
    for roll in ab:
        h = await _student_headers(client, "COL1", roll)
        assert ex["id"] in await _visible(client, h)
    for roll in cc:
        h = await _student_headers(client, "COL1", roll)
        assert ex["id"] not in await _visible(client, h)
        assert (await client.post(f"/exams/{ex['id']}/attempts/start", headers=h)).status_code == 403
    h = await _student_headers(client, "COL1", next(iter(ab)))
    assert (await client.post(f"/exams/{ex['id']}/attempts/start", headers=h)).status_code == 200


async def test_elective_exam_reaches_only_registered_students(client, factory, sessionmaker):
    c = await _college(client, factory)
    await _approved_questions(sessionmaker, c["inst"].id, 3, c["cs351"])
    oid = (await client.post(f"{c['base']}/offerings", json={
        "course_id": c["cs351"], "term_id": c["term"], "registration_mode": "selected",
        "section_ids": list(c["sec"].values())}, headers=c["h"])).json()["id"]
    everyone = await _students(client, c)
    chosen = sorted(everyone)[:5]  # spread across sections A, B and C
    await client.post(f"{c['base']}/offerings/{oid}/registrations",
                      json={"student_user_ids": [everyone[r] for r in chosen]}, headers=c["h"])
    ex = (await client.post(f"{c['base']}/exams", json=_exam(oid, exam_type="Quiz", weightage=5), headers=c["h"])).json()
    await _schedule(client, c, ex["id"])
    await _give_passwords(sessionmaker, list(everyone.values()))
    seen = set()
    for roll in everyone:
        if ex["id"] in await _visible(client, await _student_headers(client, "COL1", roll)):
            seen.add(roll)
    assert seen == set(chosen)

    # Dropping a student removes the exam for them.
    await client.delete(f"{c['base']}/offerings/{oid}/registrations/{everyone[chosen[0]]}", headers=c["h"])
    assert ex["id"] not in await _visible(client, await _student_headers(client, "COL1", chosen[0]))


async def test_weightage_and_exam_type_rules(client, factory):
    c = await _college(client, factory)
    oid = (await client.post(f"{c['base']}/offerings", json={
        "course_id": c["cs301"], "term_id": c["term"], "section_ids": [c["sec"]["A"]]}, headers=c["h"])).json()["id"]
    url = f"{c['base']}/exams"
    body = _exam(oid)
    del body["weightage"]
    r = await client.post(url, json=body, headers=c["h"])
    assert r.status_code == 422 and "Enter a weightage between 0 and 100" in r.text
    for bad in (-1, 100.5, 12.345, "abc"):
        r = await client.post(url, json=_exam(oid, weightage=bad), headers=c["h"])
        assert r.status_code == 422 and "Enter a weightage between 0 and 100" in r.text, bad
    assert (await client.post(url, json=_exam(oid, weightage=0), headers=c["h"])).status_code == 201
    assert (await client.post(url, json=_exam(oid, weightage=100), headers=c["h"])).status_code == 201
    r = await client.post(url, json=_exam(oid, exam_type=None), headers=c["h"])
    assert r.status_code == 422 and "Choose an exam type" in r.text
    r = await client.post(url, json=_exam(oid, exam_type="Viva"), headers=c["h"])
    assert r.status_code == 422
    for t in ("CIA-2", "Mid-semester", "End-semester", "Practical"):
        assert (await client.post(url, json=_exam(oid, exam_type=t), headers=c["h"])).status_code == 201


async def test_faculty_author_only_for_offerings_they_teach(client, factory, sessionmaker):
    c = await _college(client, factory)
    mine = (await client.post(f"{c['base']}/offerings", json={
        "course_id": c["cs301"], "term_id": c["term"], "section_ids": [c["sec"]["A"]],
        "faculty_user_ids": [c["rao"].id]}, headers=c["h"])).json()["id"]
    other = (await client.post(f"{c['base']}/offerings", json={
        "course_id": c["cs351"], "term_id": c["term"], "section_ids": [c["sec"]["B"]],
        "faculty_user_ids": [c["iyer"].id]}, headers=c["h"])).json()["id"]
    hr = await _headers(client, "rao@COL1.edu")
    hi = await _headers(client, "iyer@COL1.edu")
    url = f"{c['base']}/exams"
    r = await client.post(url, json=_exam(mine), headers=hr)
    assert r.status_code == 201, r.text
    eid = r.json()["id"]
    r = await client.post(url, json=_exam(other), headers=hr)
    assert r.status_code == 403 and r.json()["detail"] == "You do not teach this course offering"
    # Rao cannot move their exam onto Iyer's offering.
    assert (await client.put(f"{url}/{eid}", json=_exam(other), headers=hr)).status_code == 403
    # Lists: Rao sees it, Iyer does not; reports follow the same rule.
    assert [e["id"] for e in (await client.get(url, headers=hr)).json()] == [eid]
    assert (await client.get(url, headers=hi)).json() == []
    assert (await client.get(f"{c['base']}/exams/{eid}/report", headers=hr)).status_code == 200
    assert (await client.get(f"{c['base']}/exams/{eid}/report", headers=hi)).status_code == 403
    # An exam created by the admin on Rao's offering is visible to Rao too.
    aid = (await client.post(url, json=_exam(mine, title="Admin made"), headers=c["h"])).json()["id"]
    assert aid in {e["id"] for e in (await client.get(url, headers=hr)).json()}
    # Another college's offering is not found.
    c2 = await _college(client, factory, code="COL2")
    off2 = (await client.post(f"{c2['base']}/offerings", json={
        "course_id": c2["cs301"], "term_id": c2["term"], "section_ids": [c2["sec"]["A"]]}, headers=c2["h"])).json()["id"]
    assert (await client.post(url, json=_exam(off2), headers=c["h"])).status_code == 404
    async with sessionmaker() as s:
        ev = (await s.scalars(select(AuditEvent).where(AuditEvent.event_type == "exam.created",
                                                         AuditEvent.target == "CIA-1 Test"))).first()
        assert ev.detail["exam_type"] == "CIA-1" and ev.detail["weightage"] == "20.00"


async def test_legacy_class_group_exam_still_reaches_same_students(client, factory, sessionmaker):
    """Pre-US-32 exam on a class group: linked to the migrated offering, same audience."""
    inst = await factory.institution("OLD")
    await factory.user(email="admin@old.edu", role=RoleName.institution_admin, institution=inst)
    t = await factory.user(email="t@old.edu", role=RoleName.teacher, institution=inst)
    s1 = await factory.user(email="s1@old.edu", role=RoleName.student, institution=inst)
    s2 = await factory.user(email="s2@old.edu", role=RoleName.student, institution=inst)
    async with sessionmaker() as s:
        cg = ClassGroup(institution_id=inst.id, name="X-A", kind="class")
        s.add(cg)
        await s.flush()
        s.add(Enrollment(institution_id=inst.id, student_user_id=s1.id, class_group_id=cg.id,
                         status=EnrollmentStatus.active.value))
        s.add(TeacherAssignment(institution_id=inst.id, teacher_user_id=t.id, class_group_id=cg.id))
        await s.commit()
        cg_id = cg.id
    await _approved_questions(sessionmaker, inst.id, 3)
    h = await _headers(client, "admin@old.edu")
    base = f"/institutions/{inst.id}"
    old = {"title": "Old style", "class_group_id": cg_id, "duration_minutes": 30,
           "distribution": [{"type": "single_mcq", "count": 2}]}
    eid = (await client.post(f"{base}/exams", json=old, headers=h)).json()["id"]

    # Run the US-34 backfill, as the release does.
    from app.college_backfill import sync
    async with sessionmaker() as s:
        await s.run_sync(lambda sess: sync(sess.connection()))
        await s.commit()
        off_id = await s.scalar(select(CourseOffering.id).where(CourseOffering.legacy_class_group_id == cg_id))
        assert (await s.get(Exam, eid)).course_offering_id == off_id

    c = {"base": base, "h": h}
    await _schedule(client, c, eid)
    assert eid in await _visible(client, await _headers(client, "s1@old.edu"))
    assert eid not in await _visible(client, await _headers(client, "s2@old.edu"))
    # The assigned teacher still sees and reports on it.
    th = await _headers(client, "t@old.edu")
    assert eid in {e["id"] for e in (await client.get(f"{base}/exams", headers=th)).json()}
    assert (await client.get(f"{base}/exams/{eid}/report", headers=th)).status_code == 200

    # A new old-style exam is linked to the migrated offering straight away.
    eid2 = (await client.post(f"{base}/exams", json={**old, "title": "Later"}, headers=h)).json()
    assert eid2["course_offering_id"] == off_id and eid2["class_group_id"] == cg_id

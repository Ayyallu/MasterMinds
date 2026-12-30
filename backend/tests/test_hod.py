"""US-33: Head of Department approves exams only in their own department."""
from __future__ import annotations

from sqlalchemy import select

from app.models import AuditEvent, Exam, RoleName
from tests.test_attempts import _approved_questions
from tests.test_offerings import _college, _headers


async def _setup(client, factory, sessionmaker):
    c = await _college(client, factory)
    base, h = c["base"], c["h"]
    depts = {d["name"]: d["id"] for d in (await client.get(f"{base}/departments", headers=h)).json()}
    cse = depts["CSE"]
    ece = (await client.post(f"{base}/departments", json={"name": "ECE"}, headers=h)).json()["id"]
    exams = {}
    courses = {}
    for name, dept in (("CSE", cse), ("CSE2", cse), ("ECE", ece)):
        course = (await client.post(f"{base}/courses", json={"code": f"{name}401", "name": f"{name} course",
                                                             "department_id": dept}, headers=h)).json()["id"]
        courses[name] = course
        off = await client.post(f"{base}/offerings", json={"course_id": course, "term_id": c["term"],
                                                           "section_ids": [c["sec"]["A"]],
                                                           "faculty_user_ids": [c["rao"].id]}, headers=h)
        assert off.status_code == 201, off.text
        ex = await client.post(f"{base}/exams", json={
            "title": f"{name} CIA-1", "course_offering_id": off.json()["id"], "exam_type": "CIA-1",
            "weightage": 20, "duration_minutes": 30, "distribution": [{"type": "single_mcq", "count": 2}]},
            headers=h)
        assert ex.status_code == 201, ex.text
        assert ex.json()["department_id"] == dept
        assert (await client.post(f"{base}/exams/{ex.json()['id']}/submit", headers=h)).status_code == 200
        exams[name] = ex.json()["id"]
    await _approved_questions(sessionmaker, c["inst"].id, 3, courses["CSE"])
    return {**c, "cse": cse, "ece": ece, "exams": exams}


async def test_hod_approves_only_in_own_department(client, factory, sessionmaker):
    c = await _setup(client, factory, sessionmaker)
    base = c["base"]
    r = await client.put(f"{base}/departments/{c['cse']}/hod", json={"user_id": c["iyer"].id}, headers=c["h"])
    assert r.status_code == 200 and r.json()["hod_user_id"] == c["iyer"].id
    ih = await _headers(client, "iyer@COL1.edu")
    me = (await client.get("/auth/me", headers=ih)).json()
    assert me["hod_department_ids"] == [c["cse"]]

    listed = {e["id"] for e in (await client.get(f"{base}/exams", headers=ih)).json()}
    assert {c["exams"]["CSE"], c["exams"]["CSE2"]} <= listed and c["exams"]["ECE"] not in listed

    r = await client.post(f"{base}/exams/{c['exams']['CSE']}/approve", headers=ih)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "approved"
    r = await client.post(f"{base}/exams/{c['exams']['CSE2']}/reject", json={"reason": "Not mine"}, headers=ih)
    assert r.status_code == 200 and r.json()["status"] == "draft"

    r = await client.post(f"{base}/exams/{c['exams']['ECE']}/approve", headers=ih)
    assert r.status_code == 403
    assert r.json()["detail"] == "You can only approve or reject exams of the department you head"
    async with sessionmaker() as s:
        assert (await s.get(Exam, c["exams"]["ECE"])).status == "awaiting_approval"
        ev = await s.scalar(select(AuditEvent).where(AuditEvent.event_type == "exam.approval_denied"))
        assert ev.actor_user_id == c["iyer"].id and ev.target == str(c["exams"]["ECE"])
        assert ev.institution_id == c["inst"].id
        assert ev.detail == {"action": "approve", "exam_department_id": c["ece"], "reason": "outside_hod_department"}
        approved = await s.scalar(select(AuditEvent).where(AuditEvent.event_type == "exam.approved"))
        assert approved.actor_user_id == c["iyer"].id

    # A faculty member who heads nothing cannot approve at all.
    rh = await _headers(client, "rao@COL1.edu")
    r = await client.post(f"{base}/exams/{c['exams']['ECE']}/approve", headers=rh)
    assert r.status_code == 403 and r.json()["detail"] == "Institution Admin or Head of Department required"


async def test_college_wide_settings_stay_with_admin(client, factory, sessionmaker):
    c = await _setup(client, factory, sessionmaker)
    base = c["base"]
    await client.put(f"{base}/departments/{c['cse']}/hod", json={"user_id": c["iyer"].id}, headers=c["h"])
    ih = await _headers(client, "iyer@COL1.edu")
    inst_id = c["inst"].id
    for method, path, body in [
        ("get", f"/institutions/{inst_id}/audit-events", None),
        ("put", f"/admin/institutions/{inst_id}", {}),
        ("get", "/admin/ai/budgets", None),
        ("put", f"{base}/departments/{c['cse']}/hod", {"user_id": None}),
        ("post", f"{base}/exams/{c['exams']['CSE']}/schedule",
         {"start_at": "2030-01-01T00:00:00Z", "end_at": "2030-01-02T00:00:00Z"}),
        ("get", f"{base}/members", None),
    ]:
        kw = {"json": body} if body is not None else {}
        r = await getattr(client, method)(path, headers=ih, **kw)
        assert r.status_code == 403, (path, r.status_code, r.text)


async def test_assign_rules_and_removal(client, factory, sessionmaker):
    c = await _setup(client, factory, sessionmaker)
    base = c["base"]
    other = await factory.institution("OTH")
    outsider = await factory.user(email="x@oth.edu", role=RoleName.teacher, institution=other)
    students = (await client.get(f"{base}/students", headers=c["h"])).json()["items"]
    admin_id = (await client.get("/auth/me", headers=c["h"])).json()["id"]
    for uid in (outsider.id, students[0]["user_id"], admin_id, 999999):
        r = await client.put(f"{base}/departments/{c['cse']}/hod", json={"user_id": uid}, headers=c["h"])
        assert r.status_code == 422 and r.json()["detail"] == "Choose an active faculty member of this college"
    assert (await client.put(f"{base}/departments/999999/hod", json={"user_id": c["iyer"].id},
                             headers=c["h"])).status_code == 404
    # The other college's admin cannot touch this department.
    await factory.user(email="admin@oth.edu", role=RoleName.institution_admin, institution=other)
    oh = await _headers(client, "admin@oth.edu")
    assert (await client.put(f"{base}/departments/{c['cse']}/hod", json={"user_id": c["iyer"].id},
                             headers=oh)).status_code == 403

    await client.put(f"{base}/departments/{c['cse']}/hod", json={"user_id": c["iyer"].id}, headers=c["h"])
    r = await client.put(f"{base}/departments/{c['cse']}/hod", json={"user_id": None}, headers=c["h"])
    assert r.status_code == 200 and r.json()["hod_user_id"] is None
    ih = await _headers(client, "iyer@COL1.edu")
    assert (await client.get("/auth/me", headers=ih)).json()["hod_department_ids"] == []
    r = await client.post(f"{base}/exams/{c['exams']['CSE']}/approve", headers=ih)
    assert r.status_code == 403
    async with sessionmaker() as s:
        kinds = [e.event_type for e in (await s.scalars(select(AuditEvent).where(
            AuditEvent.event_type.like("department.hod%")).order_by(AuditEvent.id))).all()]
        assert kinds == ["department.hod_assigned", "department.hod_removed"]


async def test_hod_rights_need_active_faculty_membership(client, factory, sessionmaker):
    c = await _setup(client, factory, sessionmaker)
    base = c["base"]
    await client.put(f"{base}/departments/{c['cse']}/hod", json={"user_id": c["iyer"].id}, headers=c["h"])
    from app.models import InstitutionMembership
    async with sessionmaker() as s:
        m = await s.scalar(select(InstitutionMembership).where(InstitutionMembership.user_id == c["iyer"].id))
        m.status = "disabled"
        await s.commit()
    h = await _headers(client, "iyer@COL1.edu")
    assert (await client.get("/auth/me", headers=h)).json()["hod_department_ids"] == []
    assert (await client.post(f"{base}/exams/{c['exams']['CSE']}/approve", headers=h)).status_code == 403


# --- Owner decision 2026-12-22: HoD reviews questions and sees reports --------

def _mcq(course_id):
    return {"type": "single_mcq", "text": f"Question for course {course_id}", "course_id": course_id,
            "options": [{"text": "A", "is_correct": True}, {"text": "B", "is_correct": False}]}


async def test_hod_reviews_questions_only_in_own_department(client, factory, sessionmaker):
    c = await _setup(client, factory, sessionmaker)
    base, h = c["base"], c["h"]
    await client.put(f"{base}/departments/{c['cse']}/hod", json={"user_id": c["iyer"].id}, headers=h)
    courses = {x["code"]: x["id"] for x in (await client.get(f"{base}/courses", headers=h)).json()}
    vids = {}
    for code in ("CSE401", "ECE401"):
        r = await client.post(f"{base}/questions", json=_mcq(courses[code]), headers=h)
        assert r.status_code == 201, r.text
        vid = r.json()["version_id"]
        assert (await client.post(f"{base}/versions/{vid}/submit", headers=h)).status_code == 200
        vids[code] = vid

    ih = await _headers(client, "iyer@COL1.edu")
    found = (await client.post(f"{base}/questions/search", json={"status": "in_review"}, headers=ih)).json()
    assert {r["version_id"]: r["can_review"] for r in found} == {vids["CSE401"]: True, vids["ECE401"]: False}
    r = await client.post(f"{base}/versions/{vids['CSE401']}/review?approve=true", headers=ih)
    assert r.status_code == 200 and r.json()["status"] == "approved"

    r = await client.post(f"{base}/versions/{vids['ECE401']}/review?approve=true", headers=ih)
    assert r.status_code == 403
    assert r.json()["detail"] == "You can only review questions of courses in the department you head"
    async with sessionmaker() as s:
        ev = await s.scalar(select(AuditEvent).where(AuditEvent.event_type == "question.review_denied"))
        assert ev.actor_user_id == c["iyer"].id
        assert ev.detail["course_department_id"] == c["ece"]

    rh = await _headers(client, "rao@COL1.edu")
    r = await client.post(f"{base}/versions/{vids['ECE401']}/review?approve=false", json={"reason": "Fix wording"}, headers=rh)
    assert r.status_code == 403
    # The College Admin still reviews anything.
    r = await client.post(f"{base}/versions/{vids['ECE401']}/review?approve=false", json={"reason": "Fix wording"}, headers=h)
    assert r.status_code == 200 and r.json()["status"] == "rejected"


async def test_hod_sees_reports_of_own_department(client, factory, sessionmaker):
    c = await _setup(client, factory, sessionmaker)
    base = c["base"]
    # Faculty "iyer" teaches none of these offerings; only HoD access applies.
    ih = await _headers(client, "iyer@COL1.edu")
    assert (await client.get(f"{base}/exams/{c['exams']['CSE']}/report", headers=ih)).status_code == 403
    await client.put(f"{base}/departments/{c['cse']}/hod", json={"user_id": c["iyer"].id}, headers=c["h"])
    ih = await _headers(client, "iyer@COL1.edu")
    r = await client.get(f"{base}/exams/{c['exams']['CSE']}/report", headers=ih)
    assert r.status_code == 200, r.text
    assert (await client.get(f"{base}/exams/{c['exams']['CSE']}/report.csv", headers=ih)).status_code == 200
    assert (await client.get(f"{base}/exams/{c['exams']['ECE']}/report", headers=ih)).status_code == 403

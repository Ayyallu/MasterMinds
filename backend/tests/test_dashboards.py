"""US-52: dashboard summaries for faculty, College Admin, Super Admin and students."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.models import (
    AuditEvent, GenerationJob, InstitutionMembership, InstitutionRegistrationRequest, RoleName, StudentProfile,
    UserStatus,
)
from app.services import ai_budget_service
from tests.test_attempts import delivery_env  # noqa: F401  (fixture)
from tests.test_attempts import _headers as _hdr
from tests.test_hod import _setup
from tests.test_offerings import _headers


async def _job(sessionmaker, inst, course_id, cost, stored=5):
    month = ai_budget_service.month_start(inst.time_zone)
    async with sessionmaker() as s:
        s.add(GenerationJob(institution_id=inst.id, provider="nvidia", model="m", status="completed",
                            requested_count=stored, stored_count=stored, course_id=course_id,
                            cost_inr=None if cost is None else Decimal(cost), spend_month=month))
        await s.commit()


async def test_faculty_dashboard_shows_their_work(client, factory, sessionmaker):
    c = await _setup(client, factory, sessionmaker)  # 3 offerings taught by Rao, 3 exams awaiting approval
    courses = {o["course_code"]: o["course_id"] for o in
               (await client.get(f"{c['base']}/offerings", headers=c["h"])).json()}
    await _job(sessionmaker, c["inst"], courses["CSE401"], "12.50")
    await _job(sessionmaker, c["inst"], courses["ECE401"], None)
    await _job(sessionmaker, c["inst"], c["cs301"], "99.00")  # not Rao's course
    rh = await _headers(client, "rao@COL1.edu")
    r = await client.get(f"{c['base']}/dashboard", headers=rh)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["role"] == "faculty" and "ai_budget" not in d and "pending_registrations" not in d
    assert sorted(o["course_code"] for o in d["offerings"]) == ["CSE2401", "CSE401", "ECE401"]
    assert d["exams_by_status"]["awaiting_approval"] == 3 and len(d["awaiting_approval"]) == 3
    assert d["ai_usage"]["jobs"] == 2 and d["ai_usage"]["spent_inr"] == "12.50" and d["ai_usage"]["unpriced_jobs"] == 1
    assert d["questions_in_review"] == 0
    # Iyer teaches nothing: empty offerings and no exams.
    ih = await _headers(client, "iyer@COL1.edu")
    d2 = (await client.get(f"{c['base']}/dashboard", headers=ih)).json()
    assert d2["offerings"] == [] and d2["exams_by_status"]["awaiting_approval"] == 0


async def test_admin_dashboard_adds_approvals_registrations_and_budget(client, factory, sessionmaker):
    c = await _setup(client, factory, sessionmaker)
    pending = await factory.user(email="new@COL1.edu", role=RoleName.student)
    async with sessionmaker() as s:
        s.add(InstitutionMembership(user_id=pending.id, institution_id=c["inst"].id, status=UserStatus.pending.value))
        await s.commit()
    d = (await client.get(f"{c['base']}/dashboard", headers=c["h"])).json()
    assert d["role"] == "admin"
    assert [e["title"] for e in d["awaiting_approval"]] and len(d["awaiting_approval"]) == 3
    assert d["awaiting_approval"][0]["offering_name"]
    assert d["pending_registrations"] == 1
    assert d["ai_budget"]["effective_budget_inr"] and "percent_used" in d["ai_budget"]


async def test_to_decide_is_what_the_person_may_approve(client, factory, sessionmaker):
    c = await _setup(client, factory, sessionmaker)

    async def decide(headers):
        return (await client.get(f"{c['base']}/dashboard", headers=headers)).json()

    assert len((await decide(c["h"]))["to_decide"]) == 3  # College Admin: all of them
    rh = await _headers(client, "rao@COL1.edu")
    assert (await decide(rh))["to_decide"] == []  # sees them, may not decide
    depts = (await client.get(f"{c['base']}/departments", headers=c["h"])).json()
    cse = next(d for d in depts if d["name"].upper().startswith("C"))
    rao = next(m for m in (await client.get(f"{c['base']}/members", headers=c["h"])).json()
               if m["email"].lower() == "rao@col1.edu")
    r = await client.put(f"{c['base']}/departments/{cse['id']}/hod", json={"user_id": rao["user_id"]}, headers=c["h"])
    assert r.status_code == 200, r.text
    d = await decide(await _headers(client, "rao@COL1.edu"))
    exams = (await client.get(f"{c['base']}/exams", headers=c["h"])).json()
    own = {e["id"] for e in exams if e["department_id"] == cse["id"]}
    assert d["is_hod"] and {e["id"] for e in d["to_decide"]} == own
    assert 0 < len(own) < 3  # not those of the other departments


async def test_questions_in_review_match_the_list(client, factory, sessionmaker):
    c = await _setup(client, factory, sessionmaker)
    rh = await _headers(client, "rao@COL1.edu")

    async def question(headers, text):
        q = (await client.post(f"{c['base']}/questions", headers=headers, json={
            "type": "true_false", "text": text,
            "options": [{"text": "True", "is_correct": True}, {"text": "False", "is_correct": False}],
        })).json()
        r = await client.post(f"{c['base']}/versions/{q['version_id']}/submit", headers=headers)
        assert r.status_code == 200, r.text
        return q

    async def listed(headers, mine):
        r = await client.post(f"{c['base']}/questions/search", headers=headers,
                              json={"status": "in_review", "mine": mine})
        return {q["version_id"] for q in r.json()}

    async def number(headers):
        return (await client.get(f"{c['base']}/dashboard", headers=headers)).json()["questions_in_review"]

    before = await number(c["h"])
    mine = await question(rh, "Paging needs hardware support.")
    other = await question(c["h"], "A thread has its own address space.")
    assert await listed(rh, True) == {mine["version_id"]} and await number(rh) == 1
    assert {mine["version_id"], other["version_id"]} <= await listed(c["h"], False)
    assert await number(c["h"]) == before + 2
    await client.post(f"{c['base']}/questions/{mine['question_id']}/retire", headers=c["h"])
    assert await listed(rh, True) == set() and await number(rh) == 0


async def test_students_and_other_colleges_cannot_read_staff_dashboard(client, factory, sessionmaker):
    c = await _setup(client, factory, sessionmaker)
    await factory.user(email="stu@COL1.edu", role=RoleName.student, institution=c["inst"])
    sh = await _headers(client, "stu@COL1.edu")
    assert (await client.get(f"{c['base']}/dashboard", headers=sh)).status_code == 403
    other = await factory.institution("OTH")
    await factory.user(email="adm@oth.edu", role=RoleName.institution_admin, institution=other)
    oh = await _headers(client, "adm@oth.edu")
    assert (await client.get(f"{c['base']}/dashboard", headers=oh)).status_code == 403
    assert (await client.get("/admin/dashboard", headers=c["h"])).status_code == 403


async def test_platform_dashboard(client, factory, sessionmaker):
    a = await factory.institution("ACT")
    b = await factory.institution("DIS")
    await factory.user(email="root@example.com", is_super_admin=True)
    h = await _headers(client, "root@example.com")
    async with sessionmaker() as s:
        (await s.get(type(b), b.id)).status = "disabled"
        s.add(InstitutionRegistrationRequest(institution_name="New College", requested_code="NEW",
                                             contact_name="C", contact_email="c@example.com", status="pending"))
        s.add(AuditEvent(event_type="institution.created", institution_id=None, detail={"secret": "x"}))
        s.add(AuditEvent(event_type="exam.created", institution_id=a.id, detail={}))  # college-only event
        await s.commit()
    r = await client.put(f"/admin/ai/budgets/{a.id}", json={"monthly_budget_inr": "100.00"}, headers=h)
    assert r.status_code == 200, r.text
    month = ai_budget_service.month_start(a.time_zone)
    async with sessionmaker() as s:
        from app.models import AiMonthlySpend
        s.add(AiMonthlySpend(institution_id=a.id, month=month, spent_inr=Decimal("85.00"), job_count=3))
        await s.commit()
    d = (await client.get("/admin/dashboard", headers=h)).json()
    assert d["colleges_by_status"] == {"active": 1, "pending": 0, "disabled": 1}
    assert d["pending_registrations"] == 1 and d["pending_requests"][0]["requested_code"] == "NEW"
    assert [x["code"] for x in d["above_80"]] == ["ACT"] and d["above_80"][0]["percent_used"] == 85
    types = [e["event_type"] for e in d["recent_events"]]
    assert "institution.created" in types and "exam.created" not in types
    assert all("detail" not in e for e in d["recent_events"])


async def test_student_profile_and_exam_list_details(client, delivery_env, factory, sessionmaker):  # noqa: F811
    inst, eid = delivery_env
    sh = await _hdr(client, "student@example.com")
    async with sessionmaker() as s:
        s.add(StudentProfile(institution_id=inst.id, user_id=(await _me(client, sh))["id"], current_semester=3))
        m = (await s.execute(__import__("sqlalchemy").select(InstitutionMembership).where(
            InstitutionMembership.institution_id == inst.id,
            InstitutionMembership.user_id == (await _me(client, sh))["id"]))).scalar_one()
        m.register_number = "21CS001"
        await s.commit()
    p = (await client.get("/student/profile", params={"institution_id": inst.id}, headers=sh)).json()
    assert p["roll_number"] == "21CS001" and p["current_semester"] == 3 and p["college_code"] == "DEL"
    other = await factory.institution("OTH")
    r = await client.get("/student/profile", params={"institution_id": other.id}, headers=sh)
    assert r.status_code == 403
    ah = await _hdr(client, "deladmin@example.com")
    assert (await client.get("/student/profile", params={"institution_id": inst.id}, headers=ah)).status_code == 403

    # Released results carry the score on the dashboard list.
    aid = (await client.post(f"/exams/{eid}/attempts/start", headers=sh)).json()["id"]
    await client.post(f"/attempts/{aid}/submit", headers=sh)
    row = [e for e in (await client.get("/student/exams", headers=sh)).json() if e["id"] == eid][0]
    assert "course_code" in row and row["attempts"][0]["awarded_marks"] is None
    await client.post(f"/institutions/{inst.id}/exams/{eid}/close", headers=ah)
    assert (await client.post(f"/institutions/{inst.id}/exams/{eid}/score", headers=ah)).status_code == 200
    assert (await client.post(f"/institutions/{inst.id}/exams/{eid}/publish-results", headers=ah)).status_code == 200
    row = [e for e in (await client.get("/student/exams", headers=sh)).json() if e["id"] == eid][0]
    assert row["results_published"] and row["attempts"][0]["awarded_marks"] == 0
    assert row["attempts"][0]["total_marks"] > 0


async def _me(client, h):
    return (await client.get("/auth/me", headers=h)).json()

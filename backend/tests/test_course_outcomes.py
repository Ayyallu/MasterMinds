"""US-42: Course Outcomes, Bloom's levels, AI tagging and exam coverage."""
from __future__ import annotations

import json
from decimal import Decimal

from sqlalchemy import select

from app.services import generation_queue
from app.ai import nvidia
from app.models import (
    AiModelPrice, AuditEvent, Course, CourseOffering, OfferingFaculty, Question, QuestionOption,
    QuestionStatus, QuestionVersion, RoleName,
)
from tests.test_ai_nvidia import _reply, nim  # noqa: F401  (fixture)


async def _login(client, email: str) -> dict:
    r = await client.post("/auth/login", json={"email": email, "password": "Password123!"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def _setup(client, factory, sessionmaker, code="OBE"):
    inst = await factory.institution(code)
    fac = await factory.user(email=f"{code.lower()}_fac@example.com", role=RoleName.teacher, institution=inst)
    await factory.user(email=f"{code.lower()}_other@example.com", role=RoleName.teacher, institution=inst)
    await factory.user(email=f"{code.lower()}_admin@example.com", role=RoleName.institution_admin, institution=inst)
    async with sessionmaker() as s:
        os_course = Course(institution_id=inst.id, code="CS301", name="Operating Systems")
        db_course = Course(institution_id=inst.id, code="CS302", name="Databases")
        s.add_all([os_course, db_course])
        await s.flush()
        off = CourseOffering(institution_id=inst.id, course_id=os_course.id, name="CS301 2026 odd")
        s.add(off)
        await s.flush()
        s.add(OfferingFaculty(institution_id=inst.id, offering_id=off.id, user_id=fac.id))
        await s.commit()
        ids = {"inst": inst, "cs301": os_course.id, "cs302": db_course.id, "offering": off.id}
    ids["fac"] = await _login(client, f"{code.lower()}_fac@example.com")
    ids["other"] = await _login(client, f"{code.lower()}_other@example.com")
    ids["admin"] = await _login(client, f"{code.lower()}_admin@example.com")
    ids["base"] = f"/institutions/{inst.id}"
    return ids


async def _add_cos(client, c, course_key="cs301", n=5, headers=None):
    url = f"{c['base']}/courses/{c[course_key]}/outcomes"
    out = []
    for i in range(1, n + 1):
        r = await client.post(url, headers=headers or c["fac"],
                              json={"code": f"co{i}", "description": f"Outcome {i} of the course"})
        assert r.status_code == 201, r.text
        out.append(r.json())
    return out


def _mcq(**extra):
    return {"type": "single_mcq", "text": extra.pop("text", "Which scheduler is pre-emptive?"),
            "options": [{"text": "Round robin", "is_correct": True}, {"text": "FCFS", "is_correct": False}],
            **extra}


# --- Defining outcomes --------------------------------------------------------

async def test_faculty_define_outcomes_for_a_course_they_teach(client, factory, sessionmaker):
    c = await _setup(client, factory, sessionmaker)
    url = f"{c['base']}/courses/{c['cs301']}/outcomes"
    await _add_cos(client, c)
    # Natural order, normalised codes, available to any staff member.
    r = await client.get(url, headers=c["other"])
    assert r.status_code == 200
    body = r.json()
    assert [o["code"] for o in body["outcomes"]] == ["CO1", "CO2", "CO3", "CO4", "CO5"]
    assert body["course_code"] == "CS301" and body["can_manage"] is False
    assert (await client.get(url, headers=c["fac"])).json()["can_manage"] is True

    r = await client.post(url, headers=c["fac"], json={"code": " Co 3 ", "description": "Again"})
    assert r.status_code == 409 and r.json()["detail"] == "This course already has CO3"
    r = await client.post(url, headers=c["fac"], json={"code": "CO#1", "description": "Bad"})
    assert r.status_code == 422 and "Enter a code like CO1" in r.json()["detail"]
    r = await client.post(url, headers=c["fac"], json={"code": "CO9", "description": "   "})
    assert r.status_code == 422

    # Faculty who do not teach the course cannot change it; the College Admin can.
    r = await client.post(url, headers=c["other"], json={"code": "CO6", "description": "x"})
    assert r.status_code == 403
    r = await client.post(url, headers=c["admin"], json={"code": "CO10", "description": "Ten"})
    assert r.status_code == 201
    assert [o["code"] for o in (await client.get(url, headers=c["fac"])).json()["outcomes"]][-1] == "CO10"

    # Another college's course is not visible.
    other = await _setup(client, factory, sessionmaker, code="OBX")
    r = await client.get(f"{c['base']}/courses/{other['cs301']}/outcomes", headers=c["fac"])
    assert r.status_code == 422

    async with sessionmaker() as s:
        events = (await s.scalars(select(AuditEvent.event_type).where(
            AuditEvent.event_type.like("course_outcome.%")))).all()
    assert events.count("course_outcome.created") == 6


async def test_edit_and_delete_outcomes(client, factory, sessionmaker):
    c = await _setup(client, factory, sessionmaker)
    cos = await _add_cos(client, c, n=2)
    url = f"{c['base']}/courses/{c['cs301']}/outcomes"
    r = await client.put(f"{url}/{cos[0]['id']}", headers=c["fac"],
                         json={"code": "CO1", "description": "Explain process  scheduling"})
    assert r.status_code == 200 and r.json()["description"] == "Explain process scheduling"
    r = await client.put(f"{url}/{cos[0]['id']}", headers=c["fac"], json={"code": "co2", "description": "x"})
    assert r.status_code == 409
    # Wrong course in the path is not found.
    r = await client.put(f"{c['base']}/courses/{c['cs302']}/outcomes/{cos[0]['id']}", headers=c["admin"],
                         json={"code": "CO1", "description": "x"})
    assert r.status_code == 404

    r = await client.post(f"{c['base']}/questions", headers=c["fac"],
                          json=_mcq(course_id=c["cs301"], co_id=cos[0]["id"], bloom_level="apply"))
    assert r.status_code == 201, r.text
    r = await client.delete(f"{url}/{cos[0]['id']}", headers=c["fac"])
    assert r.status_code == 409 and r.json()["detail"].startswith("CO1 is used by 1 question")
    assert (await client.delete(f"{url}/{cos[1]['id']}", headers=c["fac"])).status_code == 204
    assert [o["code"] for o in (await client.get(url, headers=c["fac"])).json()["outcomes"]] == ["CO1"]
    assert (await client.get(url, headers=c["fac"])).json()["outcomes"][0]["question_count"] == 1


# --- Manual questions -----------------------------------------------------------

async def test_manual_question_takes_course_topic_co_and_bloom(client, factory, sessionmaker):
    c = await _setup(client, factory, sessionmaker)
    cos = await _add_cos(client, c, n=2)
    db_cos = await _add_cos(client, c, course_key="cs302", n=1, headers=c["admin"])
    base = c["base"]

    r = await client.post(f"{base}/questions", headers=c["fac"], json=_mcq(
        course_id=c["cs301"], co_id=cos[1]["id"], bloom_level="analyze", topics=["Scheduling"]))
    assert r.status_code == 201, r.text
    qid = r.json()["question_id"]

    # CO of another course, CO without a course, course of another college.
    r = await client.post(f"{base}/questions", headers=c["fac"],
                          json=_mcq(course_id=c["cs301"], co_id=db_cos[0]["id"]))
    assert r.status_code == 422 and r.json()["detail"] == "Choose a course outcome of this question's course"
    r = await client.post(f"{base}/questions", headers=c["fac"], json=_mcq(co_id=cos[0]["id"]))
    assert r.status_code == 422 and r.json()["detail"] == "Choose the course before its course outcome"
    other = await _setup(client, factory, sessionmaker, code="OBY")
    r = await client.post(f"{base}/questions", headers=c["fac"], json=_mcq(course_id=other["cs301"]))
    assert r.status_code == 422 and r.json()["detail"] == "Choose a course of this college"
    r = await client.post(f"{base}/questions", headers=c["fac"], json=_mcq(bloom_level="memorise"))
    assert r.status_code == 422

    # Search by CO and Bloom's level; the CO code comes back.
    r = await client.post(f"{base}/questions/search", headers=c["fac"], json={"co_id": cos[1]["id"]})
    assert [q["question_id"] for q in r.json()] == [qid]
    item = r.json()[0]
    assert item["co_code"] == "CO2" and item["bloom_level"] == "analyze" and item["course_id"] == c["cs301"]
    assert item["topics"] == ["scheduling"]
    r = await client.post(f"{base}/questions/search", headers=c["fac"], json={"bloom_level": "remember"})
    assert r.json() == []

    # A new version keeps the tags; moving it to another course drops the CO.
    r = await client.post(f"{base}/questions/{qid}/versions", headers=c["fac"], json=_mcq(text="Edited"))
    assert r.status_code == 201
    versions = (await client.get(f"{base}/questions/{qid}/versions", headers=c["fac"])).json()
    assert (versions[-1]["co_code"], versions[-1]["bloom_level"]) == ("CO2", "analyze")
    r = await client.post(f"{base}/questions/{qid}/versions", headers=c["fac"],
                          json=_mcq(text="Moved", course_id=c["cs302"]))
    assert r.status_code == 201
    versions = (await client.get(f"{base}/questions/{qid}/versions", headers=c["fac"])).json()
    assert versions[-1]["co_id"] is None and versions[-1]["bloom_level"] == "analyze"


async def test_reviewer_changes_tags(client, factory, sessionmaker):
    c = await _setup(client, factory, sessionmaker)
    cos = await _add_cos(client, c, n=2)
    base = c["base"]
    r = await client.post(f"{base}/questions", headers=c["fac"], json=_mcq(course_id=c["cs301"]))
    vid = r.json()["version_id"]

    # The author tags a draft in place.
    r = await client.put(f"{base}/versions/{vid}/tags", headers=c["fac"],
                         json={"bloom_level": "understand", "co_id": cos[0]["id"]})
    assert r.status_code == 200 and r.json()["co_code"] == "CO1" and r.json()["version_no"] == 1

    await client.post(f"{base}/versions/{vid}/submit", headers=c["fac"])
    r = await client.put(f"{base}/versions/{vid}/tags", headers=c["fac"], json={"bloom_level": "apply"})
    assert r.status_code == 403
    r = await client.put(f"{base}/versions/{vid}/tags", headers=c["admin"],
                         json={"bloom_level": "apply", "co_id": cos[1]["id"]})
    assert r.status_code == 200 and (r.json()["bloom_level"], r.json()["co_code"]) == ("apply", "CO2")
    r = await client.put(f"{base}/versions/{vid}/tags", headers=c["admin"], json={"co_id": 999999})
    assert r.status_code == 422

    async with sessionmaker() as s:
        ev = (await s.scalars(select(AuditEvent).where(AuditEvent.event_type == "question.tags_changed")
                              .order_by(AuditEvent.id))).all()
    assert len(ev) == 2
    assert ev[-1].detail["previous"] == {"bloom_level": "understand", "co_id": cos[0]["id"]}


# --- AI tagging -------------------------------------------------------------------

async def test_ai_candidates_get_a_bloom_level_and_a_course_outcome(client, factory, sessionmaker):
    c = await _setup(client, factory, sessionmaker)
    cos = await _add_cos(client, c, n=5)
    url = f"{c['base']}/ai/generate"
    r = await client.post(url, headers=c["fac"], json={
        "question_type": "single_mcq", "count": 12, "course_id": c["cs301"]})
    assert r.status_code == 202, r.text
    job = r.json()
    assert job["stored_count"] == 12
    async with sessionmaker() as s:
        versions = (await s.scalars(select(QuestionVersion).where(
            QuestionVersion.generation_job_id == job["id"]))).all()
    assert {v.co_id for v in versions} == {o["id"] for o in cos}
    assert {v.bloom_level for v in versions} == {
        "remember", "understand", "apply", "analyze", "evaluate", "create"}

    # Limited to two outcomes.
    r = await client.post(url, headers=c["fac"], json={
        "question_type": "true_false", "count": 4, "course_id": c["cs301"],
        "co_ids": [cos[0]["id"], cos[3]["id"]]})
    assert r.status_code == 202, r.text
    async with sessionmaker() as s:
        versions = (await s.scalars(select(QuestionVersion).where(
            QuestionVersion.generation_job_id == r.json()["id"]))).all()
    assert {v.co_id for v in versions} == {cos[0]["id"], cos[3]["id"]}

    # The reviewer can change either tag on a candidate in review.
    r2 = await client.put(f"{c['base']}/versions/{versions[0].id}/tags", headers=c["admin"],
                          json={"bloom_level": "create", "co_id": cos[4]["id"]})
    assert r2.status_code == 200 and r2.json()["co_code"] == "CO5"

    db_cos = await _add_cos(client, c, course_key="cs302", n=1, headers=c["admin"])
    r = await client.post(url, headers=c["fac"], json={
        "question_type": "true_false", "count": 1, "course_id": c["cs301"], "co_ids": [db_cos[0]["id"]]})
    assert r.status_code == 422 and r.json()["detail"] == "Choose course outcomes of this course"
    r = await client.post(url, headers=c["fac"], json={
        "question_type": "true_false", "count": 1, "co_ids": [cos[0]["id"]]})
    assert r.status_code == 422


async def test_nim_prompt_lists_outcomes_and_untagged_candidates_are_rejected(
        client, factory, sessionmaker, monkeypatch, nim):  # noqa: F811
    state, calls = nim
    c = await _setup(client, factory, sessionmaker)
    await _add_cos(client, c, n=2)
    async with sessionmaker() as s:
        s.add(AiModelPrice(provider="nvidia", model="test/model", input_inr_per_million=Decimal("1"),
                           output_inr_per_million=Decimal("1")))
        await s.commit()

    def q(text, **tags):
        return {"text": text, "options": [{"text": "Yes", "is_correct": True},
                                          {"text": "No", "is_correct": False}], **tags}

    reply = {"questions": [
        q("Is paging a memory scheme?", bloom="Remembering", co="CO1"),
        q("Is a TLB a cache?", bloom_level="L4", co="co 2"),
        q("Does FCFS starve?", bloom="Apply", co="CO7"),   # not a listed outcome
        q("Is RR pre-emptive?", co="CO1"),                   # no Bloom's level
        q("Is SJF optimal?", bloom="Apply", co="2"),         # bare number
    ]}
    state["handler"] = lambda req, body: _reply(json.dumps(reply))
    monkeypatch.setattr(generation_queue, "get_provider", lambda: nvidia.NvidiaNimProvider())
    r = await client.post(f"{c['base']}/ai/generate", headers=c["fac"], json={
        "question_type": "single_mcq", "count": 5, "course_id": c["cs301"]})
    assert r.status_code == 202, r.text
    job = r.json()
    assert (job["stored_count"], job["rejected_count"]) == (3, 2)
    sent = json.dumps(calls)
    assert "Course outcomes: CO1: Outcome 1 of the course; CO2: Outcome 2 of the course." in sent
    assert "Bloom" in sent
    async with sessionmaker() as s:
        versions = (await s.scalars(select(QuestionVersion).where(
            QuestionVersion.generation_job_id == job["id"]).order_by(QuestionVersion.id))).all()
    assert [v.bloom_level for v in versions] == ["remember", "analyze", "apply"]


# --- Building papers and coverage --------------------------------------------------

async def _approved(sessionmaker, inst_id, course_id, co_id, bloom, marks, n, prefix):
    async with sessionmaker() as s:
        for i in range(n):
            qn = Question(institution_id=inst_id, is_global=False)
            s.add(qn)
            await s.flush()
            v = QuestionVersion(question_id=qn.id, version_no=1, type="single_mcq",
                                text=f"{prefix} {i}", difficulty="medium", marks=marks,
                                course_id=course_id, co_id=co_id, bloom_level=bloom,
                                status=QuestionStatus.approved.value)
            s.add(v)
            await s.flush()
            s.add_all([QuestionOption(question_version_id=v.id, text="a", is_correct=True, order_index=0),
                       QuestionOption(question_version_id=v.id, text="b", is_correct=False, order_index=1)])
        await s.commit()


async def test_blueprint_by_co_and_bloom_and_coverage_on_preview(client, factory, sessionmaker):
    c = await _setup(client, factory, sessionmaker)
    cos = await _add_cos(client, c, n=3)
    inst_id = c["inst"].id
    # The first two rules take all tagged questions, so the "any" rule gets the untagged one.
    await _approved(sessionmaker, inst_id, c["cs301"], None, None, 1, 2, "U")
    await _approved(sessionmaker, inst_id, c["cs301"], cos[0]["id"], "remember", 1, 3, "R")
    await _approved(sessionmaker, inst_id, c["cs301"], cos[1]["id"], "apply", 2, 3, "A")
    db_cos = await _add_cos(client, c, course_key="cs302", n=1, headers=c["admin"])

    exam = {"title": "CIA-1", "course_offering_id": c["offering"], "exam_type": "CIA-1", "weightage": 20,
            "duration_minutes": 30, "distribution": [
                {"count": 3, "co_id": cos[0]["id"], "bloom_level": "remember"},
                {"count": 3, "co_id": cos[1]["id"]},
                {"count": 1}]}
    bad = {**exam, "distribution": [{"count": 1, "co_id": db_cos[0]["id"]}]}
    r = await client.post(f"{c['base']}/exams", headers=c["fac"], json=bad)
    assert r.status_code == 422 and r.json()["detail"] == "Choose a course outcome of this exam's course"

    short = {**exam, "distribution": [{"count": 4, "co_id": cos[0]["id"], "bloom_level": "remember"}]}
    r = await client.post(f"{c['base']}/exams", headers=c["fac"], json=short)
    assert r.status_code in (200, 201), r.text
    sid = r.json()["id"]
    await client.post(f"{c['base']}/exams/{sid}/submit", headers=c["fac"])
    r = await client.post(f"{c['base']}/exams/{sid}/approve", headers=c["admin"])
    assert r.status_code == 400
    assert "at Bloom's level Remember for CO1: needs 4, only 3 approved" in r.json()["detail"]

    r = await client.post(f"{c['base']}/exams", headers=c["fac"], json=exam)
    eid = r.json()["id"]
    await client.post(f"{c['base']}/exams/{eid}/submit", headers=c["fac"])
    r = await client.post(f"{c['base']}/exams/{eid}/approve", headers=c["admin"])
    assert r.status_code == 200, r.text

    r = await client.get(f"{c['base']}/exams/{eid}/coverage", headers=c["fac"])
    assert r.status_code == 200
    cov = r.json()
    assert cov["questions"] == 7
    by_co = {row["code"]: (row["questions"], row["marks"]) for row in cov["by_co"]}
    assert by_co == {"CO1": (3, 3), "CO2": (3, 6), "CO3": (0, 0), None: (1, 1)}
    assert cov["total_marks"] == 10
    assert [row["code"] for row in cov["by_co"]] == ["CO1", "CO2", "CO3", None]
    by_bloom = {row["level"]: (row["marks"], row["percent"]) for row in cov["by_bloom"]}
    assert by_bloom["remember"] == (3, 30.0) and by_bloom["apply"] == (6, 60.0)
    assert by_bloom["create"] == (0, 0.0) and by_bloom[None] == (1, 10.0)
    assert [row["label"] for row in cov["by_bloom"]][:6] == [
        "Remember", "Understand", "Apply", "Analyze", "Evaluate", "Create"]

    preview = (await client.get(f"{c['base']}/exams/{eid}/preview", headers=c["fac"])).json()
    assert {p["co_code"] for p in preview} <= {"CO1", "CO2", None}
    assert all("is_correct" not in o or o["is_correct"] is None for p in preview for o in p["options"])

    # Pinned in an approved exam: tags are fixed.
    vid = preview[0]["version_id"]
    r = await client.put(f"{c['base']}/versions/{vid}/tags", headers=c["admin"], json={"bloom_level": "create"})
    assert r.status_code == 409

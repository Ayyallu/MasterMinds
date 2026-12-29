"""US-11 (revised): short-answer and essay questions with manual marking."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from app.models import (
    AttemptScore,
    AuditEvent,
    ClassGroup,
    Enrollment,
    EnrollmentStatus,
    Question,
    QuestionStatus,
    QuestionVersion,
    RoleName,
    TeacherAssignment,
)
from app.schemas_ai import GenerationRequest
from tests.test_scoring import _approved_mcq, _headers, _set_rule

MODEL = "Photosynthesis turns light into chemical energy."


async def _approved_descriptive(sessionmaker, institution_id, qtype, marks):
    async with sessionmaker() as s:
        q = Question(institution_id=institution_id, is_global=False)
        s.add(q)
        await s.flush()
        v = QuestionVersion(
            question_id=q.id, version_no=1, type=qtype, text=f"Explain ({qtype})",
            difficulty="easy", marks=marks, model_answer=MODEL,
            status=QuestionStatus.approved.value,
        )
        s.add(v)
        await s.commit()
        return v.id


@pytest.fixture
async def env(client, factory, sessionmaker):
    inst = await factory.institution("DQ")
    await factory.user(email="dqadmin@example.com", role=RoleName.institution_admin, institution=inst)
    fac = await factory.user(email="dqfac@example.com", role=RoleName.teacher, institution=inst)
    await factory.user(email="dqother@example.com", role=RoleName.teacher, institution=inst)
    a = await factory.user(email="dqa@example.com", role=RoleName.student, institution=inst,
                           full_name="Asha", register_number="R1")
    b = await factory.user(email="dqb@example.com", role=RoleName.student, institution=inst,
                           full_name="Bala", register_number="R2")
    async with sessionmaker() as s:
        cg = ClassGroup(institution_id=inst.id, name="C", kind="class")
        s.add(cg)
        await s.flush()
        for stu in (a, b):
            s.add(Enrollment(institution_id=inst.id, student_user_id=stu.id, class_group_id=cg.id,
                             status=EnrollmentStatus.active.value))
        s.add(TeacherAssignment(institution_id=inst.id, teacher_user_id=fac.id, class_group_id=cg.id))
        await s.commit()
        cg_id = cg.id
    await _approved_mcq(sessionmaker, inst.id, 1)  # 2 marks, "a" is correct
    short = await _approved_descriptive(sessionmaker, inst.id, "short_answer", 5)
    essay = await _approved_descriptive(sessionmaker, inst.id, "essay", 10)
    admin = await _headers(client, "dqadmin@example.com")
    base = f"/institutions/{inst.id}"
    r = await client.post(f"{base}/exams", json={
        "title": "Written", "class_group_id": cg_id, "duration_minutes": 60,
        "distribution": [{"type": "single_mcq", "count": 1}, {"type": "short_answer", "count": 1},
                         {"type": "essay", "count": 1}]}, headers=admin)
    assert r.status_code in (200, 201), r.text
    eid = r.json()["id"]
    await client.post(f"{base}/exams/{eid}/submit", headers=admin)
    r = await client.post(f"{base}/exams/{eid}/approve", headers=admin)
    assert r.status_code == 200, r.text
    r = await client.post(f"{base}/exams/{eid}/schedule",
                          json={"start_at": "2020-01-01T00:00:00Z", "end_at": "2035-01-01T00:00:00Z"},
                          headers=admin)
    assert r.status_code == 200, r.text
    return {"inst": inst, "base": base, "eid": eid, "admin": admin, "short": short, "essay": essay,
            "a": a, "b": b}


async def _sit(client, env, email, *, short_text="Light to sugar", essay_text="A long essay", submit=True):
    sh = await _headers(client, email)
    start = (await client.post(f"/exams/{env['eid']}/attempts/start", headers=sh)).json()
    aid = start["id"]
    for q in start["questions"]:
        vid = q["question_version_id"]
        if q["type"] == "single_mcq":
            oid = next(o["id"] for o in q["options"] if o["text"] == "a")
            body = {"selected_option_ids": [oid]}
        else:
            assert q["options"] == [] and "model_answer" not in q
            body = {"text": short_text if q["type"] == "short_answer" else essay_text}
        r = await client.put(f"/attempts/{aid}/answers/{vid}", json=body, headers=sh)
        assert r.status_code == 200, r.text
    if submit:
        await client.post(f"/attempts/{aid}/submit", headers=sh)
    return aid, sh


async def _mark(client, env, aid, vid, marks, comment=None, headers=None):
    body = {"marks": marks} if comment is None else {"marks": marks, "comment": comment}
    return await client.put(f"{env['base']}/attempts/{aid}/marks/{vid}", json=body,
                            headers=headers or env["admin"])


# --- Writing questions -------------------------------------------------------

async def test_create_descriptive_question_model_answer_is_staff_only(client, env):
    base, admin = env["base"], env["admin"]
    r = await client.post(f"{base}/questions", json={
        "type": "essay", "text": "Discuss", "marks": 10, "model_answer": "  Key points  "}, headers=admin)
    assert r.status_code == 201, r.text
    versions = (await client.get(f"{base}/questions/{r.json()['question_id']}/versions", headers=admin)).json()
    out = versions[0]
    assert out["type"] == "essay" and out["options"] == [] and out["model_answer"] == "Key points"

    bad = await client.post(f"{base}/questions", json={
        "type": "short_answer", "text": "Q", "options": [{"text": "x", "is_correct": True}]}, headers=admin)
    assert bad.status_code == 422 and "no options" in bad.text
    bad = await client.post(f"{base}/questions", json={
        "type": "single_mcq", "text": "Q", "model_answer": "m",
        "options": [{"text": "x", "is_correct": True}, {"text": "y"}]}, headers=admin)
    assert bad.status_code == 422 and "model answer" in bad.text
    bad = await client.post(f"{base}/questions", json={
        "type": "essay", "text": "Q", "model_answer": "x" * 10001}, headers=admin)
    assert bad.status_code == 422

    # The staff preview of an exam shows the question as students see it.
    prev = await client.get(f"{base}/exams/{env['eid']}/preview", headers=admin)
    assert prev.status_code == 200 and "essay" in prev.text and MODEL not in prev.text


async def test_ai_generation_refuses_descriptive_types():
    with pytest.raises(ValueError, match="AI makes only"):
        GenerationRequest(question_type="essay", count=2)
    with pytest.raises(ValueError, match="AI makes only"):
        GenerationRequest(mix=[{"question_type": "single_mcq", "count": 1},
                               {"question_type": "short_answer", "count": 1}])
    assert GenerationRequest(question_type="numerical", count=2).parts() == [("numerical", 2)]


# --- Answering ---------------------------------------------------------------

async def test_answers_are_autosaved_with_limits(client, env):
    sh = await _headers(client, "dqa@example.com")
    start = (await client.post(f"/exams/{env['eid']}/attempts/start", headers=sh)).json()
    aid = start["id"]
    url = f"/attempts/{aid}/answers/{env['short']}"
    assert (await client.put(url, json={"text": "x" * 1001}, headers=sh)).status_code == 400
    assert (await client.put(url, json={"selected_option_ids": [1]}, headers=sh)).status_code == 400
    first = await client.put(url, json={"text": "x" * 1000}, headers=sh)
    again = await client.put(url, json={"text": "Light to sugar"}, headers=sh)
    assert first.status_code == 200 and again.json()["answer_version"] == first.json()["answer_version"] + 1
    essay = f"/attempts/{aid}/answers/{env['essay']}"
    assert (await client.put(essay, json={"text": "y" * 10000}, headers=sh)).status_code == 200
    assert (await client.put(essay, json={"text": "y" * 10001}, headers=sh)).status_code == 400
    view = (await client.get(f"/attempts/{aid}", headers=sh)).json()
    saved = {q["question_version_id"]: q["answer"] for q in view["questions"]}
    assert saved[env["short"]] == {"text": "Light to sugar"}
    assert MODEL not in str(view)


# --- Scoring, marking and publishing -------------------------------------------

async def test_scoring_waits_for_marking_and_keeps_marks(client, env, sessionmaker):
    base, admin, eid = env["base"], env["admin"], env["eid"]
    aid, _ = await _sit(client, env, "dqa@example.com")
    r = await client.post(f"{base}/exams/{eid}/score", headers=admin)
    assert r.json()["scored_attempts"] == 1
    report = (await client.get(f"{base}/exams/{eid}/report", headers=admin)).json()
    row = report["rows"][0]
    assert report["has_descriptive"] is True and report["needs_marking"] == 2
    assert row["needs_marking"] == 2 and row["awarded_marks"] == 2 and row["total_marks"] == 17

    r = await _mark(client, env, aid, env["short"], 4, "Good")
    assert r.status_code == 200, r.text
    assert r.json()["awarded_marks"] == 6 and r.json()["needs_marking"] == 1
    # Scoring again never wipes a manual mark.
    await client.post(f"{base}/exams/{eid}/score", headers=admin)
    async with sessionmaker() as s:
        score = await s.scalar(select(AttemptScore).where(AttemptScore.attempt_id == aid))
        assert score.awarded_marks == 6
    hist = (await client.get(f"{base}/attempts/{aid}/score-history", headers=admin)).json()["entries"]
    assert [e["kind"] for e in hist] == ["automatic", "marking", "automatic"]
    assert hist[1]["previous_marks"] == 2 and hist[1]["awarded_marks"] == 6 and hist[1]["by_name"]

    # Repeating the same mark records nothing new; a change does.
    again = await _mark(client, env, aid, env["short"], 4, "Good")
    assert again.json()["changed"] is False
    assert len((await client.get(f"{base}/attempts/{aid}/score-history", headers=admin)).json()["entries"]) == 3
    async with sessionmaker() as s:
        audits = (await s.scalars(select(AuditEvent).where(AuditEvent.event_type == "answer.marked"))).all()
        assert len(audits) == 1 and audits[0].detail["marks"] == 4


async def test_mark_rules(client, env, factory):
    base, eid = env["base"], env["eid"]
    open_aid, _ = await _sit(client, env, "dqb@example.com", submit=False)
    assert (await _mark(client, env, open_aid, env["short"], 1)).status_code == 409  # still writing
    aid, _ = await _sit(client, env, "dqa@example.com", short_text="   ")
    assert (await _mark(client, env, aid, env["short"], 1)).status_code == 409  # blank answer
    assert (await _mark(client, env, aid, env["essay"], 11)).status_code == 400
    assert (await _mark(client, env, aid, env["essay"], -1)).status_code == 422
    r = await _mark(client, env, aid, env["essay"], 7, "x" * 1001)
    assert r.status_code == 422
    # Objective questions are scored by the computer.
    preview = (await client.get(f"{base}/exams/{eid}/preview", headers=env["admin"])).json()
    mcq = next(q["version_id"] for q in preview if q["type"] == "single_mcq")
    assert (await _mark(client, env, aid, mcq, 1)).status_code == 400

    # Faculty of the exam's section may mark; other faculty may not.
    fac = await _headers(client, "dqfac@example.com")
    other = await _headers(client, "dqother@example.com")
    assert (await _mark(client, env, aid, env["essay"], 7, headers=other)).status_code == 403
    assert (await client.get(f"{base}/exams/{eid}/marking", headers=other)).status_code == 403
    assert (await _mark(client, env, aid, env["essay"], 7, " ", headers=fac)).status_code == 200
    # Another college's staff cannot see or mark the attempt.
    inst2 = await factory.institution("DQ2")
    await factory.user(email="dq2admin@example.com", role=RoleName.institution_admin, institution=inst2)
    h2 = await _headers(client, "dq2admin@example.com")
    r = await client.put(f"/institutions/{inst2.id}/attempts/{aid}/marks/{env['essay']}",
                         json={"marks": 1}, headers=h2)
    assert r.status_code == 404
    # A student cannot mark.
    sh = await _headers(client, "dqa@example.com")
    assert (await _mark(client, env, aid, env["essay"], 10, headers=sh)).status_code == 403


async def test_marking_queue(client, env):
    base, admin, eid = env["base"], env["admin"], env["eid"]
    aid_b, _ = await _sit(client, env, "dqb@example.com", short_text="Bala's answer")
    aid_a, _ = await _sit(client, env, "dqa@example.com", short_text="Asha's answer", essay_text="")
    await _mark(client, env, aid_b, env["short"], 3, "Fine")
    q = (await client.get(f"{base}/exams/{eid}/marking", headers=admin)).json()
    assert q["needs_marking"] == 2 and [x["type"] for x in q["questions"]] == ["short_answer", "essay"]
    short = q["questions"][0]
    assert short["model_answer"] == MODEL and short["marks"] == 5 and short["needs_marking"] == 1
    assert [(x["register_number"], x["answer"]) for x in short["answers"]] == [
        ("R1", "Asha's answer"), ("R2", "Bala's answer")]
    assert short["answers"][1]["marks_awarded"] == 3 and short["answers"][1]["comment"] == "Fine"
    assert short["answers"][1]["marked_by_name"]
    # A blank essay needs no mark and is not listed.
    assert [x["attempt_id"] for x in q["questions"][1]["answers"]] == [aid_b]
    fac = await _headers(client, "dqfac@example.com")
    assert (await client.get(f"{base}/exams/{eid}/marking", headers=fac)).status_code == 200
    assert aid_a


async def test_publish_waits_for_marking_then_student_sees_marks(client, env):
    base, admin, eid = env["base"], env["admin"], env["eid"]
    aid, sh = await _sit(client, env, "dqa@example.com")
    await client.post(f"{base}/exams/{eid}/score", headers=admin)
    await client.post(f"{base}/exams/{eid}/close", headers=admin)
    r = await client.post(f"{base}/exams/{eid}/publish-results", headers=admin)
    assert r.status_code == 409 and r.json()["detail"].startswith("2 answers still need marking")
    await _mark(client, env, aid, env["short"], 5, "Well explained")
    r = await client.post(f"{base}/exams/{eid}/publish-results", headers=admin)
    assert r.status_code == 409 and r.json()["detail"].startswith("1 answer still needs marking")
    # A correction waits for marking too, so it can never hide an unmarked answer.
    r = await client.post(f"{base}/attempts/{aid}/correct", json={"awarded_marks": 3, "reason": "x"},
                          headers=admin)
    assert r.status_code == 409
    await _mark(client, env, aid, env["essay"], 6)
    r = await client.post(f"{base}/exams/{eid}/publish-results", headers=admin)
    assert r.status_code == 200, r.text

    res = (await client.get(f"/attempts/{aid}/result", headers=sh)).json()
    assert res["awarded_marks"] == 13 and res["total_marks"] == 17
    by_type = {q["type"]: q for q in res["questions"]}
    assert by_type["short_answer"]["your_answer"] == "Light to sugar"
    assert by_type["short_answer"]["awarded"] == 5 and by_type["short_answer"]["comment"] == "Well explained"
    assert by_type["essay"]["awarded"] == 6 and by_type["essay"]["comment"] is None
    assert MODEL not in str(res)
    # After publishing, marks change only through a correction.
    assert (await _mark(client, env, aid, env["essay"], 9)).status_code == 409


async def test_after_close_release_waits_for_marking(client, env, sessionmaker):
    base, admin, eid = env["base"], env["admin"], env["eid"]
    await _set_rule(sessionmaker, eid)
    aid, sh = await _sit(client, env, "dqa@example.com")
    await client.post(f"{base}/exams/{eid}/close", headers=admin)
    exam = (await client.get(f"{base}/exams/{eid}", headers=admin)).json()
    assert exam["status"] == "closed" and exam["results_published"] is False
    assert (await client.get(f"/attempts/{aid}/result", headers=sh)).status_code == 403
    assert (await client.get(f"{base}/exams/{eid}/report", headers=admin)).json()["needs_marking"] == 2
    await _mark(client, env, aid, env["short"], 2)
    await _mark(client, env, aid, env["essay"], 8)
    # Released on the next look once nothing needs marking; marks are kept.
    res = await client.get(f"/attempts/{aid}/result", headers=sh)
    assert res.status_code == 200 and res.json()["awarded_marks"] == 12


async def test_corrected_attempt_cannot_be_marked(client, env):
    base, admin, eid = env["base"], env["admin"], env["eid"]
    aid, _ = await _sit(client, env, "dqa@example.com", short_text="", essay_text="Essay")
    await _mark(client, env, aid, env["essay"], 4)
    r = await client.post(f"{base}/attempts/{aid}/correct", json={"awarded_marks": 9, "reason": "Recount"},
                          headers=admin)
    assert r.status_code == 200, r.text
    assert (await _mark(client, env, aid, env["essay"], 5)).status_code == 409
    q = (await client.get(f"{base}/exams/{eid}/marking", headers=admin)).json()
    assert q["questions"][1]["answers"][0]["corrected"] is True


async def test_item_analysis_skips_descriptive(client, env):
    base, admin, eid = env["base"], env["admin"], env["eid"]
    aid, _ = await _sit(client, env, "dqa@example.com")
    await _mark(client, env, aid, env["short"], 5)
    await _mark(client, env, aid, env["essay"], 5)
    await client.post(f"{base}/exams/{eid}/close", headers=admin)
    report = (await client.get(f"{base}/exams/{eid}/analysis", headers=admin)).json()
    assert [i["type"] for i in report["items"]] == ["single_mcq"]
    # Their marks still count for attainment.
    assert report["by_co"][0]["marks"] == 17

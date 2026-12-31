"""US-106: practice tests (unmarked, unlimited tries, answers shown after submit)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from app.models import (
    AuditEvent,
    Exam,
    ExamAttempt,
    ExamQuestion,
    Notification,
    Question,
    QuestionOption,
    QuestionStatus,
    QuestionVersion,
)
from tests.test_exam_offerings import WINDOW, _give_passwords, _student_headers
from tests.test_offerings import _college, _headers, _students

KEY_FIELDS = ("correct_answer", "tolerance", "explanation")


async def _questions(sessionmaker, inst_id, n, course_id, *, practice=0, numerical=False):
    """n approved single-choice questions ("a" is correct); the first `practice`
    of them are allowed in practice. Returns their question ids."""
    ids = []
    async with sessionmaker() as s:
        for i in range(n):
            q = Question(institution_id=inst_id, is_global=False, allowed_in_practice=i < practice)
            s.add(q)
            await s.flush()
            if numerical:
                v = QuestionVersion(question_id=q.id, version_no=1, course_id=course_id, type="numerical", text=f"N{i}",
                                    explanation=f"Why N{i}", difficulty="easy", marks=2,
                                    numerical_answer="3.14", numerical_tolerance="0.01",
                                    status=QuestionStatus.approved.value)
                s.add(v)
            else:
                v = QuestionVersion(question_id=q.id, version_no=1, course_id=course_id, type="single_mcq", text=f"Q{i}",
                                    explanation=f"Why Q{i}", difficulty="easy", marks=2,
                                    status=QuestionStatus.approved.value)
                s.add(v)
                await s.flush()
                s.add_all([
                    QuestionOption(question_version_id=v.id, text="a", is_correct=True, order_index=0),
                    QuestionOption(question_version_id=v.id, text="b", is_correct=False, order_index=1),
                ])
            ids.append(q.id)
        await s.commit()
    return ids


def _body(oid, **extra):
    return {"title": "Unit 1 practice", "course_offering_id": oid, "exam_type": "Practice",
            "duration_minutes": 30, "distribution": [{"type": "single_mcq", "count": 2}], **extra}


async def _setup(client, factory, sessionmaker):
    c = await _college(client, factory)
    oid = (await client.post(f"{c['base']}/offerings", json={
        "course_id": c["cs301"], "term_id": c["term"], "section_ids": [c["sec"]["A"]],
        "faculty_user_ids": [c["rao"].id]}, headers=c["h"])).json()["id"]
    studs = await _students(client, c, "A")
    await _give_passwords(sessionmaker, list(studs.values()))
    return c, oid, sorted(studs)


async def _live(client, c, body):
    r = await client.post(f"{c['base']}/exams", json=body, headers=c["h"])
    assert r.status_code == 201, r.text
    eid = r.json()["id"]
    base = f"{c['base']}/exams/{eid}"
    assert (await client.post(f"{base}/submit", headers=c["h"])).status_code == 200
    r = await client.post(f"{base}/approve", headers=c["h"])
    assert r.status_code == 200, r.text
    assert (await client.post(f"{base}/schedule", json=WINDOW, headers=c["h"])).status_code == 200
    return eid


async def _take(client, eid, sh, *, submit=True):
    start = await client.post(f"/exams/{eid}/attempts/start", headers=sh)
    assert start.status_code == 200, start.text
    att = start.json()
    for idx, q in enumerate(att["questions"]):
        if q["type"] == "numerical":
            body = {"numerical_value": "3.14" if idx == 0 else "9"}
        else:
            want = "a" if idx == 0 else "b"
            body = {"selected_option_ids": [next(o["id"] for o in q["options"] if o["text"] == want)]}
        r = await client.put(f"/attempts/{att['id']}/answers/{q['question_version_id']}", json=body, headers=sh)
        assert r.status_code == 200, r.text
    if submit:
        assert (await client.post(f"/attempts/{att['id']}/submit", headers=sh)).status_code == 200
    return att


def _no_keys(result):
    for q in result["questions"]:
        assert not any(k in q for k in KEY_FIELDS), q
        assert all("is_correct" not in o for o in q["options"]), q


async def test_practice_weightage_is_fixed_at_zero(client, factory, sessionmaker):
    c, oid, _ = await _setup(client, factory, sessionmaker)
    url = f"{c['base']}/exams"
    r = await client.post(url, json=_body(oid), headers=c["h"])
    assert r.status_code == 201, r.text
    assert r.json()["exam_type"] == "Practice" and r.json()["weightage"] == 0.0
    assert (await client.post(url, json=_body(oid, weightage=0), headers=c["h"])).status_code == 201
    r = await client.post(url, json=_body(oid, weightage=10), headers=c["h"])
    assert r.status_code == 422 and "its weightage is 0" in r.text
    # Changing a marked draft into a practice test with a weightage is refused too.
    cia = (await client.post(url, json={**_body(oid), "exam_type": "CIA-1", "weightage": 20}, headers=c["h"])).json()
    r = await client.put(f"{url}/{cia['id']}", json=_body(oid, weightage=20), headers=c["h"])
    assert r.status_code == 422 and "its weightage is 0" in r.text


async def test_staff_toggle_allowed_in_practice(client, factory, sessionmaker):
    c, _, rolls = await _setup(client, factory, sessionmaker)
    qid, other = await _questions(sessionmaker, c["inst"].id, 2, c["cs301"])
    rao = await _headers(client, "rao@COL1.edu")
    url = f"{c['base']}/questions/{qid}/practice"
    r = await client.put(url, json={"allowed": True}, headers=rao)
    assert r.status_code == 200 and r.json() == {"question_id": qid, "allowed_in_practice": True, "changed": True}
    r = await client.put(url, json={"allowed": True}, headers=rao)
    assert r.json()["changed"] is False
    async with sessionmaker() as s:
        assert await s.scalar(select(func.count(QuestionVersion.id)).where(QuestionVersion.question_id == qid)) == 1
        ev = await s.scalar(select(AuditEvent).where(AuditEvent.event_type == "question.practice_changed"))
        assert ev is not None and ev.target == str(qid)
    rows = (await client.post(f"{c['base']}/questions/search", json={}, headers=rao)).json()
    assert {r["question_id"]: r["allowed_in_practice"] for r in rows} == {qid: True, other: False}
    only = (await client.post(f"{c['base']}/questions/search", json={"practice": True}, headers=rao)).json()
    assert [r["question_id"] for r in only] == [qid]
    rest = (await client.post(f"{c['base']}/questions/search", json={"practice": False}, headers=rao)).json()
    assert [r["question_id"] for r in rest] == [other]
    # Students and other colleges cannot change it; retired questions are locked.
    sh = await _student_headers(client, "COL1", rolls[0])
    assert (await client.put(url, json={"allowed": False}, headers=sh)).status_code == 403
    col2 = await _college(client, factory, code="COL2")
    assert (await client.put(f"{col2['base']}/questions/{qid}/practice", json={"allowed": False},
                             headers=col2["h"])).status_code == 404
    assert (await client.post(f"{c['base']}/questions/{other}/retire", headers=c["h"])).status_code == 200
    r = await client.put(f"{c['base']}/questions/{other}/practice", json={"allowed": True}, headers=rao)
    assert r.status_code == 409


async def test_practice_pool_uses_only_allowed_questions(client, factory, sessionmaker):
    c, oid, _ = await _setup(client, factory, sessionmaker)
    qids = await _questions(sessionmaker, c["inst"].id, 5, c["cs301"], practice=2)
    eid = (await client.post(f"{c['base']}/exams", json=_body(oid, distribution=[{"type": "single_mcq", "count": 3}]),
                             headers=c["h"])).json()["id"]
    base = f"{c['base']}/exams/{eid}"
    await client.post(f"{base}/submit", headers=c["h"])
    r = await client.post(f"{base}/approve", headers=c["h"])
    assert r.status_code == 400
    assert "allowed in practice" in r.json()["detail"] and "needs 3, only 2" in r.json()["detail"]
    await client.put(f"{c['base']}/questions/{qids[4]}/practice", json={"allowed": True}, headers=c["h"])
    assert (await client.post(f"{base}/approve", headers=c["h"])).status_code == 200
    async with sessionmaker() as s:
        pinned = (await s.scalars(
            select(QuestionVersion.question_id).join(ExamQuestion, ExamQuestion.question_version_id == QuestionVersion.id)
            .where(ExamQuestion.exam_id == eid))).all()
    assert set(pinned) == {qids[0], qids[1], qids[4]}
    # US-132: a marked exam uses only the others, not even by hand.
    for body, status in (({"distribution": [{"type": "single_mcq", "count": 3}]}, 400),
                         ({"distribution": [{"type": "single_mcq", "count": 2}]}, 200),
                         ({"distribution": [], "chosen_question_ids": qids[2:4]}, 200)):
        cia = (await client.post(f"{c['base']}/exams", json={**_body(oid), "exam_type": "CIA-1", "weightage": 20, **body},
                                 headers=c["h"])).json()["id"]
        await client.post(f"{c['base']}/exams/{cia}/submit", headers=c["h"])
        r = await client.post(f"{c['base']}/exams/{cia}/approve", headers=c["h"])
        assert r.status_code == status, r.text
        assert status == 200 or "kept for practice, so students may have seen their answers" in r.json()["detail"]
    r = await client.post(f"{c['base']}/exams", headers=c["h"], json={
        **_body(oid), "exam_type": "CIA-1", "weightage": 20, "distribution": [], "chosen_question_ids": qids})
    assert r.status_code == 422 and "are kept for practice" in r.json()["detail"]
    async with sessionmaker() as s:
        assert set((await s.scalars(
            select(QuestionVersion.question_id).join(ExamQuestion, ExamQuestion.question_version_id == QuestionVersion.id)
            .where(ExamQuestion.exam_id == cia - 1))).all()) == {qids[2], qids[3]}


async def test_unlimited_retries_and_instant_result_with_key(client, factory, sessionmaker):
    c, oid, rolls = await _setup(client, factory, sessionmaker)
    await _questions(sessionmaker, c["inst"].id, 2, c["cs301"], practice=2)
    eid = await _live(client, c, _body(oid, attempt_limit=1))
    sh = await _student_headers(client, "COL1", rolls[0])

    # In progress: neither the attempt nor the result shows the key.
    att = await _take(client, eid, sh, submit=False)
    view = (await client.get(f"/attempts/{att['id']}", headers=sh)).json()
    assert view["practice"] is True and att["practice"] is True
    assert all("is_correct" not in o for q in view["questions"] for o in q["options"])
    assert all(not any(k in q for k in KEY_FIELDS) for q in view["questions"])
    r = await client.get(f"/attempts/{att['id']}/result", headers=sh)
    assert r.status_code == 403 and "Submit this practice test" in r.text
    assert "is_correct" not in r.text and "Why Q" not in r.text

    # Submitted: scored at once, with the correct answer and explanation, unpublished.
    assert (await client.post(f"/attempts/{att['id']}/submit", headers=sh)).status_code == 200
    r = await client.get(f"/attempts/{att['id']}/result", headers=sh)
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["practice"] is True and res["awarded_marks"] == 2 and res["total_marks"] == 4
    for q in res["questions"]:
        assert q["explanation"] == f"Why {q['text']}"
        assert {o["text"]: o["is_correct"] for o in q["options"]} == {"a": True, "b": False}
        assert any(o["selected"] for o in q["options"])
    assert sorted(q["correct"] for q in res["questions"]) == [False, True]
    async with sessionmaker() as s:
        assert (await s.get(Exam, eid)).results_published is False

    # Again and again, past the attempt limit, each with its own snapshot.
    seen = {att["id"]}
    for no in (2, 3):
        again = await _take(client, eid, sh)
        assert again["attempt_no"] == no and again["id"] not in seen
        seen.add(again["id"])
    listed = next(e for e in (await client.get("/student/exams", headers=sh)).json() if e["id"] == eid)
    assert listed["practice"] is True and listed["can_start"] is True
    assert [(a["attempt_no"], a["awarded_marks"]) for a in listed["attempts"]] == [(1, 2), (2, 2), (3, 2)]

    # Only the student who owns the attempt sees it.
    other = await _student_headers(client, "COL1", rolls[1])
    assert (await client.get(f"/attempts/{att['id']}/result", headers=other)).status_code == 404


async def test_numerical_practice_result_and_expired_attempt(client, factory, sessionmaker):
    c, oid, rolls = await _setup(client, factory, sessionmaker)
    await _questions(sessionmaker, c["inst"].id, 2, c["cs301"], practice=2, numerical=True)
    eid = await _live(client, c, _body(oid, randomize=False, distribution=[{"type": "numerical", "count": 2}]))
    sh = await _student_headers(client, "COL1", rolls[0])
    att = await _take(client, eid, sh, submit=False)
    # Time runs out without a submit: the result is scored when opened.
    async with sessionmaker() as s:
        row = await s.get(ExamAttempt, att["id"])
        row.deadline_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        await s.commit()
    r = await client.get(f"/attempts/{att['id']}/result", headers=sh)
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["awarded_marks"] == 2
    assert [(q["your_answer"], q["correct_answer"], q["tolerance"], q["correct"]) for q in res["questions"]] == [
        ("3.14", "3.14", "0.01", True), ("9", "3.14", "0.01", False)]


async def test_marked_exam_types_never_return_the_key(client, factory, sessionmaker):
    c, oid, rolls = await _setup(client, factory, sessionmaker)
    await _questions(sessionmaker, c["inst"].id, 2, c["cs301"])
    sh = await _student_headers(client, "COL1", rolls[0])
    for exam_type in ("CIA-1", "CIA-2", "Mid-semester", "End-semester", "Quiz", "Practical"):
        eid = await _live(client, c, {**_body(oid), "exam_type": exam_type, "weightage": 10,
                                      "title": exam_type, "result_release_rule": "after_close"})
        att = await _take(client, eid, sh)
        r = await client.get(f"/attempts/{att['id']}/result", headers=sh)
        assert r.status_code == 403  # not released yet
        assert (await client.post(f"{c['base']}/exams/{eid}/close", headers=c["h"])).status_code == 200
        r = await client.get(f"/attempts/{att['id']}/result", headers=sh)
        assert r.status_code == 200, r.text
        res = r.json()
        assert res["practice"] is False and res["awarded_marks"] == 2
        _no_keys(res)
        assert "Why Q" not in r.text


async def test_practice_never_counts_and_sends_no_result_email(client, factory, sessionmaker):
    c, oid, rolls = await _setup(client, factory, sessionmaker)
    await _questions(sessionmaker, c["inst"].id, 2, c["cs301"], practice=2)
    eid = await _live(client, c, _body(oid, result_release_rule="after_close"))
    sh = await _student_headers(client, "COL1", rolls[0])
    await _take(client, eid, sh)
    assert (await client.post(f"{c['base']}/exams/{eid}/close", headers=c["h"])).status_code == 200
    async with sessionmaker() as s:
        sent = await s.scalar(select(func.count(Notification.id)).where(
            Notification.kind == "results_published"))
    assert sent == 0
    sheet = (await client.get(f"{c['base']}/offerings/{oid}/internal-marks", headers=c["h"])).json()
    assert sheet["exams"] == []
    assert [(n["exam_id"], n["reason"]) for n in sheet["not_counted"]] == [(eid, "Practice tests never count")]


async def test_staff_role_checks_unchanged(client, factory, sessionmaker):
    """A teacher who does not teach the offering cannot author a practice test."""
    c, oid, _ = await _setup(client, factory, sessionmaker)
    iyer = await _headers(client, "iyer@COL1.edu")
    assert (await client.post(f"{c['base']}/exams", json=_body(oid), headers=iyer)).status_code == 403
    rao = await _headers(client, "rao@COL1.edu")
    assert (await client.post(f"{c['base']}/exams", json=_body(oid), headers=rao)).status_code == 201


async def _written(sessionmaker, inst_id, qtype, course_id=None, *, practice=False):
    """An approved short-answer or essay question (US-11) with a model answer."""
    async with sessionmaker() as s:
        q = Question(institution_id=inst_id, is_global=False, allowed_in_practice=practice)
        s.add(q)
        await s.flush()
        s.add(QuestionVersion(question_id=q.id, version_no=1, course_id=course_id, type=qtype, text=f"Explain {qtype}",
                              difficulty="easy", marks=5, model_answer="Secret model answer",
                              status=QuestionStatus.approved.value))
        await s.commit()
        return q.id


async def test_written_questions_cannot_be_allowed_in_practice(client, factory, sessionmaker):
    """US-11 interaction: a practice result is instant, so no answer may need marking."""
    c, _, _ = await _setup(client, factory, sessionmaker)
    for qtype in ("short_answer", "essay"):
        qid = await _written(sessionmaker, c["inst"].id, qtype, c["cs301"])
        url = f"{c['base']}/questions/{qid}/practice"
        r = await client.put(url, json={"allowed": True}, headers=c["h"])
        assert r.status_code == 409 and "short-answer and essay answers need marking" in r.text
        async with sessionmaker() as s:
            assert (await s.get(Question, qid)).allowed_in_practice is False
    # A flag set earlier can still be cleared.
    flagged = await _written(sessionmaker, c["inst"].id, "essay", c["cs301"], practice=True)
    r = await client.put(f"{c['base']}/questions/{flagged}/practice", json={"allowed": False}, headers=c["h"])
    assert r.status_code == 200 and r.json()["changed"] is True


async def test_practice_blueprint_refuses_written_types(client, factory, sessionmaker):
    c, oid, _ = await _setup(client, factory, sessionmaker)
    url = f"{c['base']}/exams"
    for qtype in ("short_answer", "essay"):
        r = await client.post(url, json=_body(oid, distribution=[{"type": qtype, "count": 1}]), headers=c["h"])
        assert r.status_code == 422 and "short-answer and essay answers need marking" in r.text
    draft = (await client.post(url, json=_body(oid), headers=c["h"])).json()
    r = await client.put(f"{url}/{draft['id']}", json=_body(oid, distribution=[{"type": "essay", "count": 1}]),
                         headers=c["h"])
    assert r.status_code == 422
    # Marked exams may still ask for them.
    r = await client.post(url, json={**_body(oid), "exam_type": "CIA-1", "weightage": 20,
                                     "distribution": [{"type": "essay", "count": 1}]}, headers=c["h"])
    assert r.status_code == 201, r.text


async def test_practice_pool_never_picks_written_questions(client, factory, sessionmaker):
    c, oid, rolls = await _setup(client, factory, sessionmaker)
    qids = await _questions(sessionmaker, c["inst"].id, 2, c["cs301"], practice=2)
    # Flagged directly, as if allowed before the type rule: still never picked.
    await _written(sessionmaker, c["inst"].id, "essay", c["cs301"], practice=True)
    await _written(sessionmaker, c["inst"].id, "short_answer", c["cs301"], practice=True)
    any_type = [{"count": 3}]
    eid = (await client.post(f"{c['base']}/exams", json=_body(oid, distribution=any_type), headers=c["h"])).json()["id"]
    await client.post(f"{c['base']}/exams/{eid}/submit", headers=c["h"])
    r = await client.post(f"{c['base']}/exams/{eid}/approve", headers=c["h"])
    assert r.status_code == 400 and "needs 3, only 2" in r.json()["detail"]
    eid = await _live(client, c, _body(oid, title="Any type", distribution=[{"count": 2}]))
    async with sessionmaker() as s:
        pinned = (await s.scalars(
            select(QuestionVersion.question_id).join(ExamQuestion, ExamQuestion.question_version_id == QuestionVersion.id)
            .where(ExamQuestion.exam_id == eid))).all()
    assert set(pinned) == set(qids)


async def test_practice_result_never_includes_a_model_answer(client, factory, sessionmaker):
    c, oid, rolls = await _setup(client, factory, sessionmaker)
    qids = await _questions(sessionmaker, c["inst"].id, 2, c["cs301"], practice=2)
    async with sessionmaker() as s:
        for v in (await s.scalars(select(QuestionVersion).where(QuestionVersion.question_id.in_(qids)))).all():
            v.model_answer = "Secret model answer"
        await s.commit()
    eid = await _live(client, c, _body(oid))
    sh = await _student_headers(client, "COL1", rolls[0])
    att = await _take(client, eid, sh)
    r = await client.get(f"/attempts/{att['id']}/result", headers=sh)
    assert r.status_code == 200 and r.json()["practice"] is True
    assert "model_answer" not in r.text and "Secret model answer" not in r.text


# US-106 with US-108 (supplementary exams).

async def test_practice_test_is_never_a_supplementary_original(client, factory, sessionmaker):
    from tests.test_internal_marks import _exam

    c, oid, _ = await _setup(client, factory, sessionmaker)
    async with sessionmaker() as s:
        practice = await _exam(s, c["inst"].id, oid, "Unit 1 practice", "Practice", 0, 20)
        cia1 = await _exam(s, c["inst"].id, oid, "Unit 1", "CIA-1", 20, 20)
        await s.commit()
        ids = (practice.id, cia1.id)
    url = f"{c['base']}/exams"
    supp = {"title": "Supp", "course_offering_id": oid, "exam_type": "Supplementary", "pass_mark": 10,
            "duration_minutes": 30, "distribution": [{"type": "single_mcq", "count": 2}]}
    r = await client.post(url, json={**supp, "original_exam_id": ids[0]}, headers=c["h"])
    assert r.status_code == 422 and r.json()["detail"] == "Choose a regular exam as the original"
    r = await client.post(url, json={**supp, "original_exam_id": ids[1]}, headers=c["h"])
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    # A practice test is never supplementary itself: Practice drops any original
    # and pass mark and keeps weightage 0, on create and when a draft is edited.
    r = await client.post(url, json=_body(oid, original_exam_id=ids[1], pass_mark=10), headers=c["h"])
    assert r.status_code == 201, r.text
    ex = r.json()
    assert (ex["exam_type"], ex["weightage"], ex["original_exam_id"], ex["pass_mark"]) == ("Practice", 0.0, None, None)
    r = await client.put(f"{url}/{sid}", json=_body(oid, original_exam_id=ids[1], pass_mark=10, timezone="UTC"),
                         headers=c["h"])
    assert r.status_code == 200, r.text
    ex = r.json()
    assert (ex["exam_type"], ex["weightage"], ex["original_exam_id"], ex["pass_mark"]) == ("Practice", 0.0, None, None)


async def test_internal_marks_practice_never_counts_supplementary_better_result_stays(client, factory, sessionmaker):
    from tests.test_internal_marks import _attempt, _exam

    c, oid, rolls = await _setup(client, factory, sessionmaker)
    studs = await _students(client, c, "A")
    u = [studs[r] for r in rolls]
    async with sessionmaker() as s:
        cia1 = await _exam(s, c["inst"].id, oid, "Unit 1", "CIA-1", 20, 20, day=0)
        practice = await _exam(s, c["inst"].id, oid, "Unit 1 practice", "Practice", 0, 20, day=5)
        supp = await _exam(s, c["inst"].id, oid, "Unit 1 supp", "Supplementary", None, 25, day=10)
        supp.original_exam_id, supp.pass_mark = cia1.id, 10
        await s.flush()
        await _attempt(s, cia1, u[0], 8)
        await _attempt(s, practice, u[0], 20)
        await _attempt(s, supp, u[0], 14)   # 14/25 beats 8/20; the practice 20/20 never counts
        await _attempt(s, cia1, u[1], 12)
        await _attempt(s, practice, u[1], 20)  # practice result does not replace CIA-1
        await _attempt(s, practice, u[2], 18)  # absent from CIA-1: practice does not fill the slot
        await s.commit()
        ids = (cia1.id, practice.id, supp.id)
    sheet = (await client.get(f"{c['base']}/offerings/{oid}/internal-marks", headers=c["h"])).json()
    assert [e["exam_id"] for e in sheet["exams"]] == [ids[0]]
    assert [(n["exam_id"], n["reason"]) for n in sheet["not_counted"]] == [(ids[1], "Practice tests never count")]
    rows = {r["roll_number"]: r for r in sheet["rows"]}
    assert rows[rolls[0]]["exams"][0]["marks"] == 14 and rows[rolls[0]]["exams"][0]["weighted"] == "11.20"
    assert rows[rolls[0]]["exams"][0]["supplementary"]["exam_id"] == ids[2]
    assert rows[rolls[1]]["exams"][0]["weighted"] == "12.00" and "supplementary" not in rows[rolls[1]]["exams"][0]
    assert rows[rolls[2]]["exams"][0]["state"] == "absent"

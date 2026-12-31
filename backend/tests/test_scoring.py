from __future__ import annotations

from datetime import date

import pytest

from app.models import (
    ClassGroup,
    Enrollment,
    EnrollmentStatus,
    Exam,
    ExamAttempt,
    ExamStatus,
    Question,
    QuestionOption,
    QuestionStatus,
    QuestionVersion,
    RoleName,
)
from app.services import scoring_service


async def _login(client, **body):
    return await client.post("/auth/login", json=body)


async def _headers(client, email, password="Password123!"):
    r = await _login(client, email=email, password=password)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def _approved_mcq(sessionmaker, institution_id, n, course_id=None):
    async with sessionmaker() as s:
        for i in range(n):
            q = Question(institution_id=institution_id, is_global=False)
            s.add(q)
            await s.flush()
            v = QuestionVersion(
                question_id=q.id, version_no=1, type="single_mcq",
                text=f"Q{i}", difficulty="easy", marks=2, course_id=course_id,
                status=QuestionStatus.approved.value,
            )
            s.add(v)
            await s.flush()
            s.add_all([
                QuestionOption(question_version_id=v.id, text="a", is_correct=True, order_index=0),
                QuestionOption(question_version_id=v.id, text="b", is_correct=False, order_index=1),
            ])
        await s.commit()


@pytest.fixture
async def scored_env(client, factory, sessionmaker):
    inst = await factory.institution("SC")
    await factory.user(
        email="scadmin@example.com", role=RoleName.institution_admin, institution=inst
    )
    student = await factory.user(
        email="scstudent@example.com", role=RoleName.student, institution=inst
    )
    async with sessionmaker() as s:
        cg = ClassGroup(institution_id=inst.id, name="C", kind="class")
        s.add(cg)
        await s.flush()
        s.add(Enrollment(
            institution_id=inst.id, student_user_id=student.id,
            class_group_id=cg.id, status=EnrollmentStatus.active.value,
        ))
        await s.commit()
        cg_id = cg.id
    await _approved_mcq(sessionmaker, inst.id, 2)

    admin = await _headers(client, "scadmin@example.com")
    created = await client.post(
        f"/institutions/{inst.id}/exams",
        json={"title": "T", "class_group_id": cg_id, "duration_minutes": 60,
              "distribution": [{"type": "single_mcq", "count": 2}]},
        headers=admin,
    )
    eid = created.json()["id"]
    await client.post(f"/institutions/{inst.id}/exams/{eid}/submit", headers=admin)
    await client.post(f"/institutions/{inst.id}/exams/{eid}/approve", headers=admin)
    await client.post(
        f"/institutions/{inst.id}/exams/{eid}/schedule",
        json={"start_at": "2020-01-01T00:00:00Z", "end_at": "2035-01-01T00:00:00Z"},
        headers=admin,
    )
    return inst, eid


async def _complete_attempt(client, eid, sh, *, correct_first=True):
    start = await client.post(f"/exams/{eid}/attempts/start", headers=sh)
    aid = start.json()["id"]
    qs = start.json()["questions"]
    # Answer Q1 correct ("a"), Q2 wrong ("b").
    for idx, q in enumerate(qs):
        want = "a" if (idx == 0 and correct_first) else "b"
        oid = next(o["id"] for o in q["options"] if o["text"] == want)
        await client.put(
            f"/attempts/{aid}/answers/{q['question_version_id']}",
            json={"selected_option_ids": [oid]}, headers=sh,
        )
    await client.post(f"/attempts/{aid}/submit", headers=sh)
    return aid


async def test_score_publish_and_student_result(client, scored_env):
    inst, eid = scored_env
    admin = await _headers(client, "scadmin@example.com")
    sh = await _headers(client, "scstudent@example.com")
    aid = await _complete_attempt(client, eid, sh)

    scored = await client.post(
        f"/institutions/{inst.id}/exams/{eid}/score", headers=admin
    )
    assert scored.json()["scored_attempts"] == 1

    # Hidden before publish.
    pre = await client.get(f"/attempts/{aid}/result", headers=sh)
    assert pre.status_code == 403

    await client.post(f"/institutions/{inst.id}/exams/{eid}/close", headers=admin)

    pub = await client.post(
        f"/institutions/{inst.id}/exams/{eid}/publish-results", headers=admin
    )
    assert pub.json()["results_published"] is True

    res = await client.get(f"/attempts/{aid}/result", headers=sh)
    assert res.status_code == 200
    body = res.json()
    assert body["total_marks"] == 4
    assert body["awarded_marks"] == 2  # one correct (2), one wrong (0)
    # The question and the student's own response, never the key (owner
    # decision 2026-12-22).
    allowed = {"version_id", "type", "text", "options", "your_answer", "answered",
               "marks", "awarded", "correct", "report"}
    for q in body["questions"]:
        assert set(q.keys()) == allowed
        assert q["report"] is None  # US-129: only this student's own report
        assert q["text"]
        for o in q["options"]:
            assert set(o.keys()) == {"id", "text", "selected"}
    raw = res.text
    for leaked in ("is_correct", "explanation", "numerical_answer", "numerical_tolerance"):
        assert leaked not in raw
    assert any(o["selected"] for q in body["questions"] for o in q["options"])


async def test_rescore_blocked_after_publish(client, scored_env):
    inst, eid = scored_env
    admin = await _headers(client, "scadmin@example.com")
    sh = await _headers(client, "scstudent@example.com")
    await _complete_attempt(client, eid, sh)
    await client.post(f"/institutions/{inst.id}/exams/{eid}/score", headers=admin)
    await client.post(f"/institutions/{inst.id}/exams/{eid}/close", headers=admin)
    await client.post(f"/institutions/{inst.id}/exams/{eid}/publish-results", headers=admin)
    again = await client.post(
        f"/institutions/{inst.id}/exams/{eid}/score", headers=admin
    )
    assert again.status_code == 409


async def test_manual_correction_with_reason(client, scored_env):
    inst, eid = scored_env
    admin = await _headers(client, "scadmin@example.com")
    sh = await _headers(client, "scstudent@example.com")
    aid = await _complete_attempt(client, eid, sh)
    await client.post(f"/institutions/{inst.id}/exams/{eid}/score", headers=admin)

    corr = await client.post(
        f"/institutions/{inst.id}/attempts/{aid}/correct",
        json={"awarded_marks": 4, "reason": "re-marked Q2"},
        headers=admin,
    )
    assert corr.status_code == 200
    assert corr.json()["awarded_marks"] == 4
    assert corr.json()["score_version"] >= 2


async def test_report_and_csv_and_scope(client, scored_env, factory):
    inst, eid = scored_env
    admin = await _headers(client, "scadmin@example.com")
    sh = await _headers(client, "scstudent@example.com")
    await _complete_attempt(client, eid, sh)
    await client.post(f"/institutions/{inst.id}/exams/{eid}/score", headers=admin)

    rep = await client.get(f"/institutions/{inst.id}/exams/{eid}/report", headers=admin)
    j = rep.json()
    assert j["participants"] == 1 and j["completed"] == 1
    assert j["score_distribution"] == [2]

    csv_resp = await client.get(
        f"/institutions/{inst.id}/exams/{eid}/report.csv", headers=admin
    )
    assert csv_resp.status_code == 200
    assert "student_user_id" in csv_resp.text

    # A student cannot read the admin report.
    r = await client.get(f"/institutions/{inst.id}/exams/{eid}/report", headers=sh)
    assert r.status_code == 403


async def test_super_admin_report_audited(client, scored_env, factory):
    inst, eid = scored_env
    admin = await _headers(client, "scadmin@example.com")
    sh = await _headers(client, "scstudent@example.com")
    await _complete_attempt(client, eid, sh)
    await client.post(f"/institutions/{inst.id}/exams/{eid}/score", headers=admin)

    await factory.user(email="root@example.com", is_super_admin=True)
    root = await _headers(client, "root@example.com")
    r = await client.get(
        f"/admin/institutions/{inst.id}/exams/{eid}/report", headers=root
    )
    assert r.status_code == 200 and r.json()["participants"] == 1


async def test_enrollment_census(client, scored_env):
    inst, eid = scored_env
    admin = await _headers(client, "scadmin@example.com")
    r = await client.get(
        f"/institutions/{inst.id}/reports/enrollment",
        params={"census_date": date.today().isoformat()},
        headers=admin,
    )
    assert r.status_code == 200
    assert r.json()["active_enrollments"] >= 1


# --- Service-level scoring of all types (deterministic) ---
async def test_scoring_types_deterministic(sessionmaker, factory):
    inst = await factory.institution("TY")
    async with sessionmaker() as s:
        exam = Exam(institution_id=inst.id, title="x", status=ExamStatus.scheduled.value)
        s.add(exam)
        await s.flush()

        async def mk(qtype, marks, opts=None, num=None, tol=None):
            q = Question(institution_id=inst.id)
            s.add(q); await s.flush()
            v = QuestionVersion(question_id=q.id, version_no=1, type=qtype,
                                text="q", difficulty="easy", marks=marks,
                                status=QuestionStatus.approved.value,
                                numerical_answer=num, numerical_tolerance=tol)
            s.add(v); await s.flush()
            ids = []
            for i, (t, c) in enumerate(opts or []):
                o = QuestionOption(question_version_id=v.id, text=t, is_correct=c, order_index=i)
                s.add(o); await s.flush(); ids.append(o.id)
            return v, ids

        v_single, s_ids = await mk("single_mcq", 2, [("a", True), ("b", False)])
        v_multi, m_ids = await mk("multi_mcq", 3, [("a", True), ("b", True), ("c", False)])
        v_num, _ = await mk("numerical", 5, num="3.14", tol="0.01")
        await s.flush()

        attempt = ExamAttempt(
            exam_id=exam.id, institution_id=inst.id, student_user_id=1, attempt_no=1,
            status="submitted",
            snapshot={"marking": {"negative_marking": False}, "questions": [
                {"version_id": v_single.id, "type": "single_mcq", "marks": 2, "option_order": s_ids},
                {"version_id": v_multi.id, "type": "multi_mcq", "marks": 3, "option_order": m_ids},
                {"version_id": v_num.id, "type": "numerical", "marks": 5, "option_order": []},
            ]},
            started_at=scoring_service._utcnow(),
            deadline_at=scoring_service._utcnow(),
        )
        s.add(attempt); await s.flush()
        from app.models import AttemptAnswer
        # single correct (a), multi only one correct (all-or-nothing wrong),
        # numerical within tolerance (3.145 vs 3.14 +/- 0.01).
        s.add_all([
            AttemptAnswer(attempt_id=attempt.id, question_version_id=v_single.id,
                          answer={"selected_option_ids": [s_ids[0]]}, answer_version=1),
            AttemptAnswer(attempt_id=attempt.id, question_version_id=v_multi.id,
                          answer={"selected_option_ids": [m_ids[0]]}, answer_version=1),
            AttemptAnswer(attempt_id=attempt.id, question_version_id=v_num.id,
                          answer={"numerical_value": "3.145"}, answer_version=1),
        ])
        await s.flush()

        score = await scoring_service.score_attempt(s, attempt, actor_id=None)
        await s.commit()

    assert score.total_marks == 10  # 2 + 3 + 5
    assert score.awarded_marks == 7  # single(2) + numerical(5); multi all-or-nothing(0)


async def test_publish_refused_while_exam_open_then_status_follows(client, scored_env):
    """Results can't be released while students can still sit the exam."""
    inst, eid = scored_env
    admin = await _headers(client, "scadmin@example.com")
    sh = await _headers(client, "scstudent@example.com")
    await _complete_attempt(client, eid, sh)
    await client.post(f"/institutions/{inst.id}/exams/{eid}/score", headers=admin)

    # The window started in 2020, so the clock has already moved it to live.
    assert (await client.get(f"/institutions/{inst.id}/exams/{eid}", headers=admin)).json()["status"] == "live"
    early = await client.post(f"/institutions/{inst.id}/exams/{eid}/publish-results", headers=admin)
    assert early.status_code == 409
    assert "after the exam closes" in early.json()["detail"]
    # A live exam can no longer be reopened.
    assert (await client.post(f"/institutions/{inst.id}/exams/{eid}/reopen", headers=admin)).status_code == 409

    closed = await client.post(f"/institutions/{inst.id}/exams/{eid}/close", headers=admin)
    assert closed.json()["status"] == "closed"
    assert (await client.post(f"/institutions/{inst.id}/exams/{eid}/publish-results", headers=admin)).status_code == 200
    after = (await client.get(f"/institutions/{inst.id}/exams/{eid}", headers=admin)).json()
    assert after["status"] == "published" and after["results_published"] is True


async def test_close_submits_in_progress_attempts(client, scored_env):
    inst, eid = scored_env
    admin = await _headers(client, "scadmin@example.com")
    sh = await _headers(client, "scstudent@example.com")
    start = await client.post(f"/exams/{eid}/attempts/start", headers=sh)
    aid = start.json()["id"]
    await client.post(f"/institutions/{inst.id}/exams/{eid}/close", headers=admin)
    state = await client.get(f"/attempts/{aid}", headers=sh)
    assert state.json()["status"] == "submitted"
    # No new attempts after close.
    again = await client.post(f"/exams/{eid}/attempts/start", headers=sh)
    assert again.status_code in (403, 409)


async def test_exam_list_and_report_use_names(client, scored_env):
    inst, eid = scored_env
    admin = await _headers(client, "scadmin@example.com")
    sh = await _headers(client, "scstudent@example.com")
    await _complete_attempt(client, eid, sh)
    listing = await client.get(f"/institutions/{inst.id}/exams", headers=admin)
    assert listing.status_code == 200
    row = next(e for e in listing.json() if e["id"] == eid)
    assert row["title"] == "T" and row["class_group_name"] == "C"

    await client.post(f"/institutions/{inst.id}/exams/{eid}/score", headers=admin)
    report = (await client.get(f"/institutions/{inst.id}/exams/{eid}/report", headers=admin)).json()
    assert report["exam_title"] == "T"
    assert report["rows"][0]["student_name"] == "Test User"
    csv_text = (await client.get(f"/institutions/{inst.id}/exams/{eid}/report.csv", headers=admin)).text
    assert csv_text.splitlines()[0].startswith("student_name,register_number")


async def test_archive_published_exam_keeps_student_results(client, scored_env):
    """US-02: archiving hides the exam from staff lists but not the student's result."""
    inst, eid = scored_env
    admin = await _headers(client, "scadmin@example.com")
    sh = await _headers(client, "scstudent@example.com")
    aid = await _complete_attempt(client, eid, sh)
    await client.post(f"/institutions/{inst.id}/exams/{eid}/close", headers=admin)
    await client.post(f"/institutions/{inst.id}/exams/{eid}/score", headers=admin)
    await client.post(f"/institutions/{inst.id}/exams/{eid}/publish-results", headers=admin)

    res = await client.post(f"/institutions/{inst.id}/exams/{eid}/archive", headers=admin)
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "archived"
    again = await client.post(f"/institutions/{inst.id}/exams/{eid}/archive", headers=admin)
    assert again.status_code == 200 and again.json()["status"] == "archived"

    result = await client.get(f"/attempts/{aid}/result", headers=sh)
    assert result.status_code == 200
    listing = (await client.get("/student/exams", headers=sh)).json()
    assert any(e["id"] == eid and e["status"] == "archived" for e in listing)
    # Results stay frozen: no re-scoring after archive.
    assert (await client.post(
        f"/institutions/{inst.id}/exams/{eid}/score", headers=admin
    )).status_code == 409


# --- US-01: "after close" exams release results automatically -----------------

async def _set_rule(sessionmaker, eid, rule="after_close", **fields):
    async with sessionmaker() as s:
        exam = await s.get(Exam, eid)
        exam.result_release_rule = rule
        for key, value in fields.items():
            setattr(exam, key, value)
        await s.commit()


async def _history_count(sessionmaker, aid):
    from sqlalchemy import func, select

    from app.models import ScoreHistory

    async with sessionmaker() as s:
        return (await s.execute(
            select(func.count()).select_from(ScoreHistory).where(ScoreHistory.attempt_id == aid)
        )).scalar_one()


async def test_after_close_exam_publishes_when_admin_closes_it(client, scored_env, sessionmaker):
    inst, eid = scored_env
    await _set_rule(sessionmaker, eid)
    admin = await _headers(client, "scadmin@example.com")
    sh = await _headers(client, "scstudent@example.com")
    aid = await _complete_attempt(client, eid, sh)

    closed = await client.post(f"/institutions/{inst.id}/exams/{eid}/close", headers=admin)
    assert closed.status_code == 200
    assert closed.json()["status"] == "published"
    assert closed.json()["results_published"] is True

    # The student sees the result with no admin publish step.
    result = await client.get(f"/attempts/{aid}/result", headers=sh)
    assert result.status_code == 200, result.text
    assert result.json()["awarded_marks"] == 2  # Q1 right (2 marks), Q2 wrong

    async with sessionmaker() as s:
        from sqlalchemy import select

        from app.models import AuditEvent

        event = (await s.execute(
            select(AuditEvent).where(
                AuditEvent.event_type == "results.published", AuditEvent.target == str(eid)
            )
        )).scalar_one()
    assert event.actor_user_id is None
    assert event.detail == {"automatic": True, "rule": "after_close", "scored_attempts": 1}


async def test_after_close_exam_publishes_on_clock_without_staff(client, scored_env, sessionmaker):
    """Nobody on staff opens the exam: the student's own request releases it."""
    from datetime import datetime, timedelta, timezone

    inst, eid = scored_env
    await _set_rule(sessionmaker, eid)
    sh = await _headers(client, "scstudent@example.com")
    # Leave one attempt in progress, then move the window into the past.
    start = await client.post(f"/exams/{eid}/attempts/start", headers=sh)
    aid = start.json()["id"]
    q = start.json()["questions"][0]
    oid = next(o["id"] for o in q["options"] if o["text"] == "a")
    await client.put(
        f"/attempts/{aid}/answers/{q['question_version_id']}",
        json={"selected_option_ids": [oid]}, headers=sh,
    )
    past = datetime.now(timezone.utc) - timedelta(minutes=5)
    await _set_rule(sessionmaker, eid, end_at=past)
    async with sessionmaker() as s:
        attempt = await s.get(ExamAttempt, aid)
        attempt.deadline_at = past
        await s.commit()

    listing = (await client.get("/student/exams", headers=sh)).json()
    row = next(e for e in listing if e["id"] == eid)
    assert row["status"] == "published" and row["results_published"] is True

    result = await client.get(f"/attempts/{aid}/result", headers=sh)
    assert result.status_code == 200
    assert result.json()["awarded_marks"] == 2  # autosaved answer was kept and scored
    async with sessionmaker() as s:
        attempt = await s.get(ExamAttempt, aid)
        assert attempt.status == "submitted" and attempt.auto_submitted is True

    # Later reads do not re-score or re-publish.
    await client.get("/student/exams", headers=sh)
    await client.get(f"/attempts/{aid}/result", headers=sh)
    assert await _history_count(sessionmaker, aid) == 1


async def test_manual_exam_waits_for_admin_after_close(client, scored_env):
    inst, eid = scored_env
    admin = await _headers(client, "scadmin@example.com")
    sh = await _headers(client, "scstudent@example.com")
    aid = await _complete_attempt(client, eid, sh)
    closed = await client.post(f"/institutions/{inst.id}/exams/{eid}/close", headers=admin)
    assert closed.json()["status"] == "closed"
    assert closed.json()["results_published"] is False
    assert (await client.get(f"/attempts/{aid}/result", headers=sh)).status_code == 403


# --- US-09: score corrections from the results screen --------------------------

async def _published_with_attempt(client, inst, eid):
    admin = await _headers(client, "scadmin@example.com")
    sh = await _headers(client, "scstudent@example.com")
    aid = await _complete_attempt(client, eid, sh)
    await client.post(f"/institutions/{inst.id}/exams/{eid}/score", headers=admin)
    await client.post(f"/institutions/{inst.id}/exams/{eid}/close", headers=admin)
    await client.post(f"/institutions/{inst.id}/exams/{eid}/publish-results", headers=admin)
    return admin, sh, aid


async def test_correction_updates_report_flag_and_history(client, scored_env):
    inst, eid = scored_env
    admin, sh, aid = await _published_with_attempt(client, inst, eid)
    corr = await client.post(
        f"/institutions/{inst.id}/attempts/{aid}/correct",
        json={"awarded_marks": 3, "reason": "  Q2 accepted after appeal  "}, headers=admin,
    )
    assert corr.status_code == 200 and corr.json()["awarded_marks"] == 3

    row = (await client.get(f"/institutions/{inst.id}/exams/{eid}/report", headers=admin)).json()["rows"][0]
    assert row["awarded_marks"] == 3 and row["corrected"] is True and row["attempt_id"] == aid
    # The student sees the corrected score.
    assert (await client.get(f"/attempts/{aid}/result", headers=sh)).json()["awarded_marks"] == 3

    hist = (await client.get(f"/institutions/{inst.id}/attempts/{aid}/score-history", headers=admin)).json()
    last = hist["entries"][-1]
    assert last["kind"] == "correction" and last["previous_marks"] == 2 and last["awarded_marks"] == 3
    assert last["reason"] == "Q2 accepted after appeal"  # trimmed
    assert last["by_name"] == "Test User" and last["at"]
    assert hist["entries"][0]["kind"] == "automatic" and hist["entries"][0]["previous_marks"] is None
    assert hist["time_zone"]


async def test_correction_requires_a_reason(client, scored_env):
    inst, eid = scored_env
    admin, _, aid = await _published_with_attempt(client, inst, eid)
    for reason in ("", "   "):
        r = await client.post(
            f"/institutions/{inst.id}/attempts/{aid}/correct",
            json={"awarded_marks": 3, "reason": reason}, headers=admin,
        )
        assert r.status_code == 422
        assert "A reason is required" in r.text


async def test_teacher_cannot_correct_but_can_read_history_in_scope(client, scored_env, factory):
    inst, eid = scored_env
    admin, _, aid = await _published_with_attempt(client, inst, eid)
    await factory.user(email="sc_outsider_t@example.com", role=RoleName.teacher, institution=inst)
    th = await _headers(client, "sc_outsider_t@example.com")
    r = await client.post(
        f"/institutions/{inst.id}/attempts/{aid}/correct",
        json={"awarded_marks": 3, "reason": "nope"}, headers=th,
    )
    assert r.status_code == 403
    # Not assigned to this exam's class group: no history either.
    assert (await client.get(f"/institutions/{inst.id}/attempts/{aid}/score-history", headers=th)).status_code == 403


async def test_rescore_keeps_manual_corrections(client, scored_env):
    inst, eid = scored_env
    admin = await _headers(client, "scadmin@example.com")
    sh = await _headers(client, "scstudent@example.com")
    aid = await _complete_attempt(client, eid, sh)
    await client.post(f"/institutions/{inst.id}/exams/{eid}/score", headers=admin)
    await client.post(
        f"/institutions/{inst.id}/attempts/{aid}/correct",
        json={"awarded_marks": 4, "reason": "Full marks after review"}, headers=admin,
    )
    again = await client.post(f"/institutions/{inst.id}/exams/{eid}/score", headers=admin)
    assert again.json() == {"scored_attempts": 0, "kept_corrections": 1}
    row = (await client.get(f"/institutions/{inst.id}/exams/{eid}/report", headers=admin)).json()["rows"][0]
    assert row["awarded_marks"] == 4 and row["corrected"] is True


async def test_auto_release_keeps_manual_corrections(client, scored_env, sessionmaker):
    inst, eid = scored_env
    await _set_rule(sessionmaker, eid)
    admin = await _headers(client, "scadmin@example.com")
    sh = await _headers(client, "scstudent@example.com")
    aid = await _complete_attempt(client, eid, sh)
    await client.post(f"/institutions/{inst.id}/exams/{eid}/score", headers=admin)
    await client.post(
        f"/institutions/{inst.id}/attempts/{aid}/correct",
        json={"awarded_marks": 4, "reason": "Full marks after review"}, headers=admin,
    )
    closed = await client.post(f"/institutions/{inst.id}/exams/{eid}/close", headers=admin)
    assert closed.json()["results_published"] is True
    assert (await client.get(f"/attempts/{aid}/result", headers=sh)).json()["awarded_marks"] == 4

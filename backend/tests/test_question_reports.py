"""US-129: students report questions that look wrong, and faculty answer."""
from __future__ import annotations

import os
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.models import AuditEvent, Exam, GlobalAdoption, Question, QuestionReport, QuestionVersion
from app.services import question_report_service
from tests.test_exam_offerings import _exam, _student_headers
from tests.test_offerings import _headers
from tests.test_practice_tests import _body, _live, _questions, _take
from tests.test_self_practice import World, w  # noqa: F401  (fixture)

DONE = {"outcome": "nothing_wrong", "reply": "Read the question again."}


async def _report(w: World, version, h=None, **more):  # noqa: F811
    body = {"version_id": version, "reason": "unclear", "comment": "Two meanings"} | more
    return await w.client.post("/student/question-reports", json=body, headers=h or w.h)


async def _list(w, h, decided=False):  # noqa: F811
    r = await w.client.get(f"{w.c['base']}/question-reports", params={"decided": decided}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


async def _decide(w, qid, h, **body):  # noqa: F811
    return await w.client.post(f"{w.c['base']}/question-reports/{qid}", json=DONE | body, headers=h)


async def _marked(w):  # noqa: F811
    """A marked exam that two students have written: exam, attempts, headers."""
    await _questions(w.maker, w.inst, 2, w.course)
    eid = await _live(w.client, w.c, _exam(w.oid))
    second = await _student_headers(w.client, "COL1", w.rolls[1])
    return eid, [(await _take(w.client, eid, h), h) for h in (w.h, second)]


async def _publish(w, eid):  # noqa: F811
    base = f"{w.c['base']}/exams/{eid}"
    for step in ("close", "score", "publish-results"):
        r = await w.client.post(f"{base}/{step}", headers=w.c["h"])
        assert r.status_code == 200, r.text


@pytest.fixture
async def rao(w):  # noqa: F811
    return await _headers(w.client, "rao@COL1.edu")


async def test_only_after_the_results(w, rao):  # noqa: F811
    eid, ((att, h), (_, second)) = await _marked(w)
    vid = att["questions"][0]["question_version_id"]
    assert (await _report(w, vid, attempt_id=att["id"])).status_code == 403
    assert (await _list(w, rao))["questions"] == []
    await _publish(w, eid)
    result = (await w.client.get(f"/attempts/{att['id']}/result", headers=h)).json()
    assert {q["report"] for q in result["questions"]} == {None}
    assert (await _report(w, vid, second, attempt_id=att["id"])).status_code == 404  # another student's
    assert (await _report(w, vid + 999, attempt_id=att["id"])).status_code == 404
    r = await _report(w, vid, attempt_id=att["id"])
    assert r.status_code == 201 and r.json()["outcome"] is None, r.text
    r = await _report(w, vid, attempt_id=att["id"], reason="broken")
    assert r.status_code == 409 and "already reported" in r.json()["detail"]
    result = (await w.client.get(f"/attempts/{att['id']}/result", headers=h)).json()
    assert [q["report"] and q["report"]["reason"] for q in result["questions"]] == ["unclear", None]


async def test_faculty_see_it_once_without_names(w, rao):  # noqa: F811
    eid, attempts = await _marked(w)
    await _publish(w, eid)
    vid = attempts[0][0]["questions"][0]["question_version_id"]
    for (att, h), reason in zip(attempts, ("no_answer", "unclear")):
        assert (await _report(w, vid, h, attempt_id=att["id"], reason=reason, comment=reason + "!")).status_code == 201
    out = await _list(w, rao)
    assert out["waiting"] == 1
    (row,) = out["questions"]
    assert row["reports"] == 2 and row["course_code"] == "CS301" and row["can_retire"] is False
    assert row["reasons"] == [{"reason": "unclear", "count": 1}, {"reason": "no_answer", "count": 1}]
    assert sorted(row["comments"]) == ["no_answer!", "unclear!"]
    assert [o["text"] for o in row["question"]["options"] if o["is_correct"]] == ["a"]
    assert "user_id" not in str(out) and "Student " not in str(out)
    # Not their course, and never students.
    iyer = await _headers(w.client, "iyer@COL1.edu")
    assert (await _list(w, iyer))["questions"] == []
    assert (await _decide(w, row["question_id"], iyer)).status_code == 404
    assert (await w.client.get(f"{w.c['base']}/question-reports", headers=w.h)).status_code == 403
    async with w.maker() as s:  # the audit log must not name the student
        assert not [e for e in await s.scalars(select(AuditEvent.event_type)) if "report" in e]

    r = await _decide(w, row["question_id"], rao, reply=" ")
    assert r.status_code == 422
    r = await _decide(w, row["question_id"], rao)
    assert r.json() == {"answered": 2}
    assert (await _decide(w, row["question_id"], rao)).status_code == 409
    assert (await _list(w, rao))["waiting"] == 0
    (done,) = (await _list(w, rao, True))["questions"]
    assert (done["outcome"], done["reply"], done["reports"]) == ("nothing_wrong", DONE["reply"], 2)
    for att, h in attempts:
        result = (await w.client.get(f"/attempts/{att['id']}/result", headers=h)).json()
        report = next(q["report"] for q in result["questions"] if q["version_id"] == vid)
        assert report["reply"] == DONE["reply"] and report["decided_at"]
        assert not any(k in q for q in result["questions"] for k in ("correct_answer", "explanation"))
    async with w.maker() as s:
        event = await s.scalar(select(AuditEvent).where(AuditEvent.event_type == "question.reports_answered"))
    assert event.detail == {"outcome": "nothing_wrong", "reports": 2}


async def test_from_my_own_practice(w, rao):  # noqa: F811
    await _questions(w.maker, w.inst, 5, w.course, practice=5)
    state = (await w.start()).json()
    sid, question = state["id"], state["question"]
    async with w.maker() as s:
        vid = await s.scalar(select(QuestionVersion.id).where(QuestionVersion.text == question["text"]))
    assert (await _report(w, vid, practice_id=sid)).status_code == 403  # not answered yet
    checked = (await w.answer(sid, question)).json()["checked"]
    assert checked["report"] is None and checked["version_id"] == vid
    assert (await _report(w, vid, practice_id=sid)).status_code == 201
    second = await _student_headers(w.client, "COL1", w.rolls[1])
    assert (await _report(w, vid, second, practice_id=sid)).status_code == 404
    assert (await _list(w, rao))["waiting"] == 1
    for bad in ({}, {"practice_id": sid, "attempt_id": 1}, {"practice_id": sid, "reason": "marks"}):
        assert (await _report(w, vid, **bad)).status_code == 422


async def test_a_practice_test_and_the_daily_limit(w, monkeypatch):  # noqa: F811
    await _questions(w.maker, w.inst, 2, w.course, practice=2)
    eid = await _live(w.client, w.c, _body(w.oid))
    att = await _take(w.client, eid, w.h, submit=False)
    first, other = [q["question_version_id"] for q in att["questions"]]
    assert (await _report(w, first, attempt_id=att["id"])).status_code == 403
    await w.client.post(f"/attempts/{att['id']}/submit", headers=w.h)
    r = await _report(w, first, attempt_id=att["id"], reason="other", comment=None)
    assert r.status_code == 422 and "Say what is wrong" in r.json()["detail"]
    assert (await _report(w, first, attempt_id=att["id"], comment=None)).status_code == 201
    monkeypatch.setattr(question_report_service, "DAILY_LIMIT", 1)
    assert (await _report(w, other, attempt_id=att["id"])).status_code == 429


async def _reported(w):  # noqa: F811
    await _questions(w.maker, w.inst, 1, w.course, practice=1)
    state = (await w.start()).json()
    checked = (await w.answer(state["id"], state["question"])).json()["checked"]
    assert (await _report(w, checked["version_id"], practice_id=state["id"])).status_code == 201
    async with w.maker() as s:
        return await s.scalar(select(QuestionVersion.question_id).where(QuestionVersion.id == checked["version_id"]))


async def test_corrected_needs_a_new_version(w, rao):  # noqa: F811
    qid = await _reported(w)
    r = await _decide(w, qid, rao, outcome="corrected")
    assert r.status_code == 409 and "Edit the question first" in r.json()["detail"]
    r = await w.client.post(f"{w.c['base']}/questions/{qid}/versions", headers=rao, json={
        "type": "single_mcq", "text": "Better", "course_id": w.course, "difficulty": "easy", "marks": 2,
        "options": [{"text": "a", "is_correct": True}, {"text": "b", "is_correct": False}]})
    assert r.status_code == 201, r.text
    (row,) = (await _list(w, rao))["questions"]
    assert row["new_version"] == {"version_no": 2, "status": "draft"} and row["question"]["version_no"] == 1
    assert (await _decide(w, qid, rao, outcome="corrected")).status_code == 200
    await _questions(w.maker, w.inst, 1, w.course)
    found = await w.client.post(f"{w.c['base']}/questions/search", json={"question_id": qid}, headers=rao)
    assert [q["version_no"] for q in found.json()] == [1, 2]


async def test_only_an_admin_retires(w, rao):  # noqa: F811
    qid = await _reported(w)
    assert (await _decide(w, qid, rao, outcome="retired")).status_code == 403
    assert (await _list(w, w.c["h"]))["questions"][0]["can_retire"] is True
    assert (await _decide(w, qid, w.c["h"], outcome="retired")).status_code == 200
    async with w.maker() as s:
        assert (await s.get(Question, qid)).withdrawn is True


async def test_a_shared_library_question_is_no_longer_used(w, rao):  # noqa: F811
    qid = await _reported(w)
    async with w.maker() as s:
        q = await s.get(Question, qid)
        q.institution_id, q.is_global = None, True
        vid = await s.scalar(select(QuestionVersion.id).where(QuestionVersion.question_id == qid))
        s.add(GlobalAdoption(institution_id=w.inst, question_version_id=vid, course_id=w.course))
        await s.commit()
    (row,) = (await _list(w, rao))["questions"]
    assert row["shared"] and row["can_retire"]
    assert (await _decide(w, qid, rao, outcome="corrected")).status_code == 409
    assert (await _decide(w, qid, rao, outcome="retired")).status_code == 200
    async with w.maker() as s:
        assert await s.scalar(select(func.count(GlobalAdoption.id))) == 0
        assert (await s.get(Question, qid)).withdrawn is False


async def test_reports_go_after_a_while(w):  # noqa: F811
    await _reported(w)
    async with w.maker() as s:
        assert await s.scalar(select(func.count(Exam.id))) == 0
    await question_report_service.sweep(w.maker, datetime.now(timezone.utc))
    async with w.maker() as s:
        assert await s.scalar(select(func.count(QuestionReport.id))) == 1
    await question_report_service.sweep(w.maker, datetime(2099, 1, 1, tzinfo=timezone.utc))
    async with w.maker() as s:
        assert await s.scalar(select(func.count(QuestionReport.id))) == 0


@pytest.mark.skipif(not os.getenv("PG_TEST_DATABASE_URL"), reason="needs PostgreSQL")
async def test_queries_on_postgres():
    engine = create_async_engine(os.environ["PG_TEST_DATABASE_URL"])
    try:
        async with async_sessionmaker(engine)() as s:
            for roles in ([], ["institution_admin"]):
                me = SimpleNamespace(id=0, roles=roles, is_super_admin=False, hod_department_ids=[0])
                for decided in (False, True):
                    out = await question_report_service.list_reports(s, me, 0, decided=decided)
                    assert out == {"waiting": 0, "questions": []}
            assert await question_report_service.with_reports(s, 0, 0, [{"version_id": 0}]) == [
                {"version_id": 0, "report": None}]
    finally:
        await engine.dispose()

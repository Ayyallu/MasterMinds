"""Fixes of the complete code review (2026-12-31)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from pypdf.errors import LimitReachedError
from sqlalchemy import event, select

from app.models import AttemptScore, AuditEvent, Exam, ExamAttempt, RoleName
from app.services.auth_service import AuthError
from app.services.syllabus_service import sections_from_pdf
from tests.test_descriptive_questions import _approved_descriptive, _mark, _sit, env  # noqa: F401
from tests.test_scoring import _headers


@pytest.fixture
def queries(engine):
    """Counts the SQL statements sent to the database."""
    seen: list[str] = []

    def note(_conn, _cur, statement, *_):
        seen.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", note)
    yield seen
    event.remove(engine.sync_engine, "before_cursor_execute", note)


async def _mark_all(client, env, *attempts):
    for aid in attempts:
        assert (await _mark(client, env, aid, env["short"], 3)).status_code == 200
        assert (await _mark(client, env, aid, env["essay"], 6)).status_code == 200


async def test_publishing_scores_what_nobody_scored(client, env, sessionmaker):
    a, sa = await _sit(client, env, "dqa@example.com")
    b, sb = await _sit(client, env, "dqb@example.com", short_text="", essay_text="")
    url = f"{env['base']}/exams/{env['eid']}"
    assert (await client.post(f"{url}/close", headers=env["admin"])).status_code == 200
    await _mark_all(client, env, a)  # marking scores this one; nobody presses Score
    async with sessionmaker() as s:
        assert set(await s.scalars(select(AttemptScore.attempt_id))) == {a}

    assert (await client.post(f"{url}/publish-results", headers=env["admin"])).status_code == 200
    for aid, headers, marks in ((a, sa, 11), (b, sb, 2)):
        r = await client.get(f"/attempts/{aid}/result", headers=headers)
        assert r.status_code == 200 and r.json()["awarded_marks"] == marks, r.text
    async with sessionmaker() as s:
        ev = await s.scalar(select(AuditEvent).where(AuditEvent.event_type == "results.published"))
        assert ev.detail["scored_attempts"] == 1


async def test_publishing_keeps_scores_and_corrections(client, env):
    a, sa = await _sit(client, env, "dqa@example.com", short_text="", essay_text="")
    url = f"{env['base']}/exams/{env['eid']}"
    await client.post(f"{url}/close", headers=env["admin"])
    await client.post(f"{url}/score", headers=env["admin"])
    r = await client.post(f"{env['base']}/attempts/{a}/correct", headers=env["admin"],
                          json={"awarded_marks": 1, "reason": "Question withdrawn"})
    assert r.status_code == 200, r.text
    assert (await client.post(f"{url}/publish-results", headers=env["admin"])).status_code == 200
    assert (await client.get(f"/attempts/{a}/result", headers=sa)).json()["awarded_marks"] == 1


async def test_faculty_cannot_take_over_a_college_wide_draft(client, env, sessionmaker):
    base = env["base"]
    wide = {"title": "Whole college", "duration_minutes": 30, "distribution": [{"type": "essay", "count": 1}]}
    r = await client.post(f"{base}/exams", json=wide, headers=env["admin"])
    assert r.status_code == 201, r.text
    async with sessionmaker() as s:
        group = (await s.get(Exam, env["eid"])).class_group_id
    faculty = await _headers(client, "dqfac@example.com")
    mine = {**wide, "title": "Taken", "class_group_id": group}
    url = f"{base}/exams/{r.json()['id']}"
    assert (await client.put(url, json=mine, headers=faculty)).status_code == 404
    assert (await client.get(url, headers=env["admin"])).json()["title"] == "Whole college"
    assert (await client.put(url, json=mine, headers=env["admin"])).status_code == 200


async def test_start_is_not_offered_after_late_entry_closed(client, env, sessionmaker):
    sh = await _headers(client, "dqa@example.com")

    async def row():
        return next(e for e in (await client.get("/student/exams", headers=sh)).json() if e["id"] == env["eid"])

    async with sessionmaker() as s:
        exam = await s.get(Exam, env["eid"])
        exam.start_at = datetime.now(timezone.utc) - timedelta(minutes=20)
        exam.late_entry_minutes = 30
        await s.commit()
    assert (await row())["can_start"] is True and (await row())["entry_closed"] is False
    async with sessionmaker() as s:
        (await s.get(Exam, env["eid"])).late_entry_minutes = 10
        await s.commit()
    assert (await row())["can_start"] is False and (await row())["entry_closed"] is True
    assert (await client.post(f"/exams/{env['eid']}/attempts/start", headers=sh)).status_code == 409


async def test_exam_list_and_paper_need_few_queries(client, env, factory, sessionmaker, queries):
    """The number of queries must not grow with the exams or the questions."""
    sh = await _headers(client, "dqa@example.com")

    async def count(call):
        queries.clear()
        r = await call()
        assert r.status_code == 200, r.text
        return len(queries), r.json()

    few, rows = await count(lambda: client.get("/student/exams", headers=sh))
    assert len(rows) == 1
    other = await factory.institution("DQ2")
    await factory.user(email="dqz@example.com", role=RoleName.student, institution=other)
    async with sessionmaker() as s:
        exam = await s.get(Exam, env["eid"])
        same = {c.name: getattr(exam, c.name) for c in Exam.__table__.columns if c.name != "id"}
        s.add_all([Exam(**{**same, "title": f"Copy {i}"}) for i in range(8)])
        s.add_all([Exam(**{**same, "title": "Not theirs", "institution_id": other.id}) for _ in range(3)])
        await s.commit()
    many, rows = await count(lambda: client.get("/student/exams", headers=sh))
    assert len(rows) == 9 and many <= few

    # Three questions, two of them without options: versions and options once each.
    paper, _ = await count(lambda: client.post(f"/exams/{env['eid']}/attempts/start", headers=sh))
    assert sum("FROM question_versions" in q for q in queries) <= 2  # snapshot and output
    assert sum("FROM question_options" in q for q in queries) <= 2


async def test_scoring_many_attempts_loads_the_questions_once(client, env, queries, sessionmaker):
    a, _ = await _sit(client, env, "dqa@example.com", short_text="", essay_text="")
    b, _ = await _sit(client, env, "dqb@example.com", short_text="", essay_text="")
    url = f"{env['base']}/exams/{env['eid']}"
    await client.post(f"{url}/close", headers=env["admin"])
    queries.clear()
    r = await client.post(f"{url}/score", headers=env["admin"])
    assert r.json()["scored_attempts"] == 2
    assert sum("FROM question_options" in q for q in queries) == 1
    async with sessionmaker() as s:
        assert set(await s.scalars(select(AttemptScore.awarded_marks))) == {2}
        assert len((await s.scalars(select(ExamAttempt.id))).all()) == 2


@pytest.mark.parametrize("problem", [LimitReachedError("too large"), RecursionError(), OverflowError()])
def test_a_damaged_pdf_is_refused_with_a_message(monkeypatch, problem):
    def broken(*_args, **_kwargs):
        raise problem

    monkeypatch.setattr("pypdf.PdfReader", broken)
    with pytest.raises(AuthError) as refused:
        sections_from_pdf(b"%PDF-1.7 damaged")
    assert refused.value.status_code == 400

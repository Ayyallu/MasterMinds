"""US-132: practice questions stay in practice. US-133: practice is easy or medium."""
from __future__ import annotations

import asyncio
import os

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.models import AuditEvent, Exam, Question, QuestionVersion
from app.services import question_service
from tests.test_practice_tests import _body, _live, _questions, _setup, _take
from tests.test_self_practice import World
from tests.test_exam_offerings import _student_headers
from tests.test_question_import import _single, _xlsx

QUESTION = {"type": "true_false", "text": "A semaphore is a counter.",
            "options": [{"text": "True", "is_correct": True}, {"text": "False"}]}


@pytest.fixture
async def w(client, factory, sessionmaker):
    world = World(client, sessionmaker, *(await _setup(client, factory, sessionmaker)))
    world.h = await _student_headers(client, "COL1", world.rolls[0])
    return world


async def _tag(w, qid, allowed):
    return await w.client.put(f"{w.c['base']}/questions/{qid}/practice", json={"allowed": allowed}, headers=w.c["h"])


async def _flags(w):
    async with w.maker() as s:
        return dict((await s.execute(select(Question.id, Question.allowed_in_practice))).all())


def _marked(w, **extra):
    return {**_body(w.oid), "exam_type": "CIA-1", "weightage": 20, "distribution": [], **extra}


async def test_a_draft_that_already_holds_one_is_not_approved(w):
    ids = await _questions(w.maker, w.inst, 2, w.course)
    base, h = f"{w.c['base']}/exams", w.c["h"]
    eid = (await w.client.post(base, json=_marked(w, chosen_question_ids=ids), headers=h)).json()["id"]
    assert (await _tag(w, ids[0], True)).status_code == 200  # a draft does not hold it back
    preview = (await w.client.get(f"{base}/{eid}/preview", headers=h)).json()
    assert [q["text"] for q in preview if q.get("unavailable")] == ["Q0"]
    async with w.maker() as s:  # as an exam that waited already when this rule came
        await s.execute(update(Exam).where(Exam.id == eid).values(status="awaiting_approval"))
        await s.commit()
    r = await w.client.post(f"{base}/{eid}/approve", headers=h)
    assert r.status_code == 422 and "Q0" in r.json()["detail"] and "kept for practice" in r.json()["detail"]
    assert "Q1" not in r.json()["detail"]
    r = await w.client.post(f"{base}/question-choices", json={"course_offering_id": w.oid}, headers=h)
    assert [q["text"] for q in r.json()["questions"]] == ["Q1"]


async def test_the_tag_stays_once_a_student_has_had_the_question(w):
    ids = await _questions(w.maker, w.inst, 1, w.course, practice=1)
    for allowed in (False, True):
        assert (await _tag(w, ids[0], allowed)).status_code == 200
    assert (await w.start()).status_code == 200
    r = await _tag(w, ids[0], False)
    assert r.status_code == 409 and "already seen" in r.json()["detail"]
    assert (await _flags(w))[ids[0]] is True


async def test_the_tag_stays_with_a_practice_test(client, w):
    ids = await _questions(w.maker, w.inst, 3, w.course, practice=2)
    eid = await _live(client, w.c, _body(w.oid))
    r = await _tag(w, ids[0], False)
    assert r.status_code == 409 and "in a practice test" in r.json()["detail"]
    await _take(client, eid, w.h, submit=False)
    r = await _tag(w, ids[0], False)
    assert r.status_code == 409 and "already seen" in r.json()["detail"]
    assert (await _tag(w, ids[2], True)).status_code == 200


async def test_a_question_of_an_exam_comes_to_practice_only_after_the_results(client, w):

    ids = await _questions(w.maker, w.inst, 2, w.course)
    eid = await _live(client, w.c, _marked(w, distribution=[{"type": "single_mcq", "count": 2}]))
    r = await _tag(w, ids[0], True)
    assert r.status_code == 409 and "results are not published" in r.json()["detail"]
    await w.set(Exam, Exam.id == eid, status="published", results_published=True)
    assert (await _tag(w, ids[0], True)).status_code == 200


async def test_hard_and_written_questions_are_never_for_practice(client, w):
    ids = await _questions(w.maker, w.inst, 2, w.course, practice=1)
    await w.set(QuestionVersion, QuestionVersion.question_id == ids[1], difficulty="hard")
    r = await _tag(w, ids[1], True)
    assert r.status_code == 409 and r.json()["detail"] == "Practice uses only easy and medium questions"

    url, h = f"{w.c['base']}/questions", w.c["h"]
    r = await client.post(url, json={**QUESTION, "for_practice": True}, headers=h)
    assert r.status_code == 201 and (await _flags(w))[r.json()["question_id"]] is True
    assert (await client.post(url, json={**QUESTION, "for_practice": True, "difficulty": "hard"}, headers=h)).status_code == 422
    essay = {"type": "essay", "text": "Explain."}
    assert (await client.post(url, json={**essay, "for_practice": True}, headers=h)).status_code == 422
    # Nor by an edit of a practice question.
    for change in ({"difficulty": "hard"}, essay | {"options": []}):
        r = await client.post(f"{url}/{ids[0]}/versions", json={**QUESTION, **change}, headers=h)
        assert r.status_code == 409, r.text
    # One that was tagged before this rule is not practised any more, and not in a marked exam either.
    await w.set(QuestionVersion, QuestionVersion.question_id == ids[0], difficulty="hard")
    assert (await w.start()).status_code == 409
    r = await client.post(f"{w.c['base']}/exams", json=_marked(w, chosen_question_ids=[ids[0]]), headers=h)
    assert r.status_code == 422
    r = await client.post(f"{w.c['base']}/exams", headers=h, json=_body(
        w.oid, distribution=[{"count": 1, "difficulty": "hard"}]))
    assert r.status_code == 422 and "easy and medium" in r.text


async def test_import_for_practice(client, w):
    async def send(commit):
        return (await client.post(
            f"{w.c['base']}/questions/import", headers=w.c["h"],
            files={"file": ("p.xlsx", _xlsx(_single(), _single("Hard one?", difficulty="Hard")))},
            data={"course_id": str(w.course), "commit": str(commit).lower(), "for_practice": "true"})).json()

    report = await send(False)
    assert report["ready"] == 1 and report["rejected"][0]["reason"] == "Practice uses only easy and medium questions"
    await send(True)
    assert list((await _flags(w)).values()) == [True]
    async with w.maker() as s:
        assert (await s.scalar(select(AuditEvent).where(AuditEvent.event_type == "questions.imported"))
                ).detail["for_practice"] is True


async def test_ai_questions_for_practice(client, w):
    url, h = f"{w.c['base']}/ai/generate", w.c["h"]
    ask = {"question_type": "single_mcq", "count": 3, "course_id": w.course, "for_practice": True}
    for bad in ({"difficulty": "hard"}, {"difficulty_split": {"easy": 50, "medium": 40, "hard": 10}}):
        r = await client.post(url, json={**ask, **bad}, headers=h)
        assert r.status_code == 422 and "easy and medium" in r.text
    # A split without hard questions decides, whatever the single level says.
    r = await client.post(url, headers=h, json={
        **ask, "difficulty": "hard", "difficulty_split": {"easy": 50, "medium": 50, "hard": 0}})
    assert r.status_code == 202, r.text
    job = (await client.get(f"{w.c['base']}/ai/jobs/{r.json()['id']}", headers=h)).json()
    assert job["for_practice"] is True and job["stored_count"] == 3
    async with w.maker() as s:
        rows = (await s.execute(select(Question.allowed_in_practice, QuestionVersion.status, QuestionVersion.difficulty)
                                .join(QuestionVersion, QuestionVersion.question_id == Question.id))).all()
    assert {r[:2] for r in rows} == {(True, "in_review")} and "hard" not in {r[2] for r in rows}
    # Reviewed first, as every AI question.
    assert (await w.start()).status_code == 409


async def test_a_hard_reply_of_the_ai_is_left_out(client, w, monkeypatch):
    from app.ai.mock import MockProvider

    real = MockProvider.generate

    async def generate(self, spec):
        result = await real(self, spec)
        result.candidates[0]["difficulty"] = "hard"
        return result

    monkeypatch.setattr(MockProvider, "generate", generate)
    r = await client.post(f"{w.c['base']}/ai/generate", headers=w.c["h"], json={
        "question_type": "single_mcq", "count": 3, "course_id": w.course, "difficulty": "easy", "for_practice": True})
    job = (await client.get(f"{w.c['base']}/ai/jobs/{r.json()['id']}", headers=w.c["h"])).json()
    assert (job["stored_count"], job["rejected_count"]) == (2, 1)


@pytest.mark.skipif(not os.getenv("PG_TEST_DATABASE_URL"), reason="needs PostgreSQL")
async def test_students_who_start_together_on_postgres():
    """The same questions in another order: no deadlock, and all are marked."""
    engine = create_async_engine(os.environ["PG_TEST_DATABASE_URL"])
    maker = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with maker() as s:
            questions = [Question(is_global=False, allowed_in_practice=True) for _ in range(20)]
            s.add_all(questions)
            await s.flush()
            versions = [QuestionVersion(question_id=q.id, version_no=1, type="true_false", text="T", difficulty="easy",
                                        marks=1, status="approved") for q in questions]
            s.add_all(versions)
            await s.commit()
        ids, vids = [q.id for q in questions], [v.id for v in versions]

        async def start(order):
            async with maker() as s:
                await question_service.mark_shown(s, order)
                await asyncio.sleep(0.02)
                await s.commit()

        await asyncio.wait_for(asyncio.gather(*(start(vids[i:] + vids[:i]) for i in range(8))), 20)
        async with maker() as s:
            assert set(await s.scalars(select(Question.practice_shown).where(Question.id.in_(ids)))) == {True}
            await s.execute(delete(Question).where(Question.id.in_(ids)))
            await s.commit()
    finally:
        await engine.dispose()

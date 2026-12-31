"""US-124 and US-125: practising by oneself, and trying mistakes again."""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.models import (
    CourseRegistration, Exam, ExamQuestion, PracticeItem, PracticeMistake, PracticeSession, Question,
    QuestionOption, QuestionVersion,
)
from app.services import practice_service
from tests.test_exam_offerings import _student_headers
from tests.test_offerings import _headers
from tests.test_practice_tests import _body, _live, _questions, _setup, _take

KEYS = ("is_correct", "correct_answer", "explanation", "tolerance", "Why ")


class World:
    def __init__(self, client, sessionmaker, c, oid, rolls):
        self.client, self.maker, self.c, self.oid, self.rolls = client, sessionmaker, c, oid, rolls
        self.inst, self.course, self.n = c["inst"].id, c["cs301"], 0

    async def overview(self, h=None):
        r = await self.client.get("/student/practice", params={"institution_id": self.inst}, headers=h or self.h)
        assert r.status_code == 200, r.text
        return r.json()

    async def start(self, count=5, h=None, **more):
        self.n += 1
        return await self.client.post("/student/practice/sessions", headers=h or self.h, json={
            "institution_id": self.inst, "course_id": self.course, "client_id": f"client-{self.n:04d}",
            "count": count, **more})

    async def read(self, sid, h=None):
        return await self.client.get(f"/student/practice/sessions/{sid}", headers=h or self.h)

    async def answer(self, sid, question, want="a", h=None):
        body = {"numerical_value": want} if question["type"] == "numerical" else {
            "selected_option_ids": [o["id"] for o in question["options"] if o["text"] == want]}
        return await self.client.post(f"/student/practice/sessions/{sid}/answers", headers=h or self.h,
                                      json={"item_id": question["item_id"], **body})

    async def run(self, want="a", **more):
        """A whole practice with the same answer to every question: the texts asked."""
        state = (await self.start(**more)).json()
        sid, texts = state["id"], []
        while state["question"]:
            texts.append(state["question"]["text"])
            r = await self.answer(sid, state["question"], want)
            assert r.status_code == 200, r.text
            state = r.json()
        return texts

    async def mistakes(self):
        r = await self.client.get("/student/practice/mistakes", headers=self.h,
                                  params={"institution_id": self.inst, "course_id": self.course})
        assert r.status_code == 200, r.text
        return r.json()["questions"]

    async def set(self, model, where, **values):
        async with self.maker() as s:
            await s.execute(update(model).where(where).values(**values))
            await s.commit()


@pytest.fixture
async def w(client, factory, sessionmaker):
    world = World(client, sessionmaker, *(await _setup(client, factory, sessionmaker)))
    world.h = await _student_headers(client, "COL1", world.rolls[0])
    return world


@pytest.fixture
def day(monkeypatch):
    """Moves the clock of the practice."""
    now = {"at": datetime.now(timezone.utc)}
    monkeypatch.setattr(practice_service, "_now", lambda: now["at"])

    def later(days):
        now["at"] += timedelta(days=days)
    return later


async def test_a_whole_practice_shows_each_key_only_after_the_answer(w):
    await _questions(w.maker, w.inst, 7, w.course, practice=6)
    r = await w.start(count=5)
    assert r.status_code == 200 and not any(k in r.text for k in KEYS)
    state = r.json()
    assert (state["total"], state["answered"], state["finished"], state["questions"]) == (5, 0, False, [])
    sid = state["id"]
    for n, want in enumerate("ababa", 1):
        question = state["question"]
        assert question["number"] == n
        seen = (await w.read(sid)).text
        assert not any(k in seen for k in KEYS)
        state = (await w.answer(sid, question, want)).json()
        done = state["checked"]
        assert done["correct"] is (want == "a") and done["explanation"].startswith("Why Q")
        assert [o["text"] for o in done["options"] if o["is_correct"]] == ["a"]
        assert [o["text"] for o in done["options"] if o["selected"]] == [want]
        assert not any(k in str(state["question"]) for k in KEYS)
        # Final: another answer changes nothing, and sending it again is harmless.
        again = (await w.answer(sid, question, "b" if want == "a" else "a")).json()
        assert again == state
    assert (state["finished"], state["right"], state["question"]) == (True, 3, None)
    review = (await w.read(sid)).json()["questions"]
    assert [q["correct"] for q in review] == [True, False, True, False, True]


async def test_go_on_later_and_the_same_request_twice(w):
    await _questions(w.maker, w.inst, 8, w.course, practice=8)
    state = (await w.start(client_id="the-same-one")).json()
    assert (await w.start(client_id="the-same-one")).json() == state
    first = state["question"]
    await w.answer(state["id"], first)
    other_device = await _student_headers(w.client, "COL1", w.rolls[0])
    state = (await w.read(state["id"], other_device)).json()
    assert state["answered"] == 1 and state["question"]["number"] == 2 and state["question"]["text"] != first["text"]
    (listed,) = (await w.overview())["sessions"]
    assert (listed["answered"], listed["total"], listed["right"], listed["finished"]) == (1, 5, 1, False)
    # A new practice of the course ends the old one, with what was answered.
    await w.start()
    listed = (await w.overview())["sessions"]
    assert [(p["finished"], p["total"]) for p in listed] == [(False, 5), (True, 1)]


async def test_unseen_questions_come_first_and_fewer_than_asked(w):
    await _questions(w.maker, w.inst, 8, w.course, practice=8)
    first = await w.run(count=5)
    second = await w.run(count=5)
    assert len(set(first) | set(second)) == 8
    state = (await w.start(count=20)).json()
    assert state["total"] == 8
    for count in (4, 21):
        assert (await w.start(count=count)).status_code == 422


async def test_only_fitting_questions(w):
    ids = await _questions(w.maker, w.inst, 7, w.course, practice=6)
    async with w.maker() as s:
        rows = {v.question_id: v for v in (await s.scalars(
            select(QuestionVersion).where(QuestionVersion.question_id.in_(ids)))).all()}
        for i in ids[:3]:
            rows[i].topics_key = ",paging,memory,"
        rows[ids[3]].status = "in_review"
        rows[ids[4]].course_id = w.c["cs351"]
        (await s.get(Question, ids[5])).withdrawn = True
        await s.commit()
    course = next(x for x in (await w.overview())["courses"] if x["id"] == w.course)
    assert course["available"] == 3 and {t["name"]: t["count"] for t in course["topics"]} == {"paging": 3, "memory": 3}
    assert set(await w.run(topic=" Paging ")) == {"Q0", "Q1", "Q2"}
    r = await w.start(topic="threads")
    assert r.status_code == 409 and r.json()["detail"] == "No practice question fits this choice"
    # Not a course of this student.
    assert (await w.start(course_id=w.c["cs351"])).status_code == 404


async def test_a_question_of_a_coming_exam_cannot_be_practised(w):
    ids = await _questions(w.maker, w.inst, 3, w.course, practice=3)
    state = (await w.start()).json()
    asked = state["question"]
    async with w.maker() as s:
        exam = Exam(institution_id=w.inst, title="CIA", course_offering_id=w.oid, exam_type="CIA-1", status="approved")
        s.add(exam)
        await s.flush()
        number = int(asked["text"][1:])
        vid = await s.scalar(select(QuestionVersion.id).where(QuestionVersion.question_id == ids[number]))
        s.add(ExamQuestion(exam_id=exam.id, question_version_id=vid, order_index=0))
        await s.commit()
        eid = exam.id
    r = await w.answer(state["id"], asked)
    assert r.status_code == 409 and not any(k in r.text for k in KEYS)
    after = (await w.read(state["id"])).json()
    assert after["total"] == 2 and after["question"]["text"] != asked["text"]
    await w.set(Exam, Exam.id == eid, status="published")
    assert (await w.overview())["courses"][0]["available"] == 3


async def test_an_open_exam_closes_new_and_old_practice(w):
    await _questions(w.maker, w.inst, 6, w.course, practice=6)
    old = (await w.start()).json()
    await w.answer(old["id"], old["question"], "b")
    question = (await w.read(old["id"])).json()["question"]
    end = datetime.now(timezone.utc) + timedelta(hours=1)
    async with w.maker() as s:
        exam = Exam(institution_id=w.inst, title="CIA", course_offering_id=w.oid, exam_type="CIA-1", status="live",
                    start_at=end - timedelta(hours=2), end_at=end)
        s.add(exam)
        await s.commit()
        eid = exam.id
    mistakes = w.client.get("/student/practice/mistakes", headers=w.h,
                            params={"institution_id": w.inst, "course_id": w.course})
    for call in (w.start(), w.read(old["id"]), w.answer(old["id"], question), mistakes):
        r = await call
        assert r.status_code == 409 and r.json()["locked"] is True, r.text
        assert datetime.fromisoformat(r.json()["locked_until"].replace("Z", "+00:00")) == end
        assert question["text"] not in r.text and not any(k in r.text for k in KEYS)
    course = (await w.overview())["courses"][0]
    assert course["locked"] is True and course["locked_until"]
    await w.set(Exam, Exam.id == eid, status="closed")
    assert (await w.answer(old["id"], question)).status_code == 200


async def test_answers_are_checked_and_limited(w, monkeypatch):
    await _questions(w.maker, w.inst, 1, w.course, practice=1, numerical=True)
    state = (await w.start()).json()
    sid, q = state["id"], state["question"]
    for value, status in (("", 422), ("abc", 400)):
        assert (await w.answer(sid, q, value)).status_code == status
    r = (await w.answer(sid, q, "3.15")).json()["checked"]
    assert (r["correct"], r["your_answer"], r["correct_answer"], r["tolerance"]) == (True, "3.15", "3.14", "0.01")

    await _questions(w.maker, w.inst, 3, w.course, practice=3)
    monkeypatch.setattr(practice_service, "DAILY_LIMIT", 2)
    state = (await w.start()).json()
    choice = state["question"]
    if choice["type"] != "numerical":
        r = await w.client.post(f"/student/practice/sessions/{state['id']}/answers", headers=w.h,
                                json={"item_id": choice["item_id"], "selected_option_ids": [999999]})
        assert r.status_code == 400
    state = (await w.answer(state["id"], choice, "a" if choice["type"] != "numerical" else "1")).json()
    r = await w.answer(sid, q, "3.15")
    assert r.status_code == 200  # already checked
    r = await w.start()
    assert r.status_code == 429 and "Go on tomorrow" in r.json()["detail"]
    assert (await w.overview())["left_today"] == 0


async def test_only_the_students_own_and_no_staff(w, factory):
    await _questions(w.maker, w.inst, 5, w.course, practice=5)
    state = (await w.start()).json()
    classmate = await _student_headers(w.client, "COL1", w.rolls[1])
    assert (await w.read(state["id"], classmate)).status_code == 404
    assert (await w.answer(state["id"], state["question"], h=classmate)).status_code == 404
    for h in (w.c["h"], await _headers(w.client, "rao@COL1.edu")):
        assert (await w.client.get("/student/practice", params={"institution_id": w.inst}, headers=h)).status_code == 403
        assert (await w.start(h=h)).status_code == 403
        assert (await w.read(state["id"], h)).status_code == 404
    # An item of another practice.
    other = (await w.start(h=classmate)).json()
    assert (await w.answer(state["id"], other["question"])).status_code == 404


async def test_mistakes_leave_after_two_days_right(w, day):
    await _questions(w.maker, w.inst, 6, w.course, practice=6)
    wrong = await w.run("b")
    assert sorted(q["text"] for q in await w.mistakes()) == sorted(wrong)
    assert (await w.overview())["courses"][0]["mistakes"] == 5
    order = [q["text"] for q in await w.mistakes()]
    for _ in range(2):  # twice on the same day is not enough
        assert await w.run(mistakes=True) == order
    assert all(q["right_once"] for q in await w.mistakes()) and len(await w.mistakes()) == 5
    day(1)
    state = (await w.start(mistakes=True)).json()
    assert state["mistakes"] is True and state["question"]["text"] == order[0]
    state = (await w.answer(state["id"], state["question"])).json()
    await w.answer(state["id"] if "id" in state else (await w.overview())["sessions"][0]["id"], state["question"], "b")
    left = await w.mistakes()
    assert [q["text"] for q in left] == order[1:]
    assert left[0]["right_once"] is False  # wrong again: from the start


async def test_mistakes_of_a_practice_test_but_never_of_a_marked_exam(w):
    await _questions(w.maker, w.inst, 2, w.course, practice=2)
    await _questions(w.maker, w.inst, 2, w.course)
    marked = await _live(w.client, w.c, {**_body(w.oid), "exam_type": "Quiz", "weightage": 5, "title": "Quiz",
                                         "result_release_rule": "after_close"})
    await _take(w.client, marked, w.h)
    assert (await w.client.post(f"{w.c['base']}/exams/{marked}/close", headers=w.c["h"])).status_code == 200
    async with w.maker() as s:
        assert await s.scalar(select(func.count()).select_from(PracticeMistake)) == 0
    test = await _live(w.client, w.c, _body(w.oid))
    await _take(w.client, test, w.h)  # the first right, the second wrong
    assert (await w.client.post(f"{w.c['base']}/exams/{test}/close", headers=w.c["h"])).status_code == 200
    (mistake,) = await w.mistakes()
    async with w.maker() as s:
        question = await s.scalar(select(PracticeMistake.question_id))
    # Retired or no longer allowed: gone from the list. A newer approved version is asked instead.
    await w.set(Question, Question.id == question, allowed_in_practice=False)
    assert await w.mistakes() == []
    assert (await w.start(mistakes=True)).json()["detail"] == "You have no mistakes to practise in this course"
    await w.set(Question, Question.id == question, allowed_in_practice=True)
    async with w.maker() as s:
        s.add(QuestionVersion(question_id=question, version_no=2, course_id=w.course, type="numerical", text="Better",
                              difficulty="easy", marks=1, numerical_answer="4", status="approved"))
        await s.commit()
    assert [q["text"] for q in await w.mistakes()] == ["Better"]
    assert (await w.start(mistakes=True)).json()["question"]["text"] == "Better"


async def test_faculty_see_numbers_without_names(w):
    await _questions(w.maker, w.inst, 5, w.course, practice=5)
    url = f"{w.c['base']}/offerings/{w.oid}/practice"
    rao = await _headers(w.client, "rao@COL1.edu")
    empty = (await w.client.get(url, headers=rao)).json()
    assert empty == {"available": 5, "students": 0, "answered": 0, "right": 0, "most_wrong": []}
    await w.run("a")
    w.h = await _student_headers(w.client, "COL1", w.rolls[1])
    state = (await w.start()).json()
    await w.answer(state["id"], state["question"], "b")
    r = await w.client.get(url, headers=rao)
    out = r.json()
    assert (out["students"], out["answered"], out["right"]) == (2, 6, 5)
    assert [(q["text"], q["answered"], q["wrong"]) for q in out["most_wrong"]] == [(state["question"]["text"], 2, 1)]
    assert "Student" not in r.text and "user_id" not in r.text and not any(x in r.text for x in w.rolls)
    assert (await w.client.get(url, headers=await _headers(w.client, "iyer@COL1.edu"))).status_code == 404
    assert (await w.client.get(url, headers=w.h)).status_code == 403


async def test_kept_until_90_days_after_the_course(w):
    await _questions(w.maker, w.inst, 5, w.course, practice=5)
    await w.run("b")
    now = datetime.now(timezone.utc)

    async def left():
        async with w.maker() as s:
            return [await s.scalar(select(func.count()).select_from(m))
                    for m in (PracticeSession, PracticeItem, PracticeMistake)]

    for ended, expected in ((89, [1, 5, 5]), (91, [0, 0, 0])):
        await w.set(CourseRegistration, CourseRegistration.id > 0, status="inactive",
                    ended_at=now - timedelta(days=ended))
        await practice_service.sweep(w.maker, now, force=True)
        assert await left() == expected


async def test_an_image_only_in_the_students_own_practice(w, monkeypatch):
    from app.models import QuestionImage
    from app.services import question_image_service

    await _questions(w.maker, w.inst, 1, w.course, practice=1)
    async with w.maker() as s:
        image = QuestionImage(institution_id=w.inst, storage_key="k", content_type="image/png", size_bytes=1)
        s.add(image)
        await s.flush()
        await s.execute(update(QuestionOption).where(QuestionOption.text == "a").values(image_id=image.id, image_alt="A"))
        await s.commit()
        image_id = image.id

    async def fake(image):
        return b"png"
    monkeypatch.setattr(question_image_service, "read", fake)
    url = f"/question-images/{image_id}"
    assert (await w.client.get(url, headers=w.h)).status_code == 404
    state = (await w.start()).json()
    assert [o.get("image", {}).get("alt") for o in state["question"]["options"] if o["text"] == "a"] == ["A"]
    assert (await w.client.get(url, headers=w.h)).status_code == 200
    classmate = await _student_headers(w.client, "COL1", w.rolls[1])
    assert (await w.client.get(url, headers=classmate)).status_code == 404
    async with w.maker() as s:
        s.add(Exam(institution_id=w.inst, title="CIA", course_offering_id=w.oid, exam_type="CIA-1", status="live"))
        await s.commit()
    assert (await w.client.get(url, headers=w.h)).status_code == 404


@pytest.mark.skipif(not os.getenv("PG_TEST_DATABASE_URL"), reason="needs PostgreSQL")
async def test_queries_on_postgres():
    """The statements that SQLite and PostgreSQL could read differently."""
    engine = create_async_engine(os.environ["PG_TEST_DATABASE_URL"])
    maker = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with maker() as s:
            assert await practice_service.catalogue(s, 0, 0) == []
            await s.execute(practice_service._mistakes(0, 0, 0).with_only_columns(QuestionVersion.id).limit(5))
        await practice_service.sweep(maker, datetime(2000, 1, 1, tzinfo=timezone.utc), force=True)
    finally:
        await engine.dispose()

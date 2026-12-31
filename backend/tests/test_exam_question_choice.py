"""US-114: exams use only questions of their course. US-115: questions chosen by hand."""
from __future__ import annotations

import pytest
from sqlalchemy import select, update

from app.models import (
    AuditEvent, Exam, ExamQuestion, GlobalAdoption, Question, QuestionOption, QuestionStatus, QuestionVersion,
)
from app.services.exam_choice_service import share_out
from tests.test_offerings import _college, _headers

pytestmark = pytest.mark.asyncio


async def _add(s, inst_id, text, course_id=None, *, question_id=None, no=1, status="approved", **extra):
    if question_id is None:
        q = Question(institution_id=inst_id, is_global=inst_id is None,
                     allowed_in_practice=extra.pop("practice", False))
        s.add(q)
        await s.flush()
        question_id = q.id
    v = QuestionVersion(question_id=question_id, version_no=no, status=status, text=text, course_id=course_id,
                        **{"type": "single_mcq", "difficulty": "easy", "marks": 2, **extra})
    s.add(v)
    await s.flush()
    s.add_all([QuestionOption(question_version_id=v.id, text="yes", is_correct=True, order_index=0),
               QuestionOption(question_version_id=v.id, text="no", is_correct=False, order_index=1)])
    await s.flush()
    return v


@pytest.fixture
async def world(client, factory, sessionmaker):
    c = await _college(client, factory)
    r = await client.post(f"{c['base']}/offerings", json={
        "course_id": c["cs301"], "term_id": c["term"], "section_ids": [c["sec"]["A"]],
        "faculty_user_ids": [c["rao"].id]}, headers=c["h"])
    c["off"] = r.json()["id"]
    c["rao_h"] = await _headers(client, "rao@COL1.edu")
    return c


def _body(c, count=None, **extra):
    return {"title": "CIA-1", "course_offering_id": c["off"], "exam_type": "CIA-1", "weightage": 20,
            "duration_minutes": 30, "distribution": [{"count": count}] if count else [], **extra}


async def _create(client, c, body, status=201):
    r = await client.post(f"{c['base']}/exams", json=body, headers=c["rao_h"])
    assert r.status_code == status, r.text
    return r.json()


async def _approve(client, c, exam_id):
    r = await client.post(f"{c['base']}/exams/{exam_id}/submit", headers=c["rao_h"])
    assert r.status_code == 200, r.text
    return await client.post(f"{c['base']}/exams/{exam_id}/approve", headers=c["h"])


async def _pinned(sessionmaker, exam_id):
    async with sessionmaker() as s:
        return list((await s.scalars(
            select(QuestionVersion.text).join(ExamQuestion, ExamQuestion.question_version_id == QuestionVersion.id)
            .where(ExamQuestion.exam_id == exam_id).order_by(ExamQuestion.order_index))).all())


async def _choices(client, c, headers=None, **body):
    r = await client.post(f"{c['base']}/exams/question-choices", headers=headers or c["rao_h"],
                          json={"course_offering_id": c["off"], **body})
    assert r.status_code == 200, r.text
    return r.json()


async def test_a_rule_never_draws_from_another_course(client, sessionmaker, world):
    c, inst = world, world["inst"].id
    async with sessionmaker() as s:
        await _add(s, inst, "Learning rate?", c["cs351"])
        await _add(s, inst, "No course")
        await _add(s, inst, "Deadlock?", c["cs301"])
        await s.commit()
    exam = await _create(client, c, _body(c, 2))
    r = await _approve(client, c, exam["id"])
    assert r.status_code == 400
    assert "of this course" in r.json()["detail"] and "needs 2, only 1" in r.json()["detail"]
    assert "have no course" in r.json()["detail"]
    ok = await _create(client, c, _body(c, 1))
    assert (await _approve(client, c, ok["id"])).status_code == 200
    assert await _pinned(sessionmaker, ok["id"]) == ["Deadlock?"]


async def test_only_the_newest_approved_version_is_used(client, sessionmaker, world):
    c, inst = world, world["inst"].id
    async with sessionmaker() as s:
        v1 = await _add(s, inst, "Old wording", c["cs301"])
        await _add(s, inst, "New wording", c["cs301"], question_id=v1.question_id, no=2, difficulty="hard")
        await _add(s, inst, "Draft wording", c["cs301"], question_id=v1.question_id, no=3, status="draft")
        await s.commit()
    exam = await _create(client, c, _body(c, 2))
    assert "needs 2, only 1" in (await _approve(client, c, exam["id"])).json()["detail"]
    easy = await _create(client, c, _body(c, distribution=[{"count": 1, "difficulty": "easy"}]))
    assert (await _approve(client, c, easy["id"])).status_code == 400
    ok = await _create(client, c, _body(c, 1))
    assert (await _approve(client, c, ok["id"])).status_code == 200
    assert await _pinned(sessionmaker, ok["id"]) == ["New wording"]


async def test_shared_questions_need_a_course_for_rules(client, sessionmaker, world):
    c = world
    async with sessionmaker() as s:
        g = (await _add(s, None, "Shared")).id
        await s.commit()
    adopt = f"{c['base']}/library/adopt"
    assert (await client.post(adopt, json={"version_ids": [g]}, headers=c["rao_h"])).json()["adopted"] == 1
    exam = await _create(client, c, _body(c, 1))
    assert (await _approve(client, c, exam["id"])).status_code == 400
    assert (await _choices(client, c))["questions"][0]["shared"] is True  # by hand it can be used

    r = await client.post(adopt, json={"version_ids": [g], "course_id": c["cs301"]}, headers=c["rao_h"])
    assert r.json() == {"adopted": 0, "already_adopted": 1}
    listed = (await client.get(f"{c['base']}/library/adopted", headers=c["rao_h"])).json()
    assert [q["course_id"] for q in listed] == [c["cs301"]]
    r = await client.post(f"{c['base']}/exams/{exam['id']}/approve", headers=c["h"])
    assert r.status_code == 200, r.text
    # Used for another course it is not offered here any more, not even by hand.
    await client.post(adopt, json={"version_ids": [g], "course_id": c["cs351"]}, headers=c["rao_h"])
    assert (await _choices(client, c))["total"] == 0
    assert (await client.post(adopt, json={"version_ids": [g], "course_id": 99999}, headers=c["h"])).status_code == 422
    async with sessionmaker() as s:
        assert (await s.scalar(select(GlobalAdoption.course_id))) == c["cs351"]


async def test_chosen_questions_come_first_and_rules_fill_the_rest(client, sessionmaker, world):
    c, inst = world, world["inst"].id
    async with sessionmaker() as s:
        q = [(await _add(s, inst, f"Q{i}", c["cs301"])).question_id for i in range(4)]
        loose = (await _add(s, inst, "No course", marks=5)).question_id
        await s.commit()
    exam = await _create(client, c, _body(c, 2, chosen_question_ids=[q[3], loose, q[0], q[3]]))
    assert exam["chosen_question_ids"] == [q[3], loose, q[0]]
    preview = (await client.get(f"{c['base']}/exams/{exam['id']}/preview", headers=c["rao_h"])).json()
    assert [p["text"] for p in preview] == ["Q3", "No course", "Q0"]
    assert all(o["is_correct"] is None for p in preview for o in p["options"])
    assert [p["allowed_in_practice"] for p in preview] == [False, False, False]
    r = await _approve(client, c, exam["id"])
    assert r.status_code == 200, r.text
    assert r.json()["num_questions"] == 5 and r.json()["total_marks"] == 13
    pinned = await _pinned(sessionmaker, exam["id"])
    assert pinned[:3] == ["Q3", "No course", "Q0"] and set(pinned[3:]) == {"Q1", "Q2"}
    async with sessionmaker() as s:
        event = await s.scalar(select(AuditEvent).where(AuditEvent.event_type == "exam.approved"))
        assert event.detail["chosen_by_hand"] == 3
    # Reopened, the choice is still there.
    r = await client.post(f"{c['base']}/exams/{exam['id']}/reopen", headers=c["h"])
    assert r.json()["chosen_question_ids"] == [q[3], loose, q[0]]


async def test_an_exam_with_only_chosen_questions(client, sessionmaker, world):
    c = world
    async with sessionmaker() as s:
        q = (await _add(s, c["inst"].id, "Only one", c["cs301"])).question_id
        await s.commit()
    empty = await _create(client, c, _body(c))
    r = await client.post(f"{c['base']}/exams/{empty['id']}/submit", headers=c["rao_h"])
    assert r.status_code == 400 and "Choose questions or add" in r.json()["detail"]
    exam = await _create(client, c, _body(c, chosen_question_ids=[q]))
    assert (await _approve(client, c, exam["id"])).json()["num_questions"] == 1


async def test_what_cannot_be_chosen(client, factory, sessionmaker, world):
    c, inst = world, world["inst"].id
    other = await factory.institution("OTHER")
    async with sessionmaker() as s:
        theirs = (await _add(s, other.id, "Secret of another college")).question_id
        unadopted = (await _add(s, None, "Not adopted")).question_id
        wrong = (await _add(s, inst, "Other course", c["cs351"])).question_id
        draft = (await _add(s, inst, "A draft", c["cs301"], status="draft")).question_id
        fine = (await _add(s, inst, "Fine", c["cs301"])).question_id
        essay = (await _add(s, inst, "Essay", c["cs301"], type="essay", practice=True)).question_id
        await s.commit()
    for qid, words in ((theirs, "of this college"), (99999, "of this college"), (unadopted, "Not adopted"),
                       (wrong, "Other course"), (draft, "A draft")):
        body = await _create(client, c, _body(c, chosen_question_ids=[qid, fine]), status=422)
        assert words in body["detail"] and "Secret" not in body["detail"]
    practice = {"exam_type": "Practice", "weightage": 0}
    for qid in (fine, essay):  # not allowed in practice; needs marking
        await _create(client, c, _body(c, chosen_question_ids=[qid], **practice), status=422)
    assert (await _choices(client, c, practice=True))["total"] == 0


async def test_a_question_lost_after_choosing_stops_the_approval(client, sessionmaker, world):
    c = world
    async with sessionmaker() as s:
        q = (await _add(s, c["inst"].id, "Soon retired", c["cs301"])).question_id
        await s.commit()
    exam = await _create(client, c, _body(c, chosen_question_ids=[q]))
    await client.post(f"{c['base']}/questions/{q}/retire", headers=c["h"])
    preview = (await client.get(f"{c['base']}/exams/{exam['id']}/preview", headers=c["h"])).json()
    assert [(p["text"], p["unavailable"]) for p in preview] == [("Soon retired", True)]
    r = await _approve(client, c, exam["id"])
    assert r.status_code == 422 and "Soon retired" in r.json()["detail"]
    async with sessionmaker() as s:
        assert (await s.get(Exam, exam["id"])).status == "awaiting_approval"
    await client.post(f"{c['base']}/questions/{q}/restore", headers=c["h"])
    assert (await client.post(f"{c['base']}/exams/{exam['id']}/approve", headers=c["h"])).status_code == 200


async def test_a_correction_approved_later_is_the_one_used(client, sessionmaker, world):
    c = world
    async with sessionmaker() as s:
        v = await _add(s, c["inst"].id, "With a mistake", c["cs301"])
        await s.commit()
    exam = await _create(client, c, _body(c, chosen_question_ids=[v.question_id]))
    async with sessionmaker() as s:
        await _add(s, c["inst"].id, "Corrected", c["cs301"], question_id=v.question_id, no=2)
        await s.commit()
    assert (await _approve(client, c, exam["id"])).status_code == 200
    assert await _pinned(sessionmaker, exam["id"]) == ["Corrected"]


async def test_older_apps_keep_the_choice(client, sessionmaker, world):
    c = world
    async with sessionmaker() as s:
        q = (await _add(s, c["inst"].id, "Kept", c["cs301"])).question_id
        await s.commit()
    exam = await _create(client, c, _body(c, 1, chosen_question_ids=[q]))
    url = f"{c['base']}/exams/{exam['id']}"
    r = await client.put(url, json=_body(c, 1, title="Renamed"), headers=c["rao_h"])
    assert r.json()["chosen_question_ids"] == [q]
    # Moved to another course without naming questions: the old ones are dropped.
    other = (await client.post(f"{c['base']}/offerings", json={
        "course_id": c["cs351"], "term_id": c["term"], "section_ids": [c["sec"]["A"]]}, headers=c["h"])).json()["id"]
    r = await client.put(url, json=_body(c, 1, course_offering_id=other), headers=c["h"])
    assert r.status_code == 200 and r.json()["chosen_question_ids"] == []
    r = await client.put(url, json=_body(c, 1, chosen_question_ids=[]), headers=c["h"])
    assert r.json()["chosen_question_ids"] == []


async def test_search_filters_pages_and_shows_where_used(client, sessionmaker, world):
    c, inst = world, world["inst"].id
    async with sessionmaker() as s:
        first = await _add(s, inst, "100% of a page table", c["cs301"], difficulty="hard")
        for i in range(24):
            await _add(s, inst, f"Question {i}", c["cs301"])
        await _add(s, inst, "Elsewhere", c["cs351"])
        await s.commit()
    page = await _choices(client, c)
    assert page["total"] == 25 and len(page["questions"]) == page["page_size"] == 20
    assert page["questions"][0]["text"] == "Question 23"
    assert len((await _choices(client, c, page=2))["questions"]) == 5
    assert (await _choices(client, c, difficulty="hard"))["total"] == 1
    assert (await _choices(client, c, text="0% OF a"))["total"] == 1
    assert (await _choices(client, c, text="%"))["total"] == 1  # not a wildcard

    exam = await _create(client, c, _body(c, chosen_question_ids=[first.question_id]))
    assert (await _approve(client, c, exam["id"])).status_code == 200
    row = (await _choices(client, c, difficulty="hard"))["questions"][0]
    assert row["used_in"] == ["CIA-1"] and row["options"][0]["is_correct"] is True
    assert (await _choices(client, c, unused=True))["total"] == 24
    assert (await _choices(client, c, unused=True, exam_id=exam["id"]))["total"] == 25


async def test_only_people_who_write_these_exams_can_search(client, sessionmaker, world):
    c = world
    url = f"{c['base']}/exams/question-choices"
    iyer = await _headers(client, "iyer@COL1.edu")
    r = await client.post(url, json={"course_offering_id": c["off"]}, headers=iyer)
    assert r.status_code == 403
    assert (await client.post(url, json={"course_offering_id": 99999}, headers=c["h"])).status_code == 404
    assert (await client.post(url, json={"course_offering_id": c["off"]})).status_code == 401


async def test_set_the_course_of_older_questions(client, sessionmaker, world):
    c, inst = world, world["inst"].id
    async with sessionmaker() as s:
        mine = await _add(s, inst, "Mine")
        others = await _add(s, inst, "Not mine")
        done = await _add(s, inst, "Has one", c["cs351"])
        await s.execute(update(QuestionVersion).where(QuestionVersion.id == mine.id)
                        .values(created_by_user_id=c["rao"].id))
        await s.commit()
    url, ids = f"{c['base']}/versions/set-course", [mine.id, others.id, done.id]
    r = await client.post(f"{c['base']}/questions/search", json={"no_course": True}, headers=c["h"])
    assert {q["text"] for q in r.json()} == {"Mine", "Not mine"}
    r = await client.post(url, json={"version_ids": ids, "course_id": c["cs351"]}, headers=c["rao_h"])
    assert r.status_code == 422  # not a course he teaches
    r = (await client.post(url, json={"version_ids": ids, "course_id": c["cs301"]}, headers=c["rao_h"])).json()
    assert r["done"] == [mine.id] and len(r["refused"]) == 2
    r = (await client.post(url, json={"version_ids": ids, "course_id": c["cs301"]}, headers=c["h"])).json()
    assert r["done"] == [others.id]
    async with sessionmaker() as s:
        assert (await s.get(QuestionVersion, done.id)).course_id == c["cs351"]
        assert (await s.get(QuestionVersion, mine.id)).status == QuestionStatus.approved.value
    exam = await _create(client, c, _body(c, 2))
    assert (await _approve(client, c, exam["id"])).status_code == 200


# --- US-137: at random, unused ones first ---
async def test_rules_draw_at_random(client, sessionmaker, world):
    c, inst = world, world["inst"].id
    async with sessionmaker() as s:
        for i in range(40):
            await _add(s, inst, f"Q{i:02}", c["cs301"])
        await s.commit()
    first = await _create(client, c, _body(c, 10))
    await _approve(client, c, first["id"])
    one = await _pinned(sessionmaker, first["id"])
    assert one != [f"Q{i:02}" for i in range(10)] and one != sorted(one)  # 1 in many million by chance
    # The next exams take what no exam of the course has used yet.
    second = await _create(client, c, _body(c, 30))
    await _approve(client, c, second["id"])
    assert not set(one) & set(await _pinned(sessionmaker, second["id"]))
    # Only when those run out do questions come again.
    third = await _create(client, c, _body(c, 40))
    assert (await _approve(client, c, third["id"])).status_code == 200
    assert len(set(await _pinned(sessionmaker, third["id"]))) == 40


async def test_unused_shared_questions_before_repeats_and_own_ones_before_shared(client, sessionmaker, world):
    c, inst = world, world["inst"].id
    async with sessionmaker() as s:
        for i in range(3):
            await _add(s, inst, f"Own {i}", c["cs301"])
            g = await _add(s, None, f"Shared {i}")
            s.add(GlobalAdoption(institution_id=inst, question_version_id=g.id, course_id=c["cs301"]))
        await s.commit()
    pinned = []
    for _ in range(2):
        exam = await _create(client, c, _body(c, 3))
        assert (await _approve(client, c, exam["id"])).status_code == 200
        pinned.append(set(await _pinned(sessionmaker, exam["id"])))
    assert pinned == [{"Own 0", "Own 1", "Own 2"}, {"Shared 0", "Shared 1", "Shared 2"}]
    # A cancelled exam used nothing, and an exam does not count itself.
    async with sessionmaker() as s:
        await s.execute(update(Exam).where(Exam.id == exam["id"]).values(status="cancelled"))
        await s.commit()
    again = await _create(client, c, _body(c, 3))
    for _ in range(2):
        assert (await _approve(client, c, again["id"])).status_code == 200
        assert set(await _pinned(sessionmaker, again["id"])) == pinned[1]
        assert (await client.post(f"{c['base']}/exams/{again['id']}/reopen", headers=c["h"])).status_code == 200


async def test_a_wide_rule_leaves_the_narrow_one_its_question(client, sessionmaker, world):
    c, inst = world, world["inst"].id
    async with sessionmaker() as s:
        for i in range(2):
            await _add(s, inst, f"Easy {i}", c["cs301"])
        await _add(s, inst, "Hard", c["cs301"], difficulty="hard")
        await s.commit()
    for _ in range(6):  # by chance the first rule often picks the hard one
        exam = await _create(client, c, _body(c, distribution=[{"count": 2}, {"count": 1, "difficulty": "hard"}]))
        assert (await _approve(client, c, exam["id"])).status_code == 200
        pinned = await _pinned(sessionmaker, exam["id"])
        assert set(pinned[:2]) == {"Easy 0", "Easy 1"} and pinned[2] == "Hard"


def test_share_out():
    assert share_out([[1, 2], [1]], [1, 1]) == ([[2], [1]], [])
    assert share_out([[1, 2, 3], [1, 2], [1]], [1, 1, 1]) == ([[3], [2], [1]], [])  # moved along a chain
    assert share_out([[1, 2], [1, 2, 3]], [3, 3]) == ([[], [1, 2, 3]], [(0, 2)])
    assert share_out([[1], [1]], [1, 1]) == ([[1], []], [(1, 0)])
    many = list(range(2000))
    held, short = share_out([many, many[:200]], [200, 200])
    assert not short and len(set(held[0]) | set(held[1])) == 400


async def test_a_rule_can_ask_for_a_topic(client, sessionmaker, world):
    """US-15."""
    c, inst = world, world["inst"].id
    async with sessionmaker() as s:
        await _add(s, inst, "Fractions 1", c["cs301"], topics_key=",fractions,")
        await _add(s, inst, "Fractions 2", c["cs301"], topics_key=",decimals,fractions,")
        await _add(s, inst, "Fractions hard", c["cs301"], topics_key=",fractions,", difficulty="hard")
        await _add(s, inst, "Mixed fractions", c["cs301"], topics_key=",mixed fractions,")
        await _add(s, inst, "Decimals", c["cs301"], topics_key=",decimals,")
        await _add(s, inst, "Kept for practice", c["cs301"], topics_key=",secret,", practice=True)
        await _add(s, inst, "Other course", c["cs351"], topics_key=",networks,")
        await _add(s, inst, "Draft", c["cs301"], topics_key=",drafts,", status="draft")
        await s.commit()
    topics = f"{c['base']}/exams/topics?course_offering_id={c['off']}"
    r = await client.get(topics, headers=c["rao_h"])
    assert r.json() == [{"name": "decimals", "questions": 2}, {"name": "fractions", "questions": 3},
                        {"name": "mixed fractions", "questions": 1}]
    r = await client.get(f"{topics}&practice=true", headers=c["rao_h"])
    assert r.json() == [{"name": "secret", "questions": 1}]

    rule = {"count": 2, "topic": "  Fractions ", "type": "single_mcq", "difficulty": "easy"}
    exam = await _create(client, c, _body(c, distribution=[rule, {"count": 1, "topic": "Decimals"}]))
    assert exam["distribution"][0]["topic"] == "Fractions"
    assert (await _approve(client, c, exam["id"])).status_code == 200
    assert sorted((await _pinned(sessionmaker, exam["id"]))[:2]) == ["Fractions 1", "Fractions 2"]
    assert (await _pinned(sessionmaker, exam["id"]))[2:] == ["Decimals"]

    short = await _create(client, c, _body(c, distribution=[{**rule, "count": 3}]))
    r = await _approve(client, c, short["id"])
    assert r.status_code == 400
    assert 'Easy single-choice questions on "Fractions": needs 3, only 2 approved' in r.json()["detail"]
    # What a search pattern would mean is only text here.
    wild = await _create(client, c, _body(c, distribution=[{"count": 1, "topic": "%"}]))
    assert "only 0 approved" in (await _approve(client, c, wild["id"])).json()["detail"]


async def test_topics_only_for_people_who_write_these_exams(client, world):
    c = world
    r = await client.get(f"{c['base']}/exams/topics?course_offering_id=999999", headers=c["h"])
    assert r.status_code == 404
    iyer = await _headers(client, "iyer@COL1.edu")
    r = await client.get(f"{c['base']}/exams/topics?course_offering_id={c['off']}", headers=iyer)
    assert r.status_code == 403

"""US-123: results over time, and strong and weak areas, from published exams only."""
from __future__ import annotations

from sqlalchemy import update

from app.models import AttemptScore, CourseOutcome, Exam, Question, QuestionVersion
from tests.test_exam_offerings import _give_passwords, _student_headers
from tests.test_internal_marks import _attempt, _exam, _setup
from tests.test_offerings import _headers


async def _open(client, factory, sessionmaker):
    c, off, rolls, ids = await _setup(client, factory, sessionmaker)
    sheet = (await client.get(f"{c['base']}/offerings/{off['id']}/internal-marks", headers=c["h"])).json()
    users = {r["roll_number"]: r["student_user_id"] for r in sheet["rows"]}
    await _give_passwords(sessionmaker, list(users.values()))
    async with sessionmaker() as s:
        await s.execute(update(Exam).where(Exam.id.in_([ids["cia1"], ids["cia2"]])).values(results_published=True))
        await s.commit()
    return c, off, rolls, ids, users


async def _progress(client, c, roll):
    h = await _student_headers(client, "COL1", roll)
    r = await client.get("/student/progress", params={"institution_id": c["inst"].id}, headers=h)
    assert r.status_code == 200, r.text
    return next(x for x in r.json()["courses"] if x["course_id"] == c["cs301"])


async def _tagged(s, c, exam_id, user, lines):
    """Questions with their topics, outcome, marks and what the student got."""
    breakdown = []
    for topics, co, marks, got in lines:
        q = Question(institution_id=c["inst"].id, is_global=False, allowed_in_practice="paging" in topics)
        s.add(q)
        await s.flush()
        v = QuestionVersion(question_id=q.id, version_no=1, course_id=c["cs301"], type="single_mcq", text="Q",
                            difficulty="easy", marks=marks, topics_key=topics, co_id=co, status="approved")
        s.add(v)
        await s.flush()
        breakdown.append({"version_id": v.id, "marks": marks, "awarded": got, "correct": got == marks, "answered": True})
    await s.execute(update(AttemptScore).where(
        AttemptScore.exam_id == exam_id, AttemptScore.student_user_id == user).values(breakdown=breakdown))


async def test_results_over_time_with_the_best_attempt(client, factory, sessionmaker):
    c, off, rolls, ids, users = await _open(client, factory, sessionmaker)
    course = await _progress(client, c, rolls[0])
    assert [(e["title"], e["percent"]) for e in course["exams"]] == [("Unit 1", 80.0), ("Unit 2", 60.0)]
    assert course["outcomes"] == [] and course["topics"] == []
    course = await _progress(client, c, rolls[1])  # took Unit 1 twice, missed Unit 2
    assert [(e["title"], e["marks"], e["out_of"]) for e in course["exams"]] == [("Unit 1", 45, 50)]


async def test_an_unpublished_exam_is_in_no_number_and_practice_is_apart(client, factory, sessionmaker):
    c, off, rolls, ids, users = await _open(client, factory, sessionmaker)
    async with sessionmaker() as s:
        await _tagged(s, c, ids["cia2"], users[rolls[0]], [(",paging,", None, 10, 0)] * 3)
        await s.execute(update(Exam).where(Exam.id == ids["cia2"]).values(results_published=False, status="results_pending"))
        test = await _exam(s, c["inst"].id, off["id"], "Try it", "Practice", 0, 10, status="live", day=5)
        await _attempt(s, test, users[rolls[0]], 9)
        await s.commit()
    course = await _progress(client, c, rolls[0])
    assert [e["title"] for e in course["exams"]] == ["Unit 1"]
    assert course["topics"] == [] and "Unit 2" not in str(course)
    assert [(e["title"], e["percent"]) for e in course["practice_tests"]] == [("Try it", 90.0)]
    assert course["practice"] == {"answered": 0, "right": 0}


async def test_areas_weakest_first_and_too_few_last(client, factory, sessionmaker):
    c, off, rolls, ids, users = await _open(client, factory, sessionmaker)
    async with sessionmaker() as s:
        co = CourseOutcome(institution_id=c["inst"].id, course_id=c["cs301"], code="CO1", description="Explain paging")
        s.add(co)
        await s.flush()
        me = users[rolls[0]]
        await _tagged(s, c, ids["cia1"], me, [(",paging,", co.id, 10, 2), (",paging,memory,", co.id, 10, 3),
                                              (",files,", None, 5, 5), (",files,", None, 5, 5), (",threads,", None, 1, 0)])
        await _tagged(s, c, ids["cia2"], me, [(",paging,", None, 5, -1), (",files,", None, 10, 8)])
        await s.commit()
    course = await _progress(client, c, rolls[0])
    assert [(a["name"], a["marks"], a["out_of"], a["questions"], a["level"]) for a in course["topics"]] == [
        ("paging", 5, 25, 3, "weak"), ("files", 18, 20, 3, "strong"),
        ("threads", 0, 1, 1, None), ("memory", 3, 10, 1, None)]
    assert [a["practice"] for a in course["topics"]] == [3, 0, 0, 1]
    (outcome,) = course["outcomes"]
    assert (outcome["code"], outcome["marks"], outcome["out_of"], outcome["level"]) == ("CO1", 5, 20, None)
    # A classmate's marks are their own.
    assert (await _progress(client, c, rolls[1]))["topics"] == []


async def test_only_students(client, factory, sessionmaker):
    c, *_ = await _open(client, factory, sessionmaker)
    for h in (c["h"], await _headers(client, "rao@COL1.edu")):
        r = await client.get("/student/progress", params={"institution_id": c["inst"].id}, headers=h)
        assert r.status_code == 403

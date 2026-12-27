"""US-64: report an answer, correct it, and give the correction to everyone."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from app.ai.answering import _ANSWER_SYSTEM
from app.models import AuditEvent, ChatReport, ChatThread, Department, Document, RoleName, User
from app.services import chat_report_service, chat_thread_service
from tests.test_ai_generic_generation import _login
from tests.test_chat_college import _publish
from tests.test_chat_limits import _ready, ai  # noqa: F401  (fixture)
from tests.test_chat_sharing import _student, storage_root  # noqa: F401  (fixture)
from tests.test_chat_threads import ASK, _body, _lock

WRONG = "The answer names three conditions, the book has four"


async def _asked(client, inst, course, h, question="What is a deadlock?", **kw):
    r = await client.post(ASK, json=_body(inst, course, question, **kw), headers=h)
    assert r.status_code == 200, r.text
    return r.json()


async def _report(client, turn, h, reason=WRONG):
    return await client.post(f"/student/chat/turns/{turn['id']}/report", json={"reason": reason}, headers=h)


async def _list(client, inst, h, corrected=False):
    return await client.get(f"/institutions/{inst.id}/chat/reports?corrected={corrected}", headers=h)


async def test_report_reaches_faculty_without_the_students_name(client, factory, sessionmaker, storage_root, ai):  # noqa: F811
    inst, course, _, h, stu = await _ready(client, factory, sessionmaker)
    turn = await _asked(client, inst, course, h["stu"])
    assert turn["report"] is None
    assert (await _report(client, turn, h["stu"], "  x ")).status_code == 422
    r = await _report(client, turn, h["stu"])
    assert r.status_code == 200 and r.json()["report"] == {"correction": None, "corrected_at": None}
    assert (await _report(client, turn, h["stu"])).status_code == 409

    for who in (h["fac"], h["admin"]):
        r = await _list(client, inst, who)
        body = r.json()
        assert body["waiting"] == 1
        [row] = body["reports"]
        assert (row["question"], row["answer"], row["sources"], row["reason"]) == (
            turn["question"], turn["answer"], turn["sources"], WRONG)
        async with sessionmaker() as s:
            person = await s.get(User, stu)
        assert "user_id" not in row and "turn_id" not in row
        assert person.full_name not in r.text and person.email not in r.text
    # The audit log, which College Admins can read, does not name them either.
    async with sessionmaker() as s:
        assert not any("report" in a for a in await s.scalars(select(AuditEvent.event_type)))


async def test_only_ones_own_answers_and_courses(client, factory, sessionmaker, storage_root, ai):  # noqa: F811
    inst, course, _, h, _ = await _ready(client, factory, sessionmaker)
    turn = await _asked(client, inst, course, h["stu"])
    await _student(factory, sessionmaker, inst, course, "limx")
    other = await _login(client, "limx_stu@example.com")
    for who in (other, h["fac"], h["admin"]):
        assert (await _report(client, turn, who)).status_code == 404
    await _report(client, turn, h["stu"])
    report = (await _list(client, inst, h["fac"])).json()["reports"][0]["id"]
    fix = f"/institutions/{inst.id}/chat/reports/{report}"

    await factory.user(email="lim_fac2@example.com", role=RoleName.teacher, institution=inst)
    stranger = await _login(client, "lim_fac2@example.com")
    assert (await _list(client, inst, stranger)).json() == {"waiting": 0, "reports": []}
    assert (await client.post(f"{fix}/correct", json={"correction": "Four conditions"}, headers=stranger)).status_code == 404
    assert (await client.post(f"{fix}/course-material", json={"question": "What is it?"}, headers=stranger)).status_code == 404
    assert (await _list(client, inst, h["stu"])).status_code == 403
    inst2, _, _, h2, _ = await _ready(client, factory, sessionmaker, "LIN", priced=False)
    assert (await _list(client, inst2, h2["admin"])).json()["reports"] == []
    r = await client.post(f"/institutions/{inst2.id}/chat/reports/{report}/correct", json={"correction": "Four"}, headers=h2["admin"])
    assert r.status_code == 404

    # The Head of the course's department sees it too.
    async with sessionmaker() as s:
        from app.models import Course
        dept = Department(institution_id=inst.id, name="CSE",
                          hod_user_id=await s.scalar(select(User.id).where(User.email == "lim_fac2@example.com")))
        s.add(dept)
        await s.flush()
        (await s.get(Course, course)).department_id = dept.id
        await s.commit()
    assert (await _list(client, inst, stranger)).json()["waiting"] == 1


async def test_correction_reaches_the_student_and_the_next_answer(client, factory, sessionmaker, storage_root, ai):  # noqa: F811
    inst, course, _, h, _ = await _ready(client, factory, sessionmaker)
    turn = await _asked(client, inst, course, h["stu"])
    await _report(client, turn, h["stu"])
    report = (await _list(client, inst, h["fac"])).json()["reports"][0]["id"]
    url = f"/institutions/{inst.id}/chat/reports/{report}/correct"
    assert (await client.post(url, json={"correction": " "}, headers=h["fac"])).status_code == 422
    r = await client.post(url, json={"correction": "There are four conditions."}, headers=h["fac"])
    assert r.status_code == 200, r.text
    assert (await _list(client, inst, h["fac"])).json() == {"waiting": 0, "reports": []}
    assert (await _list(client, inst, h["fac"], True)).json()["reports"][0]["correction"] == "There are four conditions."

    [thread] = (await client.get(f"/student/chat/threads?institution_id={inst.id}", headers=h["stu"])).json()
    assert thread["corrected"] is True
    seen = (await client.get(f"/student/chat/threads/{thread['id']}", headers=h["stu"])).json()["turns"][0]
    assert seen["report"]["correction"] == "There are four conditions." and seen["report"]["corrected_at"]
    # A follow-up builds on the correction, not on the wrong answer.
    await _asked(client, inst, course, h["stu"], "Explain more", thread_id=thread["id"])
    assert "Earlier answer: <<<There are four conditions.>>>" in ai.sent[-1]


async def test_correction_becomes_course_material_for_everyone(client, factory, sessionmaker, storage_root, ai):  # noqa: F811
    inst, course, _, h, _ = await _ready(client, factory, sessionmaker)
    turn = await _asked(client, inst, course, h["stu"], "I am Asha, what is a deadlock?")
    await _report(client, turn, h["stu"])
    report = (await _list(client, inst, h["fac"])).json()["reports"][0]["id"]
    base = f"/institutions/{inst.id}/chat/reports/{report}"
    body = {"question": "What is a deadlock?", "no_exam_questions": True}
    assert (await client.post(f"{base}/course-material", json=body, headers=h["fac"])).status_code == 409  # no correction yet
    await client.post(f"{base}/correct", json={"correction": "Four conditions must hold."}, headers=h["fac"])
    r = await client.post(f"{base}/course-material", json={**body, "no_exam_questions": False}, headers=h["fac"])
    assert r.status_code == 422
    async with sessionmaker() as s:
        assert await s.scalar(select(func.count()).select_from(Document)) == 1  # nothing half done
    r = await client.post(f"{base}/course-material", json=body, headers=h["fac"])
    assert r.status_code == 200 and r.json()["in_course_material"] is True
    for path, change in (("course-material", body), ("correct", {"correction": "Something else"})):
        assert (await client.post(f"{base}/{path}", json=change, headers=h["fac"])).status_code == 409

    # Another student's question is answered with it, and it is told apart.
    await _student(factory, sessionmaker, inst, course, "limx")
    await _asked(client, inst, course, await _login(client, "limx_stu@example.com"), "Explain deadlock")
    assert "Faculty correction: What is a deadlock?" in ai.sent[-1] and "Four conditions must hold." in ai.sent[-1]
    assert "Asha" not in ai.sent[-1] and chat_report_service.TITLE in _ANSWER_SYSTEM

    # It is an ordinary document: deleting it allows another correction.
    syllabus = f"/institutions/{inst.id}/courses/{course}/syllabus"
    doc = next(d for d in (await client.get(syllabus, headers=h["fac"])).json()["documents"] if d["title"].startswith("Faculty"))
    assert doc["shared_with_students"] is True
    assert (await client.delete(f"{syllabus}/{doc['id']}", headers=h["fac"])).status_code == 204
    r = await client.post(f"{base}/correct", json={"correction": "All four must hold."}, headers=h["fac"])
    assert r.status_code == 200 and r.json()["in_course_material"] is False


async def test_locked_or_unanswered_cannot_be_reported(client, factory, sessionmaker, storage_root, ai, monkeypatch):  # noqa: F811
    inst, course, _, h, _ = await _ready(client, factory, sessionmaker)
    turn = await _asked(client, inst, course, h["stu"])

    async def none(_client, **_kw):
        return {"found": False}, {"prompt_tokens": 1, "completion_tokens": 1}
    monkeypatch.setattr(ai, "ask_json", none)
    empty = await _asked(client, inst, course, h["stu"], "Who won?")
    assert (await _report(client, empty, h["stu"])).status_code == 409
    await _lock(sessionmaker, inst, course)
    r = await _report(client, turn, h["stu"])
    assert r.status_code == 409 and r.json()["locked_until"]


async def test_report_outlives_the_chat_but_not_180_days(client, factory, sessionmaker, storage_root, ai):  # noqa: F811
    inst, course, _, h, _ = await _ready(client, factory, sessionmaker)
    now = datetime.now(timezone.utc)
    for _ in range(2):
        await _report(client, await _asked(client, inst, course, h["stu"]), h["stu"])
    async with sessionmaker() as s:
        thread = await s.scalar(select(ChatThread.id).limit(1))
    assert (await client.delete(f"/student/chat/threads/{thread}", headers=h["stu"])).status_code == 204
    assert await chat_thread_service.sweep(sessionmaker, now + timedelta(days=91)) == 1
    async with sessionmaker() as s:
        assert list(await s.scalars(select(ChatReport.turn_id))) == [None, None]
    assert (await _list(client, inst, h["fac"])).json()["waiting"] == 2
    await chat_thread_service.sweep(sessionmaker, now + timedelta(days=181))
    async with sessionmaker() as s:
        assert await s.scalar(select(func.count()).select_from(ChatReport)) == 0


async def test_answers_about_the_college_go_to_its_admins_only(client, factory, sessionmaker, storage_root, ai):  # noqa: F811
    """US-81 (B8)."""
    inst, course, _, h, stu = await _ready(client, factory, sessionmaker)
    await _publish(client, inst, h)
    turn = await _asked(client, inst, None, h["stu"], "When may I enter the hall?")
    r = await _report(client, turn, h["stu"])
    assert r.status_code == 200, r.text
    assert (await _report(client, turn, h["stu"])).status_code == 409

    r = await _list(client, inst, h["admin"])
    [row] = r.json()["reports"]
    assert (row["course_id"], row["course_code"], row["course_name"], row["answer"]) == (None, None, None, turn["answer"])
    async with sessionmaker() as s:
        person = await s.get(User, stu)
    assert "user_id" not in row and person.full_name not in r.text and person.email not in r.text
    # Faculty, also a Head of Department, and another college's admin do not get it.
    async with sessionmaker() as s:
        s.add(Department(institution_id=inst.id, name="CSE",
                         hod_user_id=await s.scalar(select(User.id).where(User.email == "lim_fac@example.com"))))
        await s.commit()
    base = f"/institutions/{inst.id}/chat/reports/{row['id']}"
    fix = {"correction": "Up to 15 minutes after the start."}
    share = {"question": "When may I enter the hall?", "no_exam_questions": True}
    assert (await _list(client, inst, h["fac"])).json() == {"waiting": 0, "reports": []}
    assert (await client.post(f"{base}/correct", json=fix, headers=h["fac"])).status_code == 404
    assert (await client.post(f"{base}/course-material", json=share, headers=h["fac"])).status_code == 404
    inst2, _, _, h2, _ = await _ready(client, factory, sessionmaker, "LIN", priced=False)
    r = await client.post(f"/institutions/{inst2.id}/chat/reports/{row['id']}/correct", json=fix, headers=h2["admin"])
    assert r.status_code == 404

    # Corrected, shown to the student, and published as college information.
    assert (await client.post(f"{base}/correct", json=fix, headers=h["admin"])).status_code == 200
    seen = (await client.get(f"/student/chat/threads/{turn['thread_id']}", headers=h["stu"])).json()["turns"][0]
    assert seen["report"]["correction"] == fix["correction"]
    r = await client.post(f"{base}/course-material", json=share, headers=h["admin"])
    assert r.status_code == 200 and r.json()["in_course_material"] is True
    r = await client.post(f"{base}/correct", json=fix, headers=h["admin"])
    assert r.status_code == 409 and "college information" in r.json()["detail"]
    docs = (await client.get(f"/institutions/{inst.id}/chat/documents", headers=h["admin"])).json()["documents"]
    added = next(d for d in docs if d["title"].startswith(chat_report_service.TITLE))
    assert added["published_at"]
    await _asked(client, inst, None, h["stu"], "When may I enter?")
    assert fix["correction"] in ai.sent[-1]
    assert (await client.delete(f"/institutions/{inst.id}/chat/documents/{added['id']}", headers=h["admin"])).status_code == 204
    assert (await _list(client, inst, h["admin"], True)).json()["reports"][0]["in_course_material"] is False

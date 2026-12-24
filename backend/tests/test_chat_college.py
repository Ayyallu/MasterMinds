"""US-65: students ask about the college itself."""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.models import AuditEvent, ChatCharge, ChatUsage, Document, DocumentSection, Exam, Institution, User
from app.services import chat_answer_service, chat_budget_service
from app.services.chat_search import find_pages
from tests.test_chat_limits import _limits, _ready, ai  # noqa: F401  (fixture)
from tests.test_chat_sharing import _turn, storage_root  # noqa: F401  (fixture)
from tests.test_chat_threads import ASK, _body, _lock

RULES = b"Exam hall rules. A student may enter the hall up to 30 minutes after the start."


async def _publish(client, inst, h, content=RULES, title="Exam rules", publish=True):
    base = f"/institutions/{inst.id}/chat/documents"
    r = await client.post(base, files={"file": ("rules.txt", content, "text/plain")}, data={"title": title}, headers=h["admin"])
    assert r.status_code == 201, r.text
    url = f"{base}/{r.json()['id']}"
    if publish:
        r = await client.put(url, json={"published": True, "no_exam_questions": True}, headers=h["admin"])
        assert r.status_code == 200, r.text
    return url


async def _info(client, inst, h):
    return (await client.get(f"/student/chat?institution_id={inst.id}", headers=h["stu"])).json()


async def test_answer_names_the_document_and_when_it_was_published(client, factory, sessionmaker, storage_root, ai):  # noqa: F811
    inst, course, _, h, _ = await _ready(client, factory, sessionmaker)
    url = await _publish(client, inst, h, publish=False)
    assert (await _info(client, inst, h))["college"] is None  # uploaded, not published
    assert (await client.post(ASK, json=_body(inst, None), headers=h["stu"])).status_code == 404
    assert (await client.put(url, json={"published": True}, headers=h["admin"])).status_code == 422
    assert (await client.put(url, json={"published": True, "no_exam_questions": True}, headers=h["admin"])).status_code == 200
    assert (await _info(client, inst, h))["college"] == {"locked": False, "locked_until": None}

    r = await client.post(ASK, json=_body(inst, None, "How late can I enter the exam hall?"), headers=h["stu"])
    turn = r.json()
    assert r.status_code == 200 and turn["status"] == "answered" and "30 minutes" in turn["answer"]
    [source] = turn["sources"]
    assert source["title"] == "Exam rules"
    assert abs(datetime.fromisoformat(source["published"]) - datetime.now(timezone.utc)) < timedelta(minutes=5)
    assert f"published {source['published'][:10]}" in ai.sent[-1] and "deadlock" not in ai.sent[-1].lower()
    [thread] = (await client.get(f"/student/chat/threads?institution_id={inst.id}", headers=h["stu"])).json()
    assert (thread["course_id"], thread["course_code"]) == (None, None)

    # Course answers come from course documents only, and carry no date.
    turn = (await client.post(ASK, json=_body(inst, course), headers=h["stu"])).json()
    assert "published" not in turn["sources"][0] and "Exam hall rules" not in ai.sent[-1]
    # A college chat is not a course chat.
    r = await client.post(ASK, json=_body(inst, course, thread_id=thread["id"]), headers=h["stu"])
    assert r.status_code == 404
    # One row per month for the college, next to the course's.
    await client.post(ASK, json=_body(inst, None), headers=h["stu"])
    async with sessionmaker() as s:
        assert {u.course_id: u.questions for u in await s.scalars(select(ChatUsage))} == {None: 2, course: 1}
    usage = (await client.get(f"/institutions/{inst.id}/ai/usage", headers=h["admin"])).json()["chatbot"]
    assert usage["questions"] == 3 and {r["code"] for r in usage["by_course"]} == {None, "CS301"}


async def test_unpublished_information_is_not_guessed(client, factory, sessionmaker, storage_root, ai, monkeypatch):  # noqa: F811
    inst, _, _, h, _ = await _ready(client, factory, sessionmaker)
    async with sessionmaker() as s:
        (await s.get(Institution, inst.id)).phone = "+91 80 0000 0000"
        await s.commit()
    url = await _publish(client, inst, h)

    async def none(_client, **_kw):
        return {"found": False}, {"prompt_tokens": 1, "completion_tokens": 1}
    monkeypatch.setattr(ai, "ask_json", none)
    turn = (await client.post(ASK, json=_body(inst, None, "What are the hostel fees?"), headers=h["stu"])).json()
    assert (turn["status"], turn["answer"]) == ("not_found", "")
    assert (await _info(client, inst, h))["contact"]["phone"] == "+91 80 0000 0000"
    # Withdrawn and deleted documents are no longer used.
    assert (await client.put(url, json={"published": False}, headers=h["admin"])).status_code == 200
    assert (await client.post(ASK, json=_body(inst, None), headers=h["stu"])).status_code == 404
    assert (await client.delete(url, headers=h["admin"])).status_code == 204
    async with sessionmaker() as s:
        assert await s.scalar(select(Document.id).where(Document.for_college)) is None
        kinds = set(await s.scalars(select(AuditEvent.event_type).where(AuditEvent.event_type.like("college_document.%"))))
    assert kinds == {f"college_document.{k}" for k in ("uploaded", "shared", "unshared", "deleted")}


async def test_own_marks_are_never_answered(client, factory, sessionmaker, storage_root, ai):  # noqa: F811
    inst, course, _, h, _ = await _ready(client, factory, sessionmaker)
    await _publish(client, inst, h)
    for about in (None, course):
        turn = (await client.post(ASK, json=_body(inst, about, "What are my marks in CIA-1?"), headers=h["stu"])).json()
        assert (turn["status"], turn["answer"], turn["sources"]) == ("personal", "", [])


async def test_only_college_admins_publish_and_only_for_their_college(client, factory, sessionmaker, storage_root, ai):  # noqa: F811
    inst, course, _, h, _ = await _ready(client, factory, sessionmaker)
    inst2, _, _, h2, _ = await _ready(client, factory, sessionmaker, "LIN", priced=False)
    url = await _publish(client, inst, h)
    doc = url.rsplit("/", 1)[-1]
    base = f"/institutions/{inst.id}/chat/documents"
    off = {"published": False}
    for who in (h["fac"], h["stu"], h2["admin"]):
        assert (await client.get(base, headers=who)).status_code == 403
        assert (await client.put(url, json=off, headers=who)).status_code == 403
        assert (await client.delete(url, headers=who)).status_code == 403
        assert (await client.post(f"/institutions/{inst.id}/chat/try", json={"question": "Hi"}, headers=who)).status_code == 403
    assert (await client.put(f"/institutions/{inst2.id}/chat/documents/{doc}", json=off, headers=h2["admin"])).status_code == 404
    assert (await _info(client, inst2, h2))["college"] is None
    # It cannot be reached as a course document, nor a course document as this.
    syllabus = f"/institutions/{inst.id}/courses/{course}/syllabus"
    listed = (await client.get(syllabus, headers=h["fac"])).json()["documents"]
    assert int(doc) not in [d["id"] for d in listed]
    for who in (h["fac"], h["admin"]):
        assert (await client.delete(f"{syllabus}/{doc}", headers=who)).status_code == 404
        assert (await client.get(f"{syllabus}/{doc}/download", headers=who)).status_code == 404
    assert (await client.delete(f"{base}/{listed[0]['id']}", headers=h["admin"])).status_code == 404
    r = await client.post(f"/institutions/{inst.id}/chat/try", json={"question": "When may I enter?"}, headers=h["admin"])
    assert r.status_code == 200 and r.json()["sources"][0]["published"]


async def test_an_exam_of_one_course_leaves_college_information_open(client, factory, sessionmaker, storage_root, ai):  # noqa: F811
    inst, course, _, h, _ = await _ready(client, factory, sessionmaker)
    await _publish(client, inst, h)
    await _lock(sessionmaker, inst, course)
    turn = (await client.post(ASK, json=_body(inst, None), headers=h["stu"])).json()
    assert turn["status"] == "answered"
    assert (await client.post(f"/student/chat/turns/{turn['id']}/report", json={"reason": "Old date"}, headers=h["stu"])).status_code == 409
    # An exam for the whole college closes everything.
    now = datetime.now(timezone.utc)
    async with sessionmaker() as s:
        s.add(Exam(institution_id=inst.id, title="Entrance", status="live",
                   start_at=now - timedelta(minutes=1), end_at=now + timedelta(minutes=30)))
        await s.commit()
    assert (await _info(client, inst, h))["college"]["locked"] is True
    r = await client.post(ASK, json=_body(inst, None), headers=h["stu"])
    assert r.status_code == 409 and r.json()["locked_until"]
    assert (await client.get(f"/student/chat/threads?institution_id={inst.id}", headers=h["stu"])).json() == []
    await _limits(client, inst, h, daily_limit=1)
    await _turn(client, inst, h["admin"], False)
    assert (await client.post(ASK, json=_body(inst, None), headers=h["stu"])).status_code == 404


PG_URL = os.getenv("PG_TEST_DATABASE_URL")


async def _anyone(s) -> int:
    user = User(full_name="Synthetic", email=f"{uuid.uuid4().hex}@example.com", hashed_password="x", status="active")
    s.add(user)
    await s.flush()
    return user.id


@pytest.mark.skipif(not PG_URL, reason="needs PostgreSQL")
async def test_search_on_postgres_dates_college_pages_and_finds_corrections(ai):  # noqa: F811
    engine = create_async_engine(PG_URL)
    when = datetime(2026, 12, 1, 9, tzinfo=timezone.utc)
    async with AsyncSession(engine) as s:
        try:
            inst = Institution(name="PG", code=f"P{uuid.uuid4().hex[:10]}", status="active", time_zone="Asia/Kolkata")
            s.add(inst)
            await s.flush()
            ids = []
            for title, text, college in (
                ("Exam rules", "Enter the exam hall within 30 minutes.", True),
                ("Faculty correction: What is a deadlock?", "Question: What is a deadlock?\n\nAnswer: Four conditions.", False),
            ):
                doc = Document(institution_id=inst.id, title=title, filename="n.txt", content_type="text/plain", size_bytes=1,
                               text_status="ready", for_college=college, shared_with_students=True, shared_at=when)
                s.add(doc)
                await s.flush()
                s.add(DocumentSection(document_id=doc.id, position=1, label="Part 1", text=text, char_count=len(text)))
                await s.flush()
                ids.append(doc.id)
            [rule] = await find_pages(s, ids, ["exam hall"])
            [fix] = await find_pages(s, ids, ["deadlock"])
            assert (rule.title, rule.published) == ("Exam rules", when)
            assert fix.title.startswith("Faculty correction") and fix.published is None
            whole = await chat_answer_service._whole(s, ids)
            assert [p.published for p in whole] == [when, None]
            # One row a month for the college itself.
            for _ in range(2):
                charge = ChatCharge(institution_id=inst.id, user_id=await _anyone(s), course_id=None, day=when.date(),
                                    month=when.date(), status="pending", provider="mock", own_key=False)
                s.add(charge)
                await s.flush()
                await chat_budget_service.settle(s, charge.id, None, answered=True)
            [use] = list(await s.scalars(select(ChatUsage).where(ChatUsage.institution_id == inst.id)))
            assert (use.course_id, use.questions) == (None, 2)
        finally:
            await s.rollback()
    await engine.dispose()

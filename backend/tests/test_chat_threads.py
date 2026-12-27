"""US-60: students ask, follow up, read back and delete their own chats."""
from __future__ import annotations

import asyncio
import os
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.ai.base import ProviderRefused
from app.models import (
    AuditEvent, ChatCharge, ChatSettings, ChatThread, ChatTurn, ChatUsage, Course, CourseOffering, CourseRegistration,
    Document, DocumentSection, Exam, Institution, User,
)
from app.services import chat_budget_service, chat_thread_service
from app.services.auth_service import AuthError
from tests.test_chat_limits import ChatAi, _limits, _month, _ready, ai  # noqa: F401  (fixture)
from tests.test_chat_sharing import _student, _turn, storage_root  # noqa: F401  (fixture)
from tests.test_ai_generic_generation import _login

ASK = "/student/chat/ask"


def _body(inst, course, question="What is a deadlock?", **kw):
    return {"institution_id": inst.id, "course_id": course, "question": question, "client_id": uuid.uuid4().hex, **kw}


async def _lock(sessionmaker, inst, course, minutes=30):
    """A live exam of the course, for its registered students."""
    now = datetime.now(timezone.utc)
    async with sessionmaker() as s:
        off = await s.scalar(select(CourseOffering.id).where(CourseOffering.course_id == course))
        s.add(Exam(institution_id=inst.id, title="CIA-1", status="live", course_offering_id=off,
                   start_at=now - timedelta(minutes=1), end_at=now + timedelta(minutes=minutes)))
        await s.commit()


async def test_answer_names_its_page_and_a_follow_up_knows_the_last_answer(client, factory, sessionmaker, storage_root, ai):  # noqa: F811
    inst, course, _, h, stu = await _ready(client, factory, sessionmaker)
    r = await client.post(ASK, json=_body(inst, course), headers=h["stu"])
    assert r.status_code == 200, r.text
    first = r.json()
    assert first["status"] == "answered" and first["sources"] == [{"title": "CS301 syllabus", "label": first["sources"][0]["label"]}]
    r = await client.post(ASK, headers=h["stu"], json=_body(inst, course, "Explain that with an example", thread_id=first["thread_id"]))
    assert r.json()["thread_id"] == first["thread_id"]
    assert "Earlier question: <<<What is a deadlock?>>>" in ai.sent[-1] and first["answer"][:40] in ai.sent[-1]

    listed = (await client.get(f"/student/chat/threads?institution_id={inst.id}", headers=h["stu"])).json()
    assert [(t["title"], t["course_code"]) for t in listed] == [("What is a deadlock?", "CS301")]
    turns = (await client.get(f"/student/chat/threads/{first['thread_id']}", headers=h["stu"])).json()["turns"]
    assert [t["question"] for t in turns] == ["What is a deadlock?", "Explain that with an example"]

    # Nothing that identifies the student is sent, and no text is audited.
    async with sessionmaker() as s:
        person = await s.get(User, stu)
        sent = "".join(ai.sent)
        assert person.full_name not in sent and person.email not in sent
        details = [str(e.detail) for e in await s.scalars(select(AuditEvent))]
    assert not any("deadlock" in d.lower() for d in details)


async def test_sending_twice_gives_one_answer_and_one_charge(client, factory, sessionmaker, storage_root, ai):  # noqa: F811
    inst, course, _, h, _ = await _ready(client, factory, sessionmaker)
    await _limits(client, inst, h, daily_limit=1)
    body = _body(inst, course)
    one = await client.post(ASK, json=body, headers=h["stu"])
    two = await client.post(ASK, json=body, headers=h["stu"])  # also fine at the daily limit
    assert one.json() == two.json() and len(ai.sent) == 1
    assert (await _month(sessionmaker, inst)).chat_spent_inr == 1
    # The next one is refused, says when to come back, and is not saved.
    r = await client.post(ASK, json=_body(inst, course), headers=h["stu"])
    assert r.status_code == 429 and datetime.fromisoformat(r.json()["resets_at"]) > datetime.now(timezone.utc)
    async with sessionmaker() as s:
        assert await s.scalar(select(func.count()).select_from(ChatTurn)) == 1
        assert await s.scalar(select(func.count()).select_from(ChatThread)) == 1


async def test_ai_failure_keeps_the_question_for_another_try(client, factory, sessionmaker, storage_root, ai):  # noqa: F811
    inst, course, _, h, stu = await _ready(client, factory, sessionmaker)
    ai.fail = 1
    body = _body(inst, course)
    r = await client.post(ASK, json=body, headers=h["stu"])
    assert r.status_code == 503 and r.json()["detail"] == chat_thread_service.AI_FAILED  # not the provider's own words
    thread = (await client.get(f"/student/chat/threads?institution_id={inst.id}", headers=h["stu"])).json()[0]["id"]
    turns = (await client.get(f"/student/chat/threads/{thread}", headers=h["stu"])).json()["turns"]
    assert [(t["question"], t["status"]) for t in turns] == [("What is a deadlock?", "failed")]
    ai.fail = None
    r = await client.post(ASK, json=body, headers=h["stu"])
    assert (r.json()["status"], r.json()["thread_id"]) == ("answered", thread)
    async with sessionmaker() as s:
        assert (await chat_budget_service.student_status(s, inst.id, stu))["questions_left"] == 19


async def test_not_found_declined_and_distress_are_told_apart(client, factory, sessionmaker, storage_root, ai, monkeypatch):  # noqa: F811
    inst, course, _, h, _ = await _ready(client, factory, sessionmaker)
    async with sessionmaker() as s:
        row = await s.get(Institution, inst.id)
        row.phone, row.email = "+91 80 0000 0000", "office@example.com"
        await s.commit()
    reply = {"found": False, "answer": "", "sources": [], "distress": False}

    async def ask_json(_client, **_kw):
        if reply.get("refuse"):
            raise ProviderRefused("no")
        return reply, {"prompt_tokens": 1, "completion_tokens": 1}
    monkeypatch.setattr(ai, "ask_json", ask_json)
    for change, status in (({}, "not_found"), ({"distress": True}, "distress"), ({"refuse": True}, "declined")):
        reply.update(change)
        r = (await client.post(ASK, json=_body(inst, course), headers=h["stu"])).json()
        assert (r["status"], r["answer"], r["sources"]) == (status, "", [])
    seen = (await client.get(f"/student/chat?institution_id={inst.id}", headers=h["stu"])).json()
    assert seen["contact"] == {"name": inst.name, "phone": "+91 80 0000 0000", "email": "office@example.com"}


async def test_an_exam_closes_new_questions_and_old_chats(client, factory, sessionmaker, storage_root, ai):  # noqa: F811
    inst, course, _, h, _ = await _ready(client, factory, sessionmaker)
    body = _body(inst, course)
    thread = (await client.post(ASK, json=body, headers=h["stu"])).json()["thread_id"]
    await _lock(sessionmaker, inst, course)
    calls = len(ai.sent)
    for r in (
        await client.post(ASK, json=_body(inst, course, thread_id=thread), headers=h["stu"]),
        await client.post(ASK, json=body, headers=h["stu"]),  # a saved answer cannot be fetched by sending again
        await client.get(f"/student/chat/threads/{thread}", headers=h["stu"]),
    ):
        assert r.status_code == 409 and r.json()["locked_until"] and "answer" not in r.json()
    assert len(ai.sent) == calls
    assert (await client.get(f"/student/chat/threads?institution_id={inst.id}", headers=h["stu"])).json() == []
    assert (await client.delete(f"/student/chat/threads/{thread}", headers=h["stu"])).status_code == 204


async def test_exam_starting_while_the_ai_answers_hides_the_answer(client, factory, sessionmaker, storage_root, ai, monkeypatch):  # noqa: F811
    inst, course, _, h, _ = await _ready(client, factory, sessionmaker)
    plain = ai.ask_json

    async def slow(c, **kw):
        await _lock(sessionmaker, inst, course)
        return await plain(c, **kw)
    monkeypatch.setattr(ai, "ask_json", slow)
    r = await client.post(ASK, json=_body(inst, course), headers=h["stu"])
    assert r.status_code == 409 and set(r.json()) == {"detail", "locked_until"}
    async with sessionmaker() as s:
        turn = await s.scalar(select(ChatTurn))
        assert turn.status == "answered"  # there after the exam
        for exam in await s.scalars(select(Exam)):
            exam.status = "closed"
        await s.commit()
    r = await client.get(f"/student/chat/threads/{turn.thread_id}", headers=h["stu"])
    assert r.json()["turns"][0]["answer"]


async def test_only_ones_own_courses_college_and_chats(client, factory, sessionmaker, storage_root, ai):  # noqa: F811
    inst, course, _, h, _ = await _ready(client, factory, sessionmaker)
    inst2, course2, _, h2, _ = await _ready(client, factory, sessionmaker, "LIN", priced=False)
    thread = (await client.post(ASK, json=_body(inst, course), headers=h["stu"])).json()["thread_id"]
    n = len(ai.sent)
    # Another college's course, student or chat; staff; a dropped registration.
    assert (await client.post(ASK, json=_body(inst2, course2), headers=h["stu"])).status_code == 403
    assert (await client.post(ASK, json=_body(inst, course2), headers=h["stu"])).status_code == 404
    assert (await client.post(ASK, json=_body(inst2, course2, thread_id=thread), headers=h2["stu"])).status_code == 404
    await _student(factory, sessionmaker, inst, course, "limx")
    same_course = await _login(client, "limx_stu@example.com")
    for who in (h2["stu"], same_course, h["fac"], h["admin"]):
        assert (await client.get(f"/student/chat/threads/{thread}", headers=who)).status_code == 404
        assert (await client.delete(f"/student/chat/threads/{thread}", headers=who)).status_code == 404
    assert (await client.post(ASK, json=_body(inst, course, thread_id=thread), headers=same_course)).status_code == 404
    assert (await client.get(f"/student/chat/threads?institution_id={inst.id}", headers=same_course)).json() == []
    for who in (h["fac"], h["admin"]):
        assert (await client.post(ASK, json=_body(inst, course), headers=who)).status_code == 403
    await _student(factory, sessionmaker, inst, course, "limy", status="inactive")
    dropped = await _login(client, "limy_stu@example.com")
    assert (await client.post(ASK, json=_body(inst, course), headers=dropped)).status_code == 404
    assert len(ai.sent) == n
    # Turned off: closed for everyone, but a student can still delete.
    await _turn(client, inst, h["admin"], False)
    assert (await client.post(ASK, json=_body(inst, course), headers=h["stu"])).status_code == 404
    assert (await client.get(f"/student/chat/threads/{thread}", headers=h["stu"])).status_code == 404
    assert (await client.delete(f"/student/chat/threads/{thread}", headers=h["stu"])).status_code == 204


async def test_deleting_a_chat_does_not_give_questions_back(client, factory, sessionmaker, storage_root, ai):  # noqa: F811
    inst, course, _, h, stu = await _ready(client, factory, sessionmaker)
    thread = (await client.post(ASK, json=_body(inst, course), headers=h["stu"])).json()["thread_id"]
    assert (await client.delete(f"/student/chat/threads/{thread}", headers=h["stu"])).status_code == 204
    async with sessionmaker() as s:
        assert await s.scalar(select(func.count()).select_from(ChatTurn)) == 0
        assert (await chat_budget_service.student_status(s, inst.id, stu))["questions_left"] == 19
        assert (await s.scalar(select(ChatUsage))).questions == 1


async def test_bad_questions_are_refused_without_repeating_them(client, factory, sessionmaker, storage_root, ai):  # noqa: F811
    inst, course, _, h, _ = await _ready(client, factory, sessionmaker)
    for bad in ({"question": "  "}, {"question": "x" * 1001}, {"client_id": "no spaces"}):
        r = await client.post(ASK, json={**_body(inst, course), **bad}, headers=h["stu"])
        assert r.status_code == 422
    assert ai.sent == []


async def test_scheduler_frees_stuck_questions_and_deletes_old_chats(client, factory, sessionmaker, storage_root, ai):  # noqa: F811
    inst, course, _, h, stu = await _ready(client, factory, sessionmaker)
    body = _body(inst, course)
    await client.post(ASK, json=body, headers=h["stu"])
    async with sessionmaker() as s:
        (await s.scalar(select(ChatTurn))).status = "pending"
        await s.commit()
    assert (await client.post(ASK, json=body, headers=h["stu"])).status_code == 409
    now = datetime.now(timezone.utc)
    assert await chat_thread_service.sweep(sessionmaker, now + timedelta(minutes=6)) == 0
    async with sessionmaker() as s:
        assert (await s.scalar(select(ChatTurn))).status == "failed"
    assert await chat_thread_service.sweep(sessionmaker, now + timedelta(days=89)) == 0
    assert await chat_thread_service.sweep(sessionmaker, now + timedelta(days=91)) == 1
    async with sessionmaker() as s:
        assert await s.scalar(select(func.count()).select_from(ChatTurn)) == 0


PG_URL = os.getenv("PG_TEST_DATABASE_URL")


@pytest.mark.skipif(not PG_URL, reason="set PG_TEST_DATABASE_URL to a migrated PostgreSQL DB")
async def test_the_same_question_sent_at_once_is_answered_once(ai):  # noqa: F811
    """New question, then a retry of a failed one: one AI call each."""
    provider = ChatAi(own_key=True, delay=0.2)
    chat_budget_service.get_provider = lambda: provider  # the ai fixture restores it
    engine = create_async_engine(PG_URL, pool_size=5)
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    tag = uuid.uuid4().hex[:10]
    async with maker() as s:
        inst = Institution(name=tag, code=f"C{tag}", status="active", time_zone="Asia/Kolkata", chat_allowed=True)
        user = User(full_name="Synthetic", email=f"{tag}@example.com", hashed_password="x", status="active")
        s.add_all([inst, user])
        await s.flush()
        course = Course(institution_id=inst.id, name="OS", code="CS1")
        s.add_all([course, ChatSettings(institution_id=inst.id, enabled=True)])
        await s.flush()
        off = CourseOffering(institution_id=inst.id, course_id=course.id, name="OS")
        doc = Document(institution_id=inst.id, course_id=course.id, title="Notes", filename="n.txt",
                       content_type="text/plain", size_bytes=1, text_status="ready", shared_with_students=True)
        s.add_all([off, doc])
        await s.flush()
        s.add_all([
            CourseRegistration(institution_id=inst.id, offering_id=off.id, student_user_id=user.id, status="active"),
            DocumentSection(document_id=doc.id, position=0, label="Page 1", text="A deadlock needs circular wait.", char_count=31),
        ])
        await s.commit()
    me = SimpleNamespace(id=user.id, roles_by_institution={inst.id: ["student"]})

    async def one():
        async with maker() as s:
            try:
                r = await chat_thread_service.ask(s, me, institution_id=inst.id, course_id=course.id,
                                                  question="What is a deadlock?", client_id=tag)
                return r.turn["status"]
            except AuthError as exc:
                return exc.status_code

    async def counts():
        async with maker() as s:
            return [await s.scalar(select(func.count()).select_from(m).where(m.user_id == user.id))
                    for m in (ChatThread, ChatTurn, ChatCharge)]

    try:
        assert sorted(await asyncio.gather(*(one() for _ in range(4))), key=str) == [409, 409, 409, "answered"]
        assert len(provider.sent) == 1 and await counts() == [1, 1, 1]
        async with maker() as s:
            (await s.scalar(select(ChatTurn).where(ChatTurn.user_id == user.id))).status = "failed"
            await s.commit()
        again = await asyncio.gather(*(one() for _ in range(4)))
        assert again.count("answered") == 1 and again.count(409) == 3 and len(provider.sent) == 2
    finally:
        async with maker() as s:
            await s.delete(await s.get(Institution, inst.id))
            await s.delete(await s.get(User, user.id))
            await s.commit()
        await engine.dispose()


async def test_the_app_can_say_who_receives_a_question(client, factory, sessionmaker, storage_root, ai, monkeypatch):  # noqa: F811
    """US-80 (B7): the company's name, or null; never an error or the key."""
    inst, _, _, h, _ = await _ready(client, factory, sessionmaker)

    async def named():
        r = await client.get(f"/student/chat?institution_id={inst.id}", headers=h["stu"])
        assert r.status_code == 200, r.text
        return r.json()["provider"]

    for name, shown in (("claude", "Anthropic"), ("openai", "OpenAI"), ("nvidia", "NVIDIA"), ("mock", None)):
        monkeypatch.setattr(ai, "name", name, raising=False)
        assert await named() == shown

    async def no_key(*_):
        raise AuthError("No key", 503)

    monkeypatch.setattr(chat_budget_service, "provider_for", no_key)
    assert await named() is None

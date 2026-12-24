"""US-63: what the chatbot may cost, and who sees what it cost."""
from __future__ import annotations

import asyncio
import os
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.ai.answering import Source, answer_question, most_tokens
from app.ai.base import ProviderError
from app.ai.mock import MockProvider
from app.ai.openai import OpenAiProvider
from app.config import get_settings
from app.models import (
    AiModelPrice, AiMonthlySpend, AuditEvent, ChatCharge, ChatUsage, Course, Document, DocumentSection, GenerationJob, Institution, User,
)
from app.services import ai_budget_service, ai_key_service, chat_answer_service, chat_budget_service, chat_search
from app.services.auth_service import AuthError
from tests.test_ai_generic_generation import _login
from tests.test_chat_sharing import YES, _turn, _world, storage_root  # noqa: F401  (fixture)

# Rs 1 per 1,000 output tokens: 6,000 held per question = Rs 6; 1,000 used = Rs 1.
PRICE = Decimal("1000")


class ChatAi(MockProvider):
    name, model, label, billable = "chatty", "chat-1", "Chatty", True

    def __init__(self, own_key=False, fail=None, delay=0, model="chat-1"):
        self.own_key, self.fail, self.delay, self.model, self.sent = own_key, fail, delay, model, []

    async def ask_json(self, client, **kw):
        self.sent.append(kw["user"])
        await asyncio.sleep(self.delay)
        if self.fail and len(self.sent) >= self.fail:
            raise ProviderError("Chatty is down")
        reply, _ = await super().ask_json(client, **kw)
        return reply, {"prompt_tokens": 0, "completion_tokens": 1000}


@pytest.fixture
def ai(monkeypatch):
    provider = ChatAi()
    monkeypatch.setattr(get_settings(), "chat_enabled", True)
    monkeypatch.setattr(chat_budget_service, "get_provider", lambda: provider)
    return provider


async def _ready(client, factory, sessionmaker, code="LIM", budget="100", priced=True):
    """A college with the chatbot on and one shared document."""
    inst, course_id, doc, h, share = await _world(client, factory, sessionmaker, code)
    assert (await client.put(share, json=YES, headers=h["fac"])).status_code == 200
    await _turn(client, inst, h["admin"])
    async with sessionmaker() as s:
        (await s.get(Institution, inst.id)).ai_monthly_budget_inr = Decimal(budget)
        if priced:
            s.add(AiModelPrice(provider="chatty", model="chat-1", input_inr_per_million=Decimal("0"),
                               output_inr_per_million=PRICE))
        await s.commit()
        stu = await s.scalar(select(User.id).where(User.email == f"{code.lower()}_stu@example.com"))
    return inst, course_id, doc["id"], h, stu


async def _ask(sessionmaker, course_id, doc, user, **kw):
    async with sessionmaker() as s:
        return await chat_answer_service.ask(
            s, course=await s.get(Course, course_id), user_id=user, question="What is a deadlock?",
            document_ids=[doc], **kw)


async def _month(sessionmaker, inst) -> AiMonthlySpend | None:
    async with sessionmaker() as s:
        return await s.scalar(select(AiMonthlySpend).where(AiMonthlySpend.institution_id == inst.id))


async def _limits(client, inst, h, **kw):
    body = {"daily_limit": 20, "budget_percent": 30, "monthly_questions": 2000, **kw}
    return await client.put(f"/institutions/{inst.id}/chat/limits", json=body, headers=h["admin"])


def _money(row):
    return row.spent_inr, row.reserved_inr, row.chat_spent_inr, row.chat_reserved_inr


async def test_daily_limit_refuses_with_the_reset_time_and_costs_nothing(client, factory, sessionmaker, storage_root, ai):  # noqa: F811
    inst, course, doc, h, stu = await _ready(client, factory, sessionmaker)
    assert (await _limits(client, inst, h, daily_limit=2)).status_code == 200
    for _ in range(2):
        r = await _ask(sessionmaker, course, doc, stu)
        assert r.answer.status == "answered" and r.answer.cited
    sent, before = len(ai.sent), _money(await _month(sessionmaker, inst))
    with pytest.raises(AuthError) as err:
        await _ask(sessionmaker, course, doc, stu)
    assert err.value.status_code == 429 and "2 questions today" in err.value.message
    zone = ZoneInfo(inst.time_zone)
    reset = err.value.resets_at.astimezone(zone)
    assert (reset.hour, reset.minute) == (0, 0)
    assert reset.date() == datetime.now(zone).date() + timedelta(days=1)
    assert len(ai.sent) == sent and _money(await _month(sessionmaker, inst)) == before

    seen = (await client.get(f"/student/chat?institution_id={inst.id}", headers=h["stu"])).json()
    assert (seen["daily_limit"], seen["questions_left"]) == (2, 0)
    assert datetime.fromisoformat(seen["resets_at"]) == err.value.resets_at
    # Another student is not affected, and yesterday's questions do not count.
    other = await factory.user(email="lim_other_stu@example.com")
    await _ask(sessionmaker, course, doc, other.id)
    async with sessionmaker() as s:
        for c in await s.scalars(select(ChatCharge).where(ChatCharge.user_id == stu)):
            c.day -= timedelta(days=1)
        await s.commit()
    await _ask(sessionmaker, course, doc, stu)


async def test_chatbot_stops_at_its_share_while_faculty_still_generate(client, factory, sessionmaker, storage_root, ai):  # noqa: F811
    inst, course, doc, h, stu = await _ready(client, factory, sessionmaker, budget="25")  # share: Rs 7.50
    await _ask(sessionmaker, course, doc, stu)  # Rs 1 spent; Rs 6 fits in the Rs 6.50 left
    row = await _month(sessionmaker, inst)
    assert _money(row) == (1, 0, 1, 0) and row.job_count == 0
    await _ask(sessionmaker, course, doc, stu)
    with pytest.raises(AuthError) as err:
        await _ask(sessionmaker, course, doc, stu)
    assert (err.value.status_code, err.value.message) == (403, chat_budget_service.MONTH_MSG)
    status = (await client.get(f"/institutions/{inst.id}/chat/settings", headers=h["admin"])).json()["month"]
    assert (status["paused"], status["spent_inr"], status["share_inr"], status["questions"]) == ("share", "2.00", "7.50", 2)
    async with sessionmaker() as s:
        held = await ai_budget_service.reserve(s, institution_id=inst.id, provider=ChatAi(), count=20)
        assert held[1] == Decimal("8")
        await s.rollback()


async def test_the_whole_budget_also_stops_it(client, factory, sessionmaker, storage_root, ai):  # noqa: F811
    inst, course, doc, h, stu = await _ready(client, factory, sessionmaker)
    async with sessionmaker() as s:
        row = await ai_budget_service._spend_row(s, inst.id, ai_budget_service.month_start(inst.time_zone))
        row.spent_inr = Decimal("95")
        await s.commit()
    with pytest.raises(AuthError) as err:
        await _ask(sessionmaker, course, doc, stu)
    assert err.value.status_code == 403 and ai.sent == []
    r = await client.get(f"/institutions/{inst.id}/chat/settings", headers=h["admin"])
    assert r.json()["month"]["paused"] == "budget"


async def test_a_model_without_a_price_pauses_it(client, factory, sessionmaker, storage_root, ai):  # noqa: F811
    inst, course, doc, h, stu = await _ready(client, factory, sessionmaker, priced=False)
    with pytest.raises(AuthError) as err:
        await _ask(sessionmaker, course, doc, stu)
    assert err.value.status_code == 503 and ai.sent == []
    r = await client.get(f"/institutions/{inst.id}/chat/settings", headers=h["admin"])
    assert r.json()["month"]["paused"] == "no_price"


async def test_own_key_is_used_and_limited_by_questions_not_money(client, factory, sessionmaker, storage_root, ai, monkeypatch):  # noqa: F811
    inst, course, doc, h, stu = await _ready(client, factory, sessionmaker, budget="0", priced=False)
    monkeypatch.setattr(get_settings(), "ai_keys_secret", "k" * 40)
    own = ChatAi()
    models = []
    monkeypatch.setattr(ai_key_service, "build_provider", lambda name, key, model: models.append(model) or own)
    r = await client.put(f"/institutions/{inst.id}/ai/keys/claude", headers=h["admin"], json={
        "api_key": "sk-example-only-000000", "model": "big-model", "chat_model": "small-model", "in_use": True})
    assert r.status_code == 200 and r.json()["chat_model"] == "small-model"
    await _limits(client, inst, h, monthly_questions=1)
    await _ask(sessionmaker, course, doc, stu)
    assert own.sent and not ai.sent and set(models) == {"small-model"}
    assert _money(await _month(sessionmaker, inst)) == (0, 0, 0, 0)
    with pytest.raises(AuthError) as err:
        await _ask(sessionmaker, course, doc, stu)
    assert (err.value.status_code, err.value.message) == (403, chat_budget_service.MONTH_MSG)
    month = (await client.get(f"/institutions/{inst.id}/chat/settings", headers=h["admin"])).json()["month"]
    assert (month["own_key"], month["paused"], month["questions"]) == (True, "questions", 1)

    # Question generation keeps its own model; leaving chat_model out keeps it.
    async with sessionmaker() as s:
        await ai_key_service.resolve(s, inst.id)
    assert models[-1] == "big-model"
    keep = {"model": "big-model", "in_use": True}
    url = f"/institutions/{inst.id}/ai/keys/claude"
    assert (await client.put(url, headers=h["admin"], json=keep)).json()["chat_model"] == "small-model"
    assert (await client.put(url, headers=h["admin"], json={**keep, "chat_model": ""})).json()["chat_model"] is None
    assert (await client.put(url, headers=h["admin"], json={**keep, "chat_model": "no spaces"})).status_code == 422


async def test_a_failed_question_does_not_count_but_used_tokens_do(client, factory, sessionmaker, storage_root, ai, monkeypatch):  # noqa: F811
    inst, course, doc, _, stu = await _ready(client, factory, sessionmaker)
    ai.fail = 1
    with pytest.raises(ProviderError):
        await _ask(sessionmaker, course, doc, stu)
    assert _money(await _month(sessionmaker, inst)) == (0, 0, 0, 0)

    # Too large to send whole: the first call works, the second fails.
    async def pages(*_a, **_k):
        return [Source(1, "Notes", "Page 1", "Deadlock.")]
    monkeypatch.setattr(chat_search, "MAX_CHARS", 1)
    monkeypatch.setattr(chat_search, "find_pages", pages)
    ai.fail = 3  # calls are counted from the first question
    with pytest.raises(ProviderError):
        await _ask(sessionmaker, course, doc, stu)
    assert _money(await _month(sessionmaker, inst)) == (1, 0, 1, 0)
    async with sessionmaker() as s:
        assert (await chat_budget_service.student_status(s, inst.id, stu))["questions_left"] == 20
        use = await s.scalar(select(ChatUsage))
        assert (use.questions, use.cost_inr) == (0, 1)
    ai.fail = None

    # Any other error also gives the money back.
    async def broken(*_a, **_k):
        raise RuntimeError("search broke")
    monkeypatch.setattr(chat_search, "find_pages", broken)
    with pytest.raises(RuntimeError):
        await _ask(sessionmaker, course, doc, stu)
    assert (await _month(sessionmaker, inst)).reserved_inr == 0
    assert chat_answer_service._running == 0


async def test_busy_server_refuses_before_holding_money(client, factory, sessionmaker, storage_root, ai, monkeypatch):  # noqa: F811
    inst, course, doc, _, stu = await _ready(client, factory, sessionmaker)
    monkeypatch.setattr(chat_answer_service, "MAX_AT_ONCE", 0)
    with pytest.raises(AuthError) as err:
        await _ask(sessionmaker, course, doc, stu)
    assert err.value.status_code == 503 and await _month(sessionmaker, inst) is None


async def test_scheduler_frees_cut_off_questions_and_forgets_old_ones(client, factory, sessionmaker, storage_root, ai):  # noqa: F811
    inst, course, doc, _, stu = await _ready(client, factory, sessionmaker)
    await _ask(sessionmaker, course, doc, stu)
    async with sessionmaker() as s:
        await chat_budget_service.reserve(
            s, institution_id=inst.id, user_id=stu, course_id=course, provider=ai, tokens=(0, 6000))
        await s.commit()
    assert _money(await _month(sessionmaker, inst)) == (1, 6, 1, 6)
    now = datetime.now(timezone.utc)
    assert await chat_budget_service.sweep(sessionmaker, now + timedelta(minutes=4)) == 0
    assert await chat_budget_service.sweep(sessionmaker, now + timedelta(minutes=6)) == 1
    assert _money(await _month(sessionmaker, inst)) == (1, 0, 1, 0)
    async with sessionmaker() as s:
        assert (await chat_budget_service.student_status(s, inst.id, stu))["questions_left"] == 19
        event = await s.scalar(select(AuditEvent).where(AuditEvent.event_type == "ai.reservation_released"))
        assert event.detail["reserved_inr"] == "6.00" and event.actor_user_id is None
    await chat_budget_service.sweep(sessionmaker, now + timedelta(days=8))
    async with sessionmaker() as s:
        assert await s.scalar(select(func.count()).select_from(ChatCharge)) == 0
        assert (await s.scalar(select(ChatUsage))).questions == 1


async def test_usage_report_keeps_the_chatbot_apart_and_names_no_student(client, factory, sessionmaker, storage_root, ai):  # noqa: F811
    inst, course, doc, h, stu = await _ready(client, factory, sessionmaker)
    await _ask(sessionmaker, course, doc, stu)
    await _ask(sessionmaker, course, doc, stu)
    r = await client.get(f"/institutions/{inst.id}/ai/usage", headers=h["admin"])
    body = r.json()
    assert body["chatbot"] == {"questions": 2, "spent_inr": "2.00", "by_course": [
        {"course_id": course, "code": "CS301", "name": "Operating Systems", "questions": 2, "spent_inr": "2.00"}]}
    assert body["by_course"] == [] and body["by_faculty"] == []
    assert (body["current"]["spent_inr"], body["history"][-1]["chat_inr"], body["history"][-1]["job_count"]) == ("2.00", "2.00", 0)
    async with sessionmaker() as s:
        assert await s.scalar(select(func.count()).select_from(GenerationJob)) == 0
        student = await s.get(User, stu)
    assert student.full_name not in r.text and student.email not in r.text


async def test_reaching_80_percent_warns_once(client, factory, sessionmaker, storage_root, ai):  # noqa: F811
    inst, course, doc, h, stu = await _ready(client, factory, sessionmaker)
    await _limits(client, inst, h, budget_percent=100)
    warned = []
    for spent in ("50", "79", "85"):  # Rs 1 more each time, of Rs 100
        async with sessionmaker() as s:
            row = await ai_budget_service._spend_row(s, inst.id, ai_budget_service.month_start(inst.time_zone))
            row.spent_inr = Decimal(spent)
            await s.commit()
        warned.append((await _ask(sessionmaker, course, doc, stu)).warning_due)
    assert warned == [False, True, False]


async def test_only_the_college_admin_sets_the_limits(client, factory, sessionmaker, storage_root, ai):  # noqa: F811
    inst, _, _, h, _ = await _ready(client, factory, sessionmaker)
    url, good = f"/institutions/{inst.id}/chat/limits", {"daily_limit": 5, "budget_percent": 40, "monthly_questions": 100}
    for who in (h["fac"], h["stu"]):
        assert (await client.put(url, json=good, headers=who)).status_code == 403
    for bad in ({"daily_limit": 0}, {"daily_limit": 201}, {"budget_percent": 101}, {"monthly_questions": 0}):
        assert (await _limits(client, inst, h, **bad)).status_code == 422
    r = await client.put(url, json=good, headers=h["admin"])
    assert r.json()["limits"] == good and r.json()["enabled"] is True
    async with sessionmaker() as s:
        event = await s.scalar(select(AuditEvent).where(AuditEvent.event_type == "chat.limits_changed"))
        assert event.detail["new"] == good and event.detail["previous"]["daily_limit"] == 20


async def test_faculty_can_try_it(client, factory, sessionmaker, storage_root, ai):  # noqa: F811
    inst, course, doc, h, stu = await _ready(client, factory, sessionmaker)
    await _turn(client, inst, h["admin"], False)  # works before students have it
    url = f"/institutions/{inst.id}/courses/{course}/chat/try"
    await _limits(client, inst, h, daily_limit=1)
    for _ in range(2):  # the daily limit is for students
        r = await client.post(url, json={"question": " What is a deadlock? "}, headers=h["fac"])
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "answered" and r.json()["sources"]
    assert (await _month(sessionmaker, inst)).chat_spent_inr == 2
    assert "@example.com" not in "".join(ai.sent)
    assert (await client.post(url, json={"question": "Why?"}, headers=h["stu"])).status_code == 403
    other = await _login(client, "lim_other@example.com")
    assert (await client.post(url, json={"question": "Why?"}, headers=other)).status_code == 403
    for bad in ("  ", "x" * 1001):
        assert (await client.post(url, json={"question": bad}, headers=h["fac"])).status_code == 422
    ai.fail = 1
    r = await client.post(url, json={"question": "Why?"}, headers=h["fac"])
    assert (r.status_code, r.json()["detail"]) == (503, "Chatty is down")
    share = f"/institutions/{inst.id}/courses/{course}/syllabus/{doc}/sharing"
    await client.put(share, json={"shared": False}, headers=h["fac"])
    assert (await client.post(url, json={"question": "Why?"}, headers=h["fac"])).status_code == 409


async def test_hold_covers_the_largest_answer():
    assert most_tokens(MockProvider(), 24_000)[1] == 6000
    assert most_tokens(OpenAiProvider("k" * 20, "m"), 24_000)[1] == 12_000  # its limit is doubled
    talk = [("q" * 5000, "a" * 5000)] * 9
    assert most_tokens(MockProvider(), 0, talk)[0] < most_tokens(MockProvider(), 0)[0] + 9001


async def test_demo_ai_quotes_the_page():
    async def search(terms):
        assert "deadlock" in terms
        return [Source(1, "Notes", "Page 1", "Deadlock needs circular wait.")]
    a = await answer_question(MockProvider(), course="CS", question="What is deadlock?", search=search)
    assert a.text == "[Demo] Deadlock needs circular wait." and a.cited[0].label == "Page 1"


PG_URL = os.getenv("PG_TEST_DATABASE_URL")


@pytest.mark.skipif(not PG_URL, reason="set PG_TEST_DATABASE_URL to a migrated PostgreSQL DB")
async def test_no_database_connection_is_held_while_the_ai_works(monkeypatch):
    engine = create_async_engine(PG_URL, pool_size=1, max_overflow=0)
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    in_use = []

    class Watching(ChatAi):
        async def ask_json(self, client, **kw):
            in_use.append(engine.pool.checkedout())
            return await super().ask_json(client, **kw)

    ai = Watching(own_key=True)
    monkeypatch.setattr(chat_budget_service, "get_provider", lambda: ai)
    monkeypatch.setattr(chat_search, "MAX_CHARS", 60)  # too much to send whole, so it searches
    tag = uuid.uuid4().hex[:10]
    async with maker() as s:
        inst = Institution(name=tag, code=f"C{tag}", status="active", time_zone="Asia/Kolkata")
        user = User(full_name="Synthetic", email=f"{tag}@example.com", hashed_password="x", status="active")
        s.add_all([inst, user])
        await s.flush()
        course = Course(institution_id=inst.id, name="OS", code="CS1")
        s.add(course)
        await s.flush()
        doc = Document(institution_id=inst.id, course_id=course.id, title="Notes", filename="n.txt",
                       content_type="text/plain", size_bytes=1, text_status="ready")
        s.add(doc)
        await s.flush()
        for i, body in enumerate(("Paging splits memory into frames of equal size.", "A deadlock needs circular wait.")):
            s.add(DocumentSection(document_id=doc.id, position=i, label=f"Page {i + 1}", text=body, char_count=len(body)))
        await s.commit()
    try:
        async with maker() as s:
            r = await chat_answer_service.ask(
                s, course=course, user_id=user.id, question="What is a deadlock?", document_ids=[doc.id])
        assert [c.label for c in r.answer.cited] == ["Page 2"]
        assert in_use == [0, 0]
    finally:
        async with maker() as s:
            await s.delete(await s.get(Institution, inst.id))
            await s.delete(await s.get(User, user.id))
            await s.commit()
        await engine.dispose()


@pytest.mark.skipif(not PG_URL, reason="set PG_TEST_DATABASE_URL to a migrated PostgreSQL DB")
@pytest.mark.parametrize("limits, budget, own, users, allowed", [
    ({}, "50", False, 5, 2),  # share Rs 15, Rs 6 held each
    ({"daily_limit": 2}, "1000", False, 1, 2),
    ({"monthly_questions": 3}, "0", True, 5, 3),
])
async def test_parallel_questions_cannot_pass_a_limit(limits, budget, own, users, allowed):
    from app.models import ChatSettings

    engines = [create_async_engine(PG_URL, pool_size=5) for _ in range(2)]
    makers = [async_sessionmaker(e, class_=AsyncSession, expire_on_commit=False) for e in engines]
    tag = uuid.uuid4().hex[:10]
    ai = ChatAi(own_key=own, model=f"m-{tag}")
    async with makers[0]() as s:
        inst = Institution(name=tag, code=f"C{tag}", status="active", time_zone="Asia/Kolkata",
                           ai_monthly_budget_inr=Decimal(budget))
        people = [User(full_name="Synthetic", email=f"{tag}-{i}@example.com", hashed_password="x", status="active")
                  for i in range(users)]
        s.add_all([inst, *people, AiModelPrice(provider="chatty", model=ai.model, input_inr_per_million=Decimal("0"),
                                               output_inr_per_million=PRICE)])
        await s.flush()
        course = Course(institution_id=inst.id, name="OS", code="CS1")
        s.add_all([course, ChatSettings(institution_id=inst.id, enabled=True, **limits)])
        await s.commit()

    async def one(i):
        async with makers[i % 2]() as s:
            try:
                charge = await chat_budget_service.reserve(
                    s, institution_id=inst.id, user_id=people[i % users].id, course_id=course.id,
                    provider=ai, tokens=(0, 6000))
                await s.commit()
            except AuthError:
                await s.rollback()
                return None
        return charge.id

    try:
        held = [c for c in await asyncio.gather(*(one(i) for i in range(5))) if c]
        assert len(held) == allowed

        async def done(i, charge_id):
            async with makers[i % 2]() as s:
                await chat_budget_service.settle(s, charge_id, {"completion_tokens": 1000}, answered=True)
                await s.commit()

        await asyncio.gather(*(done(i, c) for i, c in enumerate(held)))
        async with makers[0]() as s:
            row = await s.scalar(select(AiMonthlySpend).where(AiMonthlySpend.institution_id == inst.id))
            spent = 0 if own else allowed
            assert _money(row) == (spent, 0, spent, 0)
            assert (await s.scalar(select(ChatUsage).where(ChatUsage.institution_id == inst.id))).questions == allowed
    finally:
        async with makers[0]() as s:
            await s.delete(await s.get(Institution, inst.id))
            for p in people:
                await s.delete(await s.get(User, p.id))
            await s.commit()
        for e in engines:
            await e.dispose()

"""US-136: questions from whole chapters, part by part."""
from __future__ import annotations

import asyncio
import os
import uuid
from collections import Counter
from decimal import Decimal

import pytest
import pytest_asyncio
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.ai.base import GenerationResult, ProviderError
from app.config import get_settings
from app.models import (
    AiModelPrice, AiMonthlySpend, AuditEvent, Course, Document, DocumentSection, GenerationJob, Institution, Question,
    QuestionVersion, User,
)
from app.schemas import CurrentUser
from app.schemas_ai import GenerationRequest
from app.services import chapter_service, generation_queue as queue
from app.services.chapter_service import share, turn
from tests.test_ai_generic_generation import _login
from tests.test_syllabus import Recording, _chapter, _setup, make_pdf, storage_root  # noqa: F401

LONG = "Paging moves pages between memory and disk. " * 5  # about 220 characters


def book(no: int, pages: int) -> bytes:
    return make_pdf([f"Chapter {no} page {i}. {LONG}" for i in range(1, pages + 1)])


class Priced(Recording):
    """Rs 1 per output token; ``broken`` parts fail, ``repeat`` gives old questions."""

    name, model, billable = "priced", "priced-1", True

    def __init__(self) -> None:
        super().__init__()
        self.broken: str | None = None
        self.spoil = lambda spec, result: result

    async def generate(self, spec):
        if self.broken and any(self.broken in s["label"] for s in spec.sources):
            self.specs.append(spec)
            raise ProviderError("The AI is not reachable")
        result = await super().generate(spec)
        return self.spoil(spec, GenerationResult(result.candidates, self.model,
                                                 {"prompt_tokens": 0, "completion_tokens": spec.count}))


@pytest_asyncio.fixture
async def env(client, factory, sessionmaker, storage_root, monkeypatch):  # noqa: F811
    inst, fac, course_id = await _setup(factory, sessionmaker, "CPQ")
    monkeypatch.setattr(get_settings(), "ai_source_max_chars", 600)  # two pages in a part
    monkeypatch.setattr(get_settings(), "ai_retry_max", 0)
    client.queue_runs = False

    class E:
        pass

    e = E()
    e.inst, e.course_id, e.client, e.maker = inst, course_id, client, sessionmaker
    e.h = await _login(client, "cpq_fac@example.com")
    e.courses = f"/institutions/{inst.id}/courses/{course_id}/syllabus"
    e.base = f"/institutions/{inst.id}/ai"
    e.docs = []
    for no, pages in ((1, 4), (2, 6)):
        r = await _chapter(client, e.courses, e.h, no, book(no, pages))
        assert r.status_code == 201, r.text
        e.docs.append(r.json()["id"])
    e.ai = Priced()
    monkeypatch.setattr(queue, "get_provider", lambda: e.ai)
    async with sessionmaker() as s:
        (await s.get(Institution, inst.id)).ai_monthly_budget_inr = Decimal("100000")
        s.add(AiModelPrice(provider="priced", model="priced-1", input_inr_per_million=Decimal("0"),
                           output_inr_per_million=Decimal("1000000")))
        await s.commit()

    async def ask(expect=202, **more):
        body = {"question_type": "single_mcq", "count": 50, "document_ids": e.docs, **more}
        r = await client.post(f"{e.base}/generate", headers=e.h, json=body)
        assert r.status_code == expect, r.text
        return r.json()

    async def run(**more):
        asked = await ask(**more)
        await queue.drain(sessionmaker)
        return await e.job(asked["id"])

    async def job(i):
        return (await client.get(f"{e.base}/jobs/{i}", headers=e.h)).json()

    async def versions(*ids):
        async with sessionmaker() as s:
            return list((await s.scalars(select(QuestionVersion).where(
                QuestionVersion.generation_job_id.in_(ids)).order_by(QuestionVersion.id))).all())

    async def month():
        async with sessionmaker() as s:
            row = await s.scalar(select(AiMonthlySpend).where(AiMonthlySpend.institution_id == inst.id))
            return row.spent_inr, row.reserved_inr

    e.ask, e.run, e.job, e.versions, e.month = ask, run, job, versions, month
    return e


# --- cutting and sharing ------------------------------------------------------


def test_the_number_is_spread_over_the_parts_by_length():
    parts = share([("single_mcq", "medium", 100)], [600] * 10)
    assert [sum(n for *_, n in p) for p in parts] == [10] * 10
    # A short last part gets few; every question is asked for once.
    parts = share([("single_mcq", "easy", 60), ("numerical", "hard", 40)], [600, 600, 60])
    counts = [sum(n for *_, n in p) for p in parts]
    assert sum(counts) == 100 and counts[2] <= 10 and abs(counts[0] - counts[1]) <= 10
    assert {t for t, _, _ in parts[0]} == {t for t, _, _ in parts[1]} == {"single_mcq", "numerical"}
    # Fewer questions than parts: from all over the text, not only the beginning.
    parts = share([("single_mcq", "easy", 3)], [100] * 30)
    assert [i for i, p in enumerate(parts) if p] == [4, 14, 24]


@pytest.mark.parametrize("total,sizes", [(1, [10]), (7, [600, 1, 600]), (200, [12000] * 7), (200, [5] * 250)])
def test_no_question_is_lost(total, sizes):
    pieces = [("single_mcq", "easy", total)]
    if total > 3:
        pieces = [("single_mcq", "easy", total - 3), ("true_false", "hard", 3)]
    got = Counter()
    for part in share(pieces, sizes):
        for t, d, n in part:
            got[(t, d)] += n
    assert got == Counter({(t, d): n for t, d, n in pieces})


def test_further_rounds_end():
    state = {"total": 2, "first": 0, "done": 0, "step": 0, "gained": 0, "asked": 0, "limit": 30,
             "round": [["single_mcq", "easy", 20]], "left": [["single_mcq", "easy", 20]]}
    turns = []
    while (now := turn(state, [10, 10])) and len(turns) < 50:
        turns.append(now[0])
        n = sum(p[2] for p in now[1])
        state["asked"] += n
        state["step"] += 1
        if len(turns) <= 2:  # the first round brings one question each
            state["gained"] += 1
            state["left"] = [["single_mcq", "easy", state["left"][0][2] - 1]]
    assert turns[:2] == [0, 1] and state["asked"] <= 30 and len(turns) <= 4


# --- a request ----------------------------------------------------------------


async def test_all_questions_are_made_part_by_part_and_name_chapter_and_page(env):
    done = await env.run(count=100, course_id=env.course_id)
    assert (done["status"], done["stored_count"], done["partial"], done["error"]) == ("completed", 100, False, None)
    assert (done["parts_done"], done["parts_total"]) == (5, 5)
    assert done["breakdown"]["by_source"] == {"Chapter 1": 40, "Chapter 2": 60}
    # Never more text at once than the limit, and no part with two chapters.
    for spec in env.ai.specs:
        assert sum(len(s["text"]) for s in spec.sources) <= 600
        assert len({s["document_id"] for s in spec.sources}) == 1
    order = [spec.sources[0]["label"] for spec in env.ai.specs]
    assert order == ["Chapter 1, Page 1", "Chapter 1, Page 3", "Chapter 2, Page 1", "Chapter 2, Page 3",
                     "Chapter 2, Page 5"]
    versions = await env.versions(done["id"])
    assert len({v.text for v in versions}) == 100 and {v.status for v in versions} == {"in_review"}
    assert {(v.source_document_id, v.source_section[:9]) for v in versions} == {
        (env.docs[0], "Chapter 1"), (env.docs[1], "Chapter 2")}
    assert {v.source_section for v in versions} >= {"Chapter 1, Page 4", "Chapter 2, Page 6"}
    assert {v.course_id for v in versions} == {env.course_id}
    assert await env.month() == (Decimal("100"), Decimal("0"))


async def test_types_and_levels_over_all_parts(env):
    done = await env.run(count=None, question_type=None, mix=[
        {"question_type": "single_mcq", "count": 60}, {"question_type": "true_false", "count": 40}],
        difficulty_split={"easy": 50, "medium": 50, "hard": 0}, for_practice=True)
    assert done["breakdown"]["by_type"] == {"single_mcq": 60, "true_false": 40}
    assert done["breakdown"]["by_difficulty"] == {"easy": 50, "medium": 50}
    assert done["for_practice"] and not done["partial"]


async def test_duplicates_and_invalid_ones_are_replaced(env):
    def spoil(spec, result):
        if len(env.ai.specs) <= 5:  # the first round: one repeated, one without a source
            result.candidates[0]["text"] = "The same question every time?"
            result.candidates[1].pop("source")
        return result

    env.ai.spoil = spoil
    done = await env.run(count=50)
    assert (done["stored_count"], done["duplicate_count"], done["rejected_count"]) == (50, 4, 5)
    assert done["error"] is None and not done["partial"]
    # The AI is told what it has already written about this part.
    assert env.ai.specs[0].known == [] and len(env.ai.specs[5].known) >= 8
    assert await env.month() == (Decimal("59"), Decimal("0"))


async def test_the_chapter_cannot_give_that_many(env):
    env.ai.spoil = lambda spec, result: GenerationResult(
        [{**c, "text": f"Question {i % 3} of {spec.sources[0]['label']}"} for i, c in enumerate(result.candidates)],
        result.model, result.usage)
    done = await env.run(count=50)
    assert done["status"] == "completed" and done["partial"] and not done["can_retry"]
    assert done["stored_count"] == 15  # three from each part
    assert done["error"].startswith("15 of 50 questions were made. Further tries did not give more:")
    assert sum(s.count for s in env.ai.specs) <= 75  # never more than was held


async def test_a_failed_part_keeps_the_others_and_can_be_continued(env):
    env.ai.broken = "Chapter 2, Page 3"
    first = await env.run(count=50)
    assert (first["status"], first["partial"], first["can_retry"]) == ("completed", True, True)
    assert (first["stored_count"], first["parts_done"], first["parts_total"]) == (30, 3, 5)
    assert first["error"] == (
        "Part 4 of 5 (Chapter 2, Page 3 to Page 4) could not be made: The AI is not reachable. "
        "The 30 questions made before are kept.")
    assert len(env.ai.specs) == 4  # the part after it was not asked for
    assert await env.month() == (Decimal("30"), Decimal("0"))

    env.ai.broken, env.ai.specs = None, []
    r = await env.client.post(f"{env.base}/jobs/{first['id']}/retry", headers=env.h)
    assert r.status_code == 202, r.text
    assert (r.json()["requested_count"], r.json()["parts_done"]) == (20, 3)
    await queue.drain(env.maker)
    second = await env.job(r.json()["id"])
    assert (second["status"], second["stored_count"], second["parts_done"]) == ("completed", 20, 5)
    assert [s.sources[0]["label"] for s in env.ai.specs] == ["Chapter 2, Page 3", "Chapter 2, Page 5"]
    assert len({v.text for v in await env.versions(first["id"], second["id"])}) == 50
    # Only once.
    assert (await env.job(first["id"]))["can_retry"] is False
    r = await env.client.post(f"{env.base}/jobs/{first['id']}/retry", headers=env.h)
    assert r.status_code == 409


async def test_a_refused_retry_can_be_repeated(env):
    env.ai.broken = "Chapter 2, Page 3"
    first = await env.run(count=50)
    async with env.maker() as s:
        (await s.get(Institution, env.inst.id)).ai_monthly_budget_inr = Decimal("31")
        await s.commit()
    r = await env.client.post(f"{env.base}/jobs/{first['id']}/retry", headers=env.h)
    assert r.status_code == 403
    assert (await env.job(first["id"]))["can_retry"] is True


async def test_nothing_made_is_a_failure_that_starts_again(env):
    env.ai.broken = "Chapter 1, Page 1"
    failed = await env.run(count=50)
    assert (failed["status"], failed["stored_count"], failed["can_retry"]) == ("failed", 0, True)
    assert failed["error"].startswith("Part 1 of 5 (Chapter 1, Page 1 to Page 2) could not be made")
    assert await env.month() == (Decimal("0"), Decimal("0"))
    env.ai.broken = None
    r = await env.client.post(f"{env.base}/jobs/{failed['id']}/retry", headers=env.h)
    await queue.drain(env.maker)
    assert (await env.job(r.json()["id"]))["stored_count"] == 50


async def test_a_replaced_chapter_stops_the_request(env):
    env.ai.broken = "Chapter 2, Page 3"
    first = await env.run(count=50)
    async with env.maker() as s:
        await s.execute(delete(DocumentSection).where(
            DocumentSection.document_id == env.docs[1], DocumentSection.label == "Page 6"))
        await s.commit()
    r = await env.client.post(f"{env.base}/jobs/{first['id']}/retry", headers=env.h)
    assert r.status_code == 409 and r.json()["detail"] == chapter_service.CHANGED_MSG


# --- while it runs --------------------------------------------------------------


class Held(Priced):
    """Stops before a chosen call until told to go on."""

    def __init__(self, at: int) -> None:
        super().__init__()
        self.at, self.reached, self.go = at, asyncio.Event(), asyncio.Event()

    async def generate(self, spec):
        if len(self.specs) == self.at:
            self.reached.set()
            await self.go.wait()
        return await super().generate(spec)


async def _start(env, monkeypatch, at=2):
    # The tests' SQLite has one connection: no sign of life while questions are stored.
    watch, env.ai = queue._watch, Held(at)
    reached = env.ai.reached

    async def later(*args):
        await reached.wait()
        await watch(*args)

    monkeypatch.setattr(queue, "_watch", later)
    asked = await env.ask(count=50)
    assert (asked["parts_done"], asked["parts_total"]) == (0, 5)
    held = (await env.month())[1]
    job_id = await queue._claim(env.maker, "w1")
    task = asyncio.create_task(queue.work(env.maker, job_id, "w1"))
    await asyncio.wait_for(reached.wait(), 20)
    return job_id, task, held


async def test_progress_shows_the_parts_and_the_whole_cost_is_held(env, monkeypatch):
    job_id, task, held = await _start(env, monkeypatch)
    assert held >= 75  # 50 questions and the further tries
    now = await env.job(job_id)
    assert (now["status"], now["parts_done"], now["done_count"], now["stored_count"]) == ("running", 2, 20, 20)
    assert await env.month() == (Decimal("0"), held)
    env.ai.go.set()
    await task
    assert (await env.job(job_id))["stored_count"] == 50


async def test_cancelling_keeps_the_finished_parts(env, monkeypatch):
    monkeypatch.setattr(queue, "HEARTBEAT_SECONDS", 0.2)
    job_id, task, _ = await _start(env, monkeypatch)
    r = await env.client.post(f"{env.base}/jobs/{job_id}/cancel", headers=env.h)
    assert r.status_code == 200
    await asyncio.wait_for(task, 10)
    now = await env.job(job_id)
    assert (now["status"], now["stored_count"], now["can_retry"]) == ("cancelled", 20, True)
    assert len(await env.versions(job_id)) == 20
    assert await env.month() == (Decimal("20"), Decimal("0"))
    env.ai.go.set()
    r = await env.client.post(f"{env.base}/jobs/{job_id}/retry", headers=env.h)
    await queue.drain(env.maker)
    assert (await env.job(r.json()["id"]))["stored_count"] == 30


async def test_a_restart_goes_on_with_the_next_part(env, monkeypatch):
    job_id, task, _ = await _start(env, monkeypatch)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    now = await env.job(job_id)
    assert (now["status"], now["stored_count"], now["done_count"], now["parts_done"]) == ("pending", 20, 20, 2)
    env.ai = Priced()
    assert await queue.drain(env.maker) == 1
    now = await env.job(job_id)
    assert (now["status"], now["stored_count"], now["cost_inr"]) == ("completed", 50, "50.0000")
    assert env.ai.specs[0].sources[0]["label"] == "Chapter 2, Page 1" and len(env.ai.specs) == 3
    assert len({v.text for v in await env.versions(job_id)}) == 50


async def test_a_server_that_stops_twice_leaves_the_finished_parts(env, monkeypatch):
    job_id, task, _ = await _start(env, monkeypatch)
    async with env.maker() as s:
        (await s.get(GenerationJob, job_id)).restarts = 1
        await s.commit()
    from datetime import datetime, timedelta, timezone
    assert await queue.take_back(env.maker, datetime.now(timezone.utc) + timedelta(minutes=10)) == 1
    env.ai.go.set()
    await task  # the old worker stores nothing more
    now = await env.job(job_id)
    assert (now["status"], now["stored_count"], now["can_retry"]) == ("completed", 20, True)
    assert "stopped twice" in now["error"] and len(await env.versions(job_id)) == 20


# --- refusals ------------------------------------------------------------------


async def test_refusals(env, factory):
    assert "200" in str(await env.ask(422, count=201))
    r = await env.client.post(f"{env.base}/generate", headers=env.h, json={
        "question_type": "single_mcq", "count": 51})
    assert r.status_code == 400  # without chapters the limit is as before
    await env.ask(422, document_id=env.docs[0])
    await env.ask(422, document_ids=[])
    await env.ask(422, document_ids=[env.docs[0], 999999])
    scan = await _chapter(env.client, env.courses, env.h, 3, make_pdf(["", ""]))
    await env.ask(422, document_ids=[scan.json()["id"]])
    # Another faculty member, who does not teach this course.
    other = await _login(env.client, "cpq_other@example.com")
    r = await env.client.post(f"{env.base}/generate", headers=other, json={
        "question_type": "single_mcq", "count": 5, "document_ids": env.docs})
    assert r.status_code == 422
    async with env.maker() as s:
        (await s.get(Institution, env.inst.id)).ai_monthly_budget_inr = Decimal("60")
        assert await s.scalar(select(func.count(GenerationJob.id)).where(GenerationJob.kind == "questions")) == 0
        await s.commit()
    await env.ask(403, count=50)  # fits without the further tries only


async def test_another_colleges_chapter_and_the_shared_library(env, factory, sessionmaker):
    inst, _, course_id = await _setup(factory, sessionmaker, "CPX")
    h = await _login(env.client, "cpx_fac@example.com")
    r = await env.client.post(f"/institutions/{inst.id}/ai/generate", headers=h, json={
        "question_type": "single_mcq", "count": 5, "document_ids": env.docs})
    assert r.status_code == 422


def test_known_questions_are_data_in_the_prompt():
    from app.ai.base import GenerationSpec
    from app.ai.openai import OpenAiProvider
    spec = GenerationSpec("single_mcq", 5, sources=[{"code": "S1", "label": "Chapter 1, Page 1", "text": "Paging"}],
                          known=["What is paging?"])
    text = OpenAiProvider("k" * 20, "m")._messages(spec, 5, 1, 1)[1]["content"]
    assert "Do not write them again" in text and "<<<What is paging?>>>" in text


PG_URL = os.getenv("PG_TEST_DATABASE_URL")


@pytest.mark.skipif(not PG_URL, reason="set PG_TEST_DATABASE_URL to a migrated PostgreSQL DB")
async def test_restart_in_the_middle_on_postgres(monkeypatch):
    """With signs of life all the time, while questions are stored."""
    monkeypatch.setattr(queue, "HEARTBEAT_SECONDS", 0.005)
    monkeypatch.setattr(get_settings(), "ai_source_max_chars", 600)
    engine = create_async_engine(PG_URL, pool_size=6)
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    tag = uuid.uuid4().hex[:8]
    async with maker() as s:
        college = Institution(name=f"Chapters {tag}", code=f"C{tag}", status="active")
        user = User(full_name="Synthetic Admin", email=f"c-{tag}@example.com", hashed_password="x", status="active")
        s.add_all([college, user])
        await s.flush()
        course = Course(institution_id=college.id, code=f"C{tag}", name="Operating Systems")
        s.add(course)
        await s.flush()
        doc = Document(institution_id=college.id, course_id=course.id, filename="ch1.pdf", content_type="application/pdf",
                       size_bytes=1, title="Chapter 1", chapter_no=1, text_status="ready")
        s.add(doc)
        await s.flush()
        s.add_all([DocumentSection(document_id=doc.id, position=i, label=f"Page {i}", text="a" * 300, char_count=300)
                   for i in range(1, 11)])
        await s.commit()
        ids = college.id, user.id, course.id, doc.id
    try:
        slow = Held(2)
        monkeypatch.setattr(queue, "get_provider", lambda: slow)
        slow.billable = False
        who = CurrentUser(id=ids[1], full_name="Synthetic Admin", email=None, is_super_admin=False,
                          roles=["institution_admin"], institution_ids=[ids[0]], mfa_enabled=False)

        async def free():
            return None

        async with maker() as s:
            job = await queue.ask(s, who, ids[0], GenerationRequest(
                question_type="single_mcq", count=100, document_ids=[ids[3]]), count_use=free)
            job_id = job.id
        assert job_id == await queue._claim(maker, tag)
        task = asyncio.create_task(queue.work(maker, job_id, tag))
        await asyncio.wait_for(slow.reached.wait(), 20)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        slow.go.set()
        assert job_id == await queue._claim(maker, tag + "2")
        await queue.work(maker, job_id, tag + "2")
        async with maker() as s:
            job = await s.get(GenerationJob, job_id)
            assert (job.status, job.stored_count, job.duplicate_count) == ("completed", 100, 0), job.error
            assert job.params["parts"]["done"] == 5
            texts = (await s.scalars(select(QuestionVersion.text).where(
                QuestionVersion.generation_job_id == job_id))).all()
            assert len(texts) == len(set(texts)) == 100
    finally:
        async with maker() as s:
            await s.execute(delete(AuditEvent).where(AuditEvent.institution_id == ids[0]))
            await s.execute(delete(Question).where(Question.institution_id == ids[0]))
            await s.execute(delete(Institution).where(Institution.id == ids[0]))
            await s.execute(delete(User).where(User.id == ids[1]))
            await s.commit()
        await engine.dispose()

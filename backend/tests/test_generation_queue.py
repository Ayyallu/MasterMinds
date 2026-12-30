"""US-119 and US-120: AI question requests wait in a queue and show their status."""
from __future__ import annotations

import asyncio
import os
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
import pytest_asyncio
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.ai.base import GenerationResult, ProviderError
from app.ai.mock import MockProvider
from app.models import (
    AiModelPrice, AiMonthlySpend, AuditEvent, Course, GenerationJob, Institution, Question, RoleName, User,
)
from app.services import ai_budget_service, generation_queue as queue
from tests.test_ai_generic_generation import _login, _setup

MCQ = {"question_type": "single_mcq", "count": 4, "subject": "Physics"}


class Slow(MockProvider):
    """Billable (Rs 1 per output token); waits until told to go on."""

    name, model, billable = "slow", "slow-1", True

    def __init__(self) -> None:
        self.go, self.started, self.calls, self.received = asyncio.Event(), asyncio.Event(), 0, 2

    async def generate(self, spec):
        self.calls += 1
        spec.on_batch(self.received, {"prompt_tokens": 0, "completion_tokens": 10})
        self.started.set()
        await self.go.wait()
        reply = await super().generate(spec)
        return GenerationResult(reply.candidates, self.model, {"prompt_tokens": 0, "completion_tokens": 20})


class Down(MockProvider):
    async def generate(self, spec):
        raise ProviderError("The AI is not reachable")


@pytest_asyncio.fixture
async def env(client, factory, sessionmaker, monkeypatch):
    inst, fac, course_id = await _setup(factory, sessionmaker)
    client.queue_runs = False
    monkeypatch.setattr(queue, "HEARTBEAT_SECONDS", 0.05)

    class E:
        pass

    e = E()
    e.inst, e.fac, e.course_id, e.client, e.maker = inst, fac, course_id, client, sessionmaker
    e.base = f"/institutions/{inst.id}/ai"
    e.h = await _login(client, "gen_fac@example.com")
    e.other = await _login(client, "gen_other@example.com")
    e.admin = await _login(client, "gen_admin@example.com")

    async def ask(h=None, **more):
        r = await client.post(f"{e.base}/generate", headers=h or e.h, json={**MCQ, **more})
        assert r.status_code == 202, r.text
        return r.json()

    async def job(job_id, h=None):
        r = await client.get(f"{e.base}/jobs/{job_id}", headers=h or e.h)
        return r.json() if r.status_code == 200 else r.status_code

    async def use(provider, budget="10000"):
        monkeypatch.setattr(queue, "get_provider", lambda: provider)
        async with sessionmaker() as s:
            (await s.get(Institution, inst.id)).ai_monthly_budget_inr = Decimal(budget)
            if await s.scalar(select(AiModelPrice)) is None:
                s.add(AiModelPrice(provider="slow", model="slow-1", input_inr_per_million=Decimal("0"),
                                   output_inr_per_million=Decimal("1000000")))
            await s.commit()

    async def spend():
        async with sessionmaker() as s:
            row = await s.scalar(select(AiMonthlySpend).where(AiMonthlySpend.institution_id == inst.id))
            return row.spent_inr, row.reserved_inr

    e.ask, e.job, e.use, e.spend = ask, job, use, spend
    return e


async def _questions(maker) -> int:
    async with maker() as s:
        return await s.scalar(select(func.count(Question.id)))


async def test_waits_shows_its_place_and_is_ready_later(env):
    first = await env.ask()
    assert (first["status"], first["ahead"], first["can_cancel"], first["subject"]) == ("pending", 0, True, "Physics")
    second = await env.ask(count=2)
    assert second["ahead"] == 1
    assert await _questions(env.maker) == 0

    assert await queue.drain(env.maker) == 2
    done = await env.job(first["id"])
    assert (done["status"], done["stored_count"], done["done_count"], done["partial"]) == ("completed", 4, 4, False)
    assert done["ahead"] is None and done["finished_at"] and not done["can_cancel"] and not done["can_retry"]
    # Its questions can be found in the question bank.
    r = await env.client.post(f"/institutions/{env.inst.id}/questions/search", headers=env.h,
                              json={"job_id": first["id"]})
    rows = r.json()["items"] if isinstance(r.json(), dict) else r.json()
    assert len(rows) == 4


async def test_progress_while_the_ai_works(env):
    slow = Slow()
    await env.use(slow)
    asked = await env.ask()
    held = (await env.spend())[1]
    assert held > 0
    job_id = await queue._claim(env.maker, "w1")
    task = asyncio.create_task(queue.work(env.maker, job_id, "w1"))
    await slow.started.wait()
    await asyncio.sleep(0.15)
    now = await env.job(asked["id"])
    assert (now["status"], now["done_count"], now["requested_count"]) == ("running", 2, 4)
    slow.go.set()
    await task
    now = await env.job(asked["id"])
    assert (now["status"], now["stored_count"], now["cost_inr"]) == ("completed", 4, "20.0000")
    assert await env.spend() == (Decimal("20"), Decimal("0"))


async def test_faculty_see_their_own_and_admins_the_college(env, factory):
    mine = await env.ask()
    theirs = await env.ask(env.other)
    await factory.user(email="gen_far@example.com", role=RoleName.institution_admin,
                       institution=await factory.institution("FAR"))
    far = await _login(env.client, "gen_far@example.com")

    async def ids(h):
        r = await env.client.get(f"{env.base}/jobs", headers=h)
        return [j["id"] for j in r.json()] if r.status_code == 200 else r.status_code

    assert await ids(env.h) == [mine["id"]]
    assert await ids(env.admin) == [theirs["id"], mine["id"]]
    assert await ids(far) == 403
    assert await env.job(theirs["id"]) == 404
    row = await env.job(theirs["id"], env.admin)
    assert row["mine"] is False and row["requested_by_name"]
    for step in ("cancel", "retry"):
        r = await env.client.post(f"{env.base}/jobs/{theirs['id']}/{step}", headers=env.h)
        assert r.status_code == 404
    r = await env.client.post(f"{env.base}/jobs/{theirs['id']}/cancel", headers=env.admin)
    assert r.json()["status"] == "cancelled"


async def test_home_screen_counts_finished_ones_until_looked_at(env):
    async def news(h):
        return (await env.client.get(f"/institutions/{env.inst.id}/dashboard", headers=h)).json()["ai_finished"]

    await env.ask()
    assert await news(env.h) == 0
    await queue.drain(env.maker)
    assert await news(env.h) == 1
    await env.client.get(f"{env.base}/jobs", headers=env.admin)  # somebody else looking changes nothing
    assert await news(env.h) == 1 and await news(env.admin) == 0
    await env.client.get(f"{env.base}/jobs", headers=env.h)
    assert await news(env.h) == 0


async def test_refused_at_once_leaves_nothing_in_the_queue(env):
    await env.use(Slow(), budget="1")
    r = await env.client.post(f"{env.base}/generate", headers=env.h, json=MCQ)
    assert r.status_code == 403
    r = await env.client.post(f"{env.base}/generate", headers=env.other, json={**MCQ, "course_id": env.course_id})
    assert r.status_code == 422
    async with env.maker() as s:
        assert await s.scalar(select(func.count(GenerationJob.id))) == 0


async def test_five_unfinished_requests_per_person(env):
    first = await env.ask(idempotency_key="k-1")
    for _ in range(4):
        await env.ask()
    r = await env.client.post(f"{env.base}/generate", headers=env.h, json=MCQ)
    assert r.status_code == 429 and "5 requests" in r.json()["detail"]
    # The same request again is not a new one.
    assert (await env.ask(idempotency_key="k-1"))["id"] == first["id"]
    await env.client.post(f"{env.base}/jobs/{first['id']}/cancel", headers=env.h)
    await env.ask()


async def test_failure_gives_the_reason_and_can_be_tried_again(env, monkeypatch):
    monkeypatch.setattr(queue.generation_service._settings, "ai_retry_max", 0)
    monkeypatch.setattr(queue, "get_provider", Down)
    asked = await env.ask(course_id=env.course_id, topics=["Paging"])
    await queue.drain(env.maker)
    job = await env.job(asked["id"])
    assert (job["status"], job["error"], job["can_retry"]) == ("failed", "The AI is not reachable", True)

    monkeypatch.setattr(queue, "get_provider", MockProvider)
    r = await env.client.post(f"{env.base}/jobs/{asked['id']}/retry", headers=env.h)
    assert r.status_code == 202 and r.json()["id"] != asked["id"]
    await queue.drain(env.maker)
    again = await env.job(r.json()["id"])
    assert (again["status"], again["stored_count"], again["subject"]) == ("completed", 4, "CS301 Operating Systems")
    r = await env.client.post(f"{env.base}/jobs/{again['id']}/retry", headers=env.h)
    assert r.status_code == 409


async def test_partly_ready_names_what_is_missing(env, monkeypatch):
    class Fewer(MockProvider):
        async def generate(self, spec):
            reply = await super().generate(spec)
            return GenerationResult(reply.candidates[:3], reply.model, reply.usage)

    monkeypatch.setattr(queue, "get_provider", Fewer)
    asked = await env.ask()
    await queue.drain(env.maker)
    job = await env.job(asked["id"])
    assert (job["status"], job["partial"], job["error"]) == ("completed", True, "The AI made 3 of 4 questions.")


async def test_cancel_a_waiting_request_frees_the_budget(env):
    slow = Slow()
    await env.use(slow)
    asked = await env.ask()
    r = await env.client.post(f"{env.base}/jobs/{asked['id']}/cancel", headers=env.h)
    assert r.status_code == 200 and r.json()["status"] == "cancelled" and r.json()["can_retry"]
    assert await env.spend() == (Decimal("0"), Decimal("0"))
    assert await queue.drain(env.maker) == 0 and slow.calls == 0
    async with env.maker() as s:
        event = await s.scalar(select(AuditEvent).where(AuditEvent.event_type == "ai.generation_cancelled"))
        assert event.target == f"generation_job:{asked['id']}"


async def test_cancel_a_running_request_charges_only_what_was_used(env):
    slow = Slow()
    await env.use(slow)
    asked = await env.ask()
    task = asyncio.create_task(queue.work(env.maker, await queue._claim(env.maker, "w1"), "w1"))
    await slow.started.wait()
    r = await env.client.post(f"{env.base}/jobs/{asked['id']}/cancel", headers=env.h)
    assert r.json()["cancelling"] is True and r.json()["can_cancel"] is False
    await asyncio.wait_for(task, 5)
    job = await env.job(asked["id"])
    assert (job["status"], job["stored_count"], job["cost_inr"]) == ("cancelled", 0, "10.0000")
    assert await _questions(env.maker) == 0
    assert await env.spend() == (Decimal("10"), Decimal("0"))


async def test_cancel_too_late(env):
    asked = await env.ask()
    await queue.drain(env.maker)
    r = await env.client.post(f"{env.base}/jobs/{asked['id']}/cancel", headers=env.h)
    assert r.status_code == 409 and r.json()["detail"] == "This request is already finished"
    assert await _questions(env.maker) == 4


async def test_a_release_puts_the_job_back_and_nothing_is_stored_twice(env):
    slow = Slow()
    await env.use(slow)
    asked = await env.ask()
    task = asyncio.create_task(queue.run_forever(1, env.maker))
    await slow.started.wait()
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert (await env.job(asked["id"]))["status"] == "pending"
    assert (await env.spend())[1] > 0  # still held
    slow.go.set()
    await queue.drain(env.maker)
    job = await env.job(asked["id"])
    assert (job["status"], job["stored_count"]) == ("completed", 4)
    # Both tries were paid for: 10 before the stop, 20 after.
    assert await env.spend() == (Decimal("30"), Decimal("0"))
    assert await _questions(env.maker) == 4


async def test_a_dead_worker_is_replaced_once_and_cannot_finish_later(env):
    asked = await env.ask()
    assert await queue._claim(env.maker, "dead") == asked["id"]
    assert await queue.take_back(env.maker) == 0  # it was heard a moment ago
    later = datetime.now(timezone.utc) + timedelta(minutes=3)
    assert await queue.take_back(env.maker, later) == 1
    assert (await env.job(asked["id"]))["status"] == "pending"
    assert await queue._claim(env.maker, "second") == asked["id"]
    await queue.work(env.maker, asked["id"], "dead")  # comes back to life: its work is thrown away
    assert (await env.job(asked["id"]))["status"] == "running"
    assert await _questions(env.maker) == 0
    assert await queue.take_back(env.maker, later) == 1
    job = await env.job(asked["id"])
    assert job["status"] == "failed" and "stopped twice" in job["error"]


async def test_old_reservations_sweep_leaves_the_queue_alone(env):
    asked = await env.ask()
    async with env.maker() as s:
        job = await s.get(GenerationJob, asked["id"])
        job.created_at = datetime.now(timezone.utc) - timedelta(hours=3)
        job.reserved_inr = Decimal("1")
        await s.commit()
    assert await ai_budget_service.release_stale_reservations(env.maker) == 0
    await queue._claim(env.maker, "w1")
    assert await ai_budget_service.release_stale_reservations(env.maker) == 0


async def test_colleges_take_turns(env, factory):
    far = await factory.institution("FAR")
    user = await factory.user(email="far_fac@example.com", role=RoleName.teacher, institution=far)
    mine = [(await env.ask())["id"] for _ in range(4)]
    async with env.maker() as s:
        late = GenerationJob(institution_id=far.id, requested_by_user_id=user.id, provider="mock", status="pending",
                             requested_count=1, request={"question_type": "single_mcq", "count": 1})
        s.add(late)
        await s.commit()
    assert (await env.job(mine[1]))["ahead"] == 2  # the other college's first one comes before
    assert [await queue._claim(env.maker, f"w{i}") for i in range(4)] == [mine[0], late.id, mine[1], None]


async def test_a_deleted_course_or_missing_own_key_fails_with_a_reason(env):
    asked = await env.ask(course_id=env.course_id)
    own = await env.ask()
    async with env.maker() as s:
        await s.execute(delete(Course).where(Course.id == env.course_id))
        (await s.get(GenerationJob, own["id"])).own_key = True
        await s.commit()
    await queue.drain(env.maker)
    assert "no longer exists" in (await env.job(asked["id"]))["error"]
    assert "own AI key is no longer in use" in (await env.job(own["id"]))["error"]


async def test_the_shared_library_uses_the_same_queue(env, factory):
    await factory.user(email="gen_rev@example.com", role=RoleName.central_academic_reviewer)
    h = await _login(env.client, "gen_rev@example.com")
    r = await env.client.post("/global/ai/generate", headers=h, json=MCQ)
    assert r.status_code == 202 and r.json()["status"] == "pending"
    await queue.drain(env.maker)
    [job] = (await env.client.get("/global/ai/jobs", headers=h)).json()
    assert (job["status"], job["stored_count"], job["is_global"]) == ("completed", 4, True)
    assert (await env.client.get("/global/ai/jobs", headers=env.admin)).status_code == 403
    assert await env.job(job["id"], env.admin) == 404
    assert (await env.client.post(f"/global/ai/jobs/{job['id']}/cancel", headers=h)).status_code == 409


# --- Two API instances on PostgreSQL ---

PG_URL = os.getenv("PG_TEST_DATABASE_URL")


@pytest.mark.skipif(not PG_URL, reason="set PG_TEST_DATABASE_URL to a migrated PostgreSQL DB")
async def test_two_servers_never_take_the_same_job_on_postgres():
    engines = [create_async_engine(PG_URL, pool_size=6) for _ in range(2)]
    makers = [async_sessionmaker(e, class_=AsyncSession, expire_on_commit=False) for e in engines]
    tag = uuid.uuid4().hex[:8]
    async with makers[0]() as s:
        colleges = [Institution(name=f"Queue {tag} {i}", code=f"Q{i}{tag}", status="active") for i in range(3)]
        user = User(full_name="Synthetic Faculty", email=f"q-{tag}@example.com", hashed_password="x", status="active")
        s.add_all([*colleges, user])
        await s.flush()
        s.add_all([
            GenerationJob(institution_id=c.id, requested_by_user_id=user.id, provider="mock", model="mock-1",
                          status="pending", requested_count=2,
                          request={"question_type": "single_mcq", "count": 2, "subject": f"S{n}"})
            for c in colleges for n in range(3)
        ])
        await s.commit()
        ids, user_id = [c.id for c in colleges], user.id
    try:
        got = await asyncio.gather(*(queue._claim(makers[i % 2], f"{tag}{i}") for i in range(9)))
        taken = [g for g in got if g is not None]
        assert len(taken) == len(set(taken)) == 6  # two of each college at once
        async with makers[0]() as s:
            per = (await s.execute(select(func.count()).where(
                GenerationJob.institution_id.in_(ids), GenerationJob.status == "running"
            ).group_by(GenerationJob.institution_id))).scalars().all()
            assert per == [2, 2, 2]
            assert len(await queue.ahead(s)) >= 3
        await asyncio.gather(*(queue.work(makers[i % 2], g, f"{tag}{i}") for i, g in enumerate(got) if g))
        await asyncio.gather(*(queue.drain(m) for m in makers))
        async with makers[0]() as s:
            jobs = (await s.scalars(select(GenerationJob).where(GenerationJob.institution_id.in_(ids)))).all()
            assert [j.status for j in jobs] == ["completed"] * 9
            stored = await s.scalar(select(func.count(Question.id)).where(Question.institution_id.in_(ids)))
            assert stored == sum(j.stored_count for j in jobs) == 18
    finally:
        async with makers[0]() as s:
            await s.execute(delete(AuditEvent).where(AuditEvent.institution_id.in_(ids)))
            await s.execute(delete(Question).where(Question.institution_id.in_(ids)))
            await s.execute(delete(Institution).where(Institution.id.in_(ids)))
            await s.execute(delete(User).where(User.id == user_id))
            await s.commit()
        for e in engines:
            await e.dispose()

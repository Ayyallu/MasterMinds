"""US-37: reserve the estimated cost first and refuse generation past the budget."""
from __future__ import annotations

import asyncio
import os
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from tests.generation_helpers import run_generation
from app.services import generation_queue
from app.ai.base import GenerationResult, GenerationSpec, ProviderError, QuestionProvider
from app.models import (
    AiModelPrice,
    AiMonthlySpend,
    AuditEvent,
    GenerationJob,
    Institution,
    InstitutionStatus,
    RoleName,
    User,
)
from app.services import ai_budget_service, generation_service
from app.services.auth_service import AuthError

USED_UP = "Your college's AI budget for this month is used up. Ask your College Admin."
# With no history a question is estimated at 400 output tokens; at Rs 75,000
# per million output tokens that is Rs 30 per question (input priced at 0).
OUT_PRICE = Decimal("75000")


class MeteredProvider(QuestionProvider):
    """Billable test provider: reports 200 output tokens per question (Rs 15)."""

    name = "metered"

    def __init__(self, model: str = "meter-1", fail: bool = False, during=None, delay: float = 0) -> None:
        self.model, self.fail, self.during, self.delay = model, fail, during, delay
        self.calls = 0

    async def generate(self, spec: GenerationSpec) -> GenerationResult:
        self.calls += 1
        if self.during:
            await self.during()
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail:
            raise ProviderError("provider down")
        return GenerationResult(
            candidates=[],
            model=self.model,
            usage={"prompt_tokens": 0, "completion_tokens": 200 * spec.count},
        )


async def _college(factory, sessionmaker, code: str, budget: str, model: str = "meter-1"):
    inst = await factory.institution(code)
    fac = await factory.user(email=f"{code.lower()}_fac@example.com", role=RoleName.teacher, institution=inst)
    async with sessionmaker() as s:
        row = await s.get(Institution, inst.id)
        row.ai_monthly_budget_inr = Decimal(budget)
        row.time_zone = "Asia/Kolkata"
        if await s.scalar(select(AiModelPrice).where(AiModelPrice.model == model)) is None:
            s.add(AiModelPrice(provider="metered", model=model, input_inr_per_million=Decimal("0"),
                               output_inr_per_million=OUT_PRICE))
        await s.commit()
    return inst, fac


async def _generate(sessionmaker, inst, fac, provider, count=1):
    async with sessionmaker() as s:
        job = await run_generation(
            s, provider=provider, institution_id=inst.id, is_global=False, actor_id=fac.id,
            spec=GenerationSpec(question_type="single_mcq", count=count))
        await s.commit()
        return job


async def _spend(sessionmaker, inst_id, month=None):
    month = month or ai_budget_service.month_start("Asia/Kolkata")
    async with sessionmaker() as s:
        return await s.get(AiMonthlySpend, (inst_id, month))


async def test_estimate_is_reserved_then_replaced_by_actual_cost(factory, sessionmaker):
    inst, fac = await _college(factory, sessionmaker, "RSV", "100")
    seen = {}

    async def check_reserved():
        row = await _spend(sessionmaker, inst.id)  # another session sees the hold
        seen["reserved"], seen["spent"] = row.reserved_inr, row.spent_inr

    job = await _generate(sessionmaker, inst, fac, MeteredProvider(during=check_reserved))
    assert seen == {"reserved": Decimal("30.0000"), "spent": Decimal("0.0000")}
    assert job.status == "completed"
    assert job.reserved_inr == Decimal("30.0000") and job.cost_inr == Decimal("15.0000")
    row = await _spend(sessionmaker, inst.id)
    assert (row.reserved_inr, row.spent_inr, row.job_count) == (Decimal("0"), Decimal("15.0000"), 1)


async def test_request_over_remaining_budget_is_refused(factory, sessionmaker):
    inst, fac = await _college(factory, sessionmaker, "LOW", "10")
    provider = MeteredProvider()
    with pytest.raises(AuthError) as err:
        await _generate(sessionmaker, inst, fac, provider)
    assert err.value.status_code == 403 and err.value.message == USED_UP
    assert provider.calls == 0  # no provider call
    async with sessionmaker() as s:
        assert (await s.execute(select(GenerationJob))).scalars().all() == []


async def test_generate_endpoint_shows_the_message(client, factory, sessionmaker, monkeypatch):
    inst, fac = await _college(factory, sessionmaker, "API", "10")
    provider = MeteredProvider()
    monkeypatch.setattr(generation_queue, "get_provider", lambda: provider)
    r = await client.post("/auth/login", json={"email": "api_fac@example.com", "password": "Password123!"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    r = await client.post(f"/institutions/{inst.id}/ai/generate",
                          json={"question_type": "single_mcq", "count": 1}, headers=h)
    assert r.status_code == 403 and r.json()["detail"] == USED_UP
    assert provider.calls == 0


async def test_second_request_cannot_use_the_held_budget(factory, sessionmaker):
    """Rs 50 left, two Rs 30 requests: the one that arrives while the first is
    still running is refused."""
    inst, fac = await _college(factory, sessionmaker, "PAR", "50")
    second = {}

    async def second_request():
        try:
            await _generate(sessionmaker, inst, fac, MeteredProvider())
            second["result"] = "ok"
        except AuthError as exc:
            second["result"] = exc.message

    first = await _generate(sessionmaker, inst, fac, MeteredProvider(during=second_request))
    assert first.status == "completed"
    assert second["result"] == USED_UP
    row = await _spend(sessionmaker, inst.id)
    assert (row.spent_inr, row.reserved_inr, row.job_count) == (Decimal("15.0000"), Decimal("0"), 1)


async def test_failed_job_releases_its_reservation(factory, sessionmaker):
    inst, fac = await _college(factory, sessionmaker, "FAIL", "100")
    job = await _generate(sessionmaker, inst, fac, MeteredProvider(fail=True))
    assert job.status == "failed"
    row = await _spend(sessionmaker, inst.id)
    assert (row.reserved_inr, row.spent_inr, row.job_count) == (Decimal("0"), Decimal("0"), 0)


async def test_budget_resets_monthly(factory, sessionmaker):
    inst, fac = await _college(factory, sessionmaker, "MON", "100")
    month = ai_budget_service.month_start("Asia/Kolkata")
    last_month = (month - timedelta(days=1)).replace(day=1)
    async with sessionmaker() as s:
        s.add(AiMonthlySpend(institution_id=inst.id, month=last_month, spent_inr=Decimal("100"),
                             reserved_inr=Decimal("0"), job_count=5, updated_at=datetime.now(timezone.utc)))
        await s.commit()
    job = await _generate(sessionmaker, inst, fac, MeteredProvider())
    assert job.status == "completed" and job.spend_month == month
    assert (await _spend(sessionmaker, inst.id, last_month)).spent_inr == Decimal("100")
    # This month used up as well: refused.
    async with sessionmaker() as s:
        row = await s.get(AiMonthlySpend, (inst.id, month))
        row.spent_inr = Decimal("100")
        await s.commit()
    with pytest.raises(AuthError):
        await _generate(sessionmaker, inst, fac, MeteredProvider())


async def test_estimate_uses_recent_jobs(factory, sessionmaker):
    inst, fac = await _college(factory, sessionmaker, "HIST", "1000", model="meter-h")
    provider = MeteredProvider(model="meter-h")
    async with sessionmaker() as s:
        assert await ai_budget_service.estimate_cost(s, provider, 2) == Decimal("60.0000")
    await _generate(sessionmaker, inst, fac, provider, count=4)  # 200 output tokens each
    async with sessionmaker() as s:
        # 200 x 1.25 margin = 250 tokens a question -> Rs 18.75
        assert await ai_budget_service.estimate_cost(s, provider, 2) == Decimal("37.5000")


async def test_mock_provider_needs_no_price(factory, sessionmaker):
    from app.ai.mock import MockProvider

    inst, fac = await _college(factory, sessionmaker, "MOCK", "0")
    job = await _generate(sessionmaker, inst, fac, MockProvider())
    assert job.status == "completed" and job.reserved_inr is None


async def test_stale_reservation_is_released(factory, sessionmaker):
    inst, fac = await _college(factory, sessionmaker, "STALE", "100")
    month = ai_budget_service.month_start("Asia/Kolkata")
    old = datetime.now(timezone.utc) - timedelta(hours=2)
    async with sessionmaker() as s:
        s.add(AiMonthlySpend(institution_id=inst.id, month=month, spent_inr=Decimal("0"),
                             reserved_inr=Decimal("40"), job_count=0, updated_at=old))
        for created, amount in ((old, "30"), (datetime.now(timezone.utc), "10")):
            s.add(GenerationJob(institution_id=inst.id, requested_by_user_id=fac.id, provider="metered",
                                model="meter-1", status="running", requested_count=1, created_at=created,
                                spend_month=month, reserved_inr=Decimal(amount)))
        await s.commit()
    assert await ai_budget_service.release_stale_reservations(sessionmaker) == 1
    async with sessionmaker() as s:
        statuses = sorted((await s.execute(select(GenerationJob.status))).scalars())
        assert statuses == ["failed", "running"]  # the recent job keeps its hold
        assert (await s.get(AiMonthlySpend, (inst.id, month))).reserved_inr == Decimal("10.0000")
        ev = (await s.execute(select(AuditEvent).where(
            AuditEvent.event_type == "ai.reservation_released"))).scalar_one()
        assert ev.institution_id == inst.id and ev.detail["automatic"] is True


# --- Real concurrency on PostgreSQL (two engines, like two API instances) ---

PG_URL = os.getenv("PG_TEST_DATABASE_URL")
pg_only = pytest.mark.skipif(not PG_URL, reason="set PG_TEST_DATABASE_URL to a migrated PostgreSQL DB")


@pg_only
async def test_parallel_requests_cannot_overspend_on_postgres():
    engines = [create_async_engine(PG_URL, pool_size=5) for _ in range(2)]
    makers = [async_sessionmaker(e, class_=AsyncSession, expire_on_commit=False) for e in engines]
    tag = uuid.uuid4().hex[:10]
    model = f"meter-{tag}"
    async with makers[0]() as s:
        inst = Institution(name=f"Budget {tag}", code=f"BUD{tag}", status=InstitutionStatus.active.value,
                           time_zone="Asia/Kolkata", ai_monthly_budget_inr=Decimal("50"))
        user = User(full_name="Synthetic Faculty", email=f"bud-{tag}@example.com",
                    hashed_password="x", status="active")
        s.add_all([inst, user, AiModelPrice(provider="metered", model=model,
                                            input_inr_per_million=Decimal("0"),
                                            output_inr_per_million=OUT_PRICE)])
        await s.commit()
        inst_id, user_id = inst.id, user.id

    async def one(maker):
        async with maker() as s:
            try:
                job = await run_generation(
                    s, provider=MeteredProvider(model=model, delay=0.3), institution_id=inst_id,
                    is_global=False, actor_id=user_id,
                    spec=GenerationSpec(question_type="single_mcq", count=1))
                await s.commit()
                return job.status
            except AuthError as exc:
                await s.rollback()
                return exc.message

    try:
        results = await asyncio.gather(*(one(m) for m in (makers[0], makers[1])))
        assert sorted(results) == sorted(["completed", USED_UP])
        async with makers[0]() as s:
            row = await s.get(AiMonthlySpend, (inst_id, ai_budget_service.month_start("Asia/Kolkata")))
            assert (row.spent_inr, row.reserved_inr, row.job_count) == (Decimal("15.0000"), Decimal("0"), 1)
    finally:
        async with makers[0]() as s:
            await s.execute(delete(AuditEvent).where(AuditEvent.institution_id == inst_id))
            await s.execute(delete(GenerationJob).where(GenerationJob.institution_id == inst_id))
            await s.execute(delete(AiMonthlySpend).where(AiMonthlySpend.institution_id == inst_id))
            await s.execute(delete(AiModelPrice).where(AiModelPrice.model == model))
            await s.execute(delete(User).where(User.id == user_id))
            await s.execute(delete(Institution).where(Institution.id == inst_id))
            await s.commit()
        for e in engines:
            await e.dispose()

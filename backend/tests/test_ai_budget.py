"""US-36: monthly AI budget per college, model prices and spend in INR."""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import select

from app.ai.base import GenerationResult, GenerationSpec, QuestionProvider
from app.models import AiMonthlySpend, AuditEvent, GenerationJob, Institution, RoleName
from app.services import ai_budget_service, generation_service
from app.services.auth_service import AuthError
from tests.test_institution_profile import _create_body


async def _headers(client, email, password="Password123!"):
    r = await client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


class TokenProvider(QuestionProvider):
    """Reports fixed token usage, like a real provider would."""

    name = "fake"

    def __init__(self, model: str = "fake-1", prompt: int = 20_000, completion: int = 5_000):
        self.model, self.prompt, self.completion = model, prompt, completion

    async def generate(self, spec: GenerationSpec) -> GenerationResult:
        cands = [
            {
                "type": "true_false",
                "text": f"Budget statement {self.model} {self.prompt} {i} {id(self)}",
                "difficulty": "easy",
                "marks": 1,
                "options": [{"text": "True", "is_correct": True}, {"text": "False", "is_correct": False}],
            }
            for i in range(spec.count)
        ]
        usage = {"prompt_tokens": self.prompt, "completion_tokens": self.completion, "total_tokens": 0}
        return GenerationResult(candidates=cands, model=self.model, usage=usage)


async def _root(client, factory):
    await factory.user(email="budget_root@example.com", is_super_admin=True)
    return await _headers(client, "budget_root@example.com")


def _college(body, inst_id):
    return next(c for c in body["colleges"] if c["institution_id"] == inst_id)


async def test_set_college_budget_is_audited(client, factory, sessionmaker):
    inst = await factory.institution("ABCE", name="ABC Engineering")
    await factory.user(email="budget_admin@example.com", role=RoleName.institution_admin, institution=inst)
    h = await _root(client, factory)

    before = _college((await client.get("/admin/ai/budgets", headers=h)).json(), inst.id)
    assert before["monthly_budget_inr"] == "1000.00" and before["spent_inr"] == "0.00"

    r = await client.put(f"/admin/ai/budgets/{inst.id}", json={"monthly_budget_inr": 2000}, headers=h)
    assert r.status_code == 200, r.text
    after = _college((await client.get("/admin/ai/budgets", headers=h)).json(), inst.id)
    assert after["monthly_budget_inr"] == "2000.00" and after["uses_default"] is False

    async with sessionmaker() as s:
        ev = (await s.execute(select(AuditEvent).where(AuditEvent.event_type == "ai.budget_changed"))).scalar_one()
        assert ev.institution_id == inst.id
        assert ev.detail == {"previous": "1000.00", "new": "2000.00"}

    # Amounts are checked.
    for bad in (-1, "10000000.01", "12.345", "abc"):
        r = await client.put(f"/admin/ai/budgets/{inst.id}", json={"monthly_budget_inr": bad}, headers=h)
        assert r.status_code == 422, bad
        assert "Enter a budget between 0 and 10000000 rupees" in r.text
    assert (await client.put("/admin/ai/budgets/99999", json={"monthly_budget_inr": 5}, headers=h)).status_code == 404

    # Only the Super Admin.
    ha = await _headers(client, "budget_admin@example.com")
    assert (await client.get("/admin/ai/budgets", headers=ha)).status_code == 403
    assert (await client.put(f"/admin/ai/budgets/{inst.id}", json={"monthly_budget_inr": 9}, headers=ha)).status_code == 403
    assert (await client.get("/admin/ai/prices", headers=ha)).status_code == 403


async def test_new_colleges_get_the_default(client, factory, sessionmaker):
    h = await _root(client, factory)
    r = await client.put("/admin/ai/default-budget", json={"default_college_budget_inr": "1500"}, headers=h)
    assert r.status_code == 200 and r.json() == {"default_college_budget_inr": "1500.00"}

    body = _create_body(code="NEWC", admin_email="newc_admin@example.com", name="New College")
    r = await client.post("/admin/institutions", json=body, headers=h)
    assert r.status_code == 201, r.text
    new_id = r.json()["institution"]["id"]
    overview = (await client.get("/admin/ai/budgets", headers=h)).json()
    assert overview["default_college_budget_inr"] == "1500.00"
    assert _college(overview, new_id)["monthly_budget_inr"] == "1500.00"

    # Changing the default later does not change colleges that already have one.
    await client.put("/admin/ai/default-budget", json={"default_college_budget_inr": "800"}, headers=h)
    assert _college((await client.get("/admin/ai/budgets", headers=h)).json(), new_id)["monthly_budget_inr"] == "1500.00"

    async with sessionmaker() as s:
        events = (await s.execute(
            select(AuditEvent).where(AuditEvent.event_type == "ai.default_budget_changed").order_by(AuditEvent.id)
        )).scalars().all()
        assert [e.detail for e in events] == [
            {"previous": "1000.00", "new": "1500.00"},
            {"previous": "1500.00", "new": "800.00"},
        ]


async def test_usage_is_valued_in_rupees(client, factory, sessionmaker):
    inst = await factory.institution("COST", name="Cost College")
    faculty = await factory.user(email="budget_fac@example.com", role=RoleName.teacher, institution=inst)
    h = await _root(client, factory)
    async with sessionmaker() as s:
        row = await s.get(Institution, inst.id)
        row.time_zone = "Asia/Kolkata"
        await s.commit()

    r = await client.post("/admin/ai/prices", json={
        "provider": "Fake", "model": "fake-1", "input_inr_per_million": "150", "output_inr_per_million": "600.5",
    }, headers=h)
    assert r.status_code == 201, r.text
    assert r.json()["provider"] == "fake"

    spec = GenerationSpec(question_type="true_false", count=2)
    async with sessionmaker() as s:
        job1 = await generation_service.run_generation(
            s, provider=TokenProvider(), institution_id=inst.id, is_global=False, actor_id=faculty.id, spec=spec)
        job2 = await generation_service.run_generation(
            s, provider=TokenProvider(prompt=40_000), institution_id=inst.id, is_global=False,
            actor_id=faculty.id, spec=spec)
        await s.commit()
        ids = (job1.id, job2.id)
        # A billable model with no price is refused before any provider call (US-37).
        try:
            await generation_service.run_generation(
                s, provider=TokenProvider(model="unpriced"), institution_id=inst.id, is_global=False,
                actor_id=faculty.id, spec=spec)
            raise AssertionError("unpriced model was not refused")
        except AuthError as exc:
            assert exc.status_code == 503 and "sets a price for this AI model" in exc.message
        await s.rollback()

    month = ai_budget_service.month_start("Asia/Kolkata")
    async with sessionmaker() as s:
        j1, j2 = [await s.get(GenerationJob, i) for i in ids]
        # 20,000 x 150 / 1M = 3.00 ; 5,000 x 600.5 / 1M = 3.0025
        assert (j1.input_tokens, j1.output_tokens, j1.cost_inr) == (20_000, 5_000, Decimal("6.0025"))
        assert j2.cost_inr == Decimal("9.0025")
        assert j1.spend_month == month
        spend = await s.get(AiMonthlySpend, (inst.id, month))
        assert spend.spent_inr == Decimal("15.0050") and spend.job_count == 2
        assert spend.reserved_inr == Decimal("0")
        ev = (await s.execute(select(AuditEvent).where(
            AuditEvent.event_type == "ai.generation_completed").order_by(AuditEvent.id))).scalars().first()
        assert ev.detail["cost_inr"] == "6.0025" and ev.detail["input_tokens"] == 20_000

    overview = (await client.get("/admin/ai/budgets", headers=h)).json()
    college = _college(overview, inst.id)
    assert college["spent_inr"] == "15.01" and college["job_count"] == 2
    assert college["month"] == month.isoformat()

    # The generate endpoint reports tokens and cost (the mock provider uses none).
    await client.post("/admin/ai/prices", json={
        "provider": "mock", "model": "mock-1", "input_inr_per_million": "1", "output_inr_per_million": "1",
    }, headers=h)
    hf = await _headers(client, "budget_fac@example.com")
    r = await client.post(f"/institutions/{inst.id}/ai/generate",
                          json={"question_type": "single_mcq", "count": 1}, headers=hf)
    assert r.status_code == 201, r.text
    assert r.json()["cost_inr"] == "0.0000" and r.json()["input_tokens"] == 0


def test_month_follows_college_time_zone():
    # 19:00 UTC on 30 November is already 1 December in India.
    moment = datetime(2026, 11, 30, 19, 0, tzinfo=timezone.utc)
    assert ai_budget_service.month_start("Asia/Kolkata", moment) == date(2026, 12, 1)
    assert ai_budget_service.month_start("UTC", moment) == date(2026, 11, 1)
    assert ai_budget_service.month_start("Not/AZone", moment) == date(2026, 11, 1)


async def test_model_prices_crud(client, factory, sessionmaker):
    h = await _root(client, factory)
    body = {"provider": "nvidia", "model": "m-1", "input_inr_per_million": "10", "output_inr_per_million": "20"}
    created = (await client.post("/admin/ai/prices", json=body, headers=h)).json()
    dup = await client.post("/admin/ai/prices", json={**body, "provider": " NVIDIA "}, headers=h)
    assert dup.status_code == 409 and dup.json()["detail"] == "A price for this model already exists"
    bad = await client.post("/admin/ai/prices", json={**body, "model": "m-2", "input_inr_per_million": "-1"}, headers=h)
    assert bad.status_code == 422

    r = await client.put(f"/admin/ai/prices/{created['id']}", json={**body, "output_inr_per_million": "25.5"}, headers=h)
    assert r.status_code == 200 and r.json()["output_inr_per_million"] == "25.5000"
    listed = (await client.get("/admin/ai/prices", headers=h)).json()
    assert [(p["model"], p["output_inr_per_million"]) for p in listed] == [("m-1", "25.5000")]

    assert (await client.delete(f"/admin/ai/prices/{created['id']}", headers=h)).status_code == 204
    assert (await client.get("/admin/ai/prices", headers=h)).json() == []
    assert (await client.delete(f"/admin/ai/prices/{created['id']}", headers=h)).status_code == 404

    async with sessionmaker() as s:
        kinds = (await s.execute(select(AuditEvent.event_type, AuditEvent.detail).where(
            AuditEvent.event_type.like("ai.price_%")).order_by(AuditEvent.id))).all()
        assert [k for k, _ in kinds] == ["ai.price_created", "ai.price_updated", "ai.price_deleted"]
        assert kinds[1][1]["previous"]["output_inr_per_million"] == "20.0000"
        assert kinds[1][1]["new"]["output_inr_per_million"] == "25.5000"

"""US-38: 80% budget warning (one email per person a month) and Super Admin top-ups."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select

from app.services import generation_queue
from app.email import set_email_provider
from app.email.providers import CapturingProvider
from app.models import AiMonthlySpend, AuditEvent, RoleName
from app.services import ai_budget_service
from tests.test_ai_budget_limits import USED_UP, MeteredProvider, _college, _spend


async def _login(client, email: str) -> dict:
    r = await client.post("/auth/login", json={"email": email, "password": "Password123!"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def _set_spend(sessionmaker, inst_id, spent: str, warned: bool = False):
    month = ai_budget_service.month_start("Asia/Kolkata")
    async with sessionmaker() as s:
        row = await s.get(AiMonthlySpend, (inst_id, month))
        if row is None:
            row = AiMonthlySpend(institution_id=inst_id, month=month, spent_inr=Decimal("0"),
                                 reserved_inr=Decimal("0"), job_count=0, topup_inr=Decimal("0"))
            s.add(row)
        row.spent_inr = Decimal(spent)
        row.warned_at = datetime.now(timezone.utc) if warned else None
        await s.commit()


async def _events(sessionmaker, event_type: str) -> list[AuditEvent]:
    async with sessionmaker() as s:
        return list((await s.scalars(select(AuditEvent).where(AuditEvent.event_type == event_type))).all())


async def test_crossing_80_percent_emails_each_admin_once(client, factory, sessionmaker, monkeypatch):
    inst, fac = await _college(factory, sessionmaker, "WRN", "200")
    await factory.user(email="wrn_admin@example.com", role=RoleName.institution_admin, institution=inst)
    await factory.user(email="wrn_admin2@example.com", role=RoleName.institution_admin, institution=inst)
    await factory.user(email="root@example.com", is_super_admin=True)
    other = await factory.institution("OTH")
    await factory.user(email="oth_admin@example.com", role=RoleName.institution_admin, institution=other)
    box = CapturingProvider()
    set_email_provider(box)
    monkeypatch.setattr(generation_queue, "get_provider", lambda: MeteredProvider())
    h = await _login(client, "wrn_fac@example.com")

    async def gen(count: int):
        r = await client.post(f"/institutions/{inst.id}/ai/generate",
                              json={"question_type": "single_mcq", "count": count}, headers=h)
        assert r.status_code == 202, r.text

    await gen(5)  # Rs 75 of 200
    await gen(5)  # Rs 150 (75%): no warning yet
    assert box.sent == []
    await gen(1)  # Rs 165 (82.5%): this job crosses 80%
    recipients = sorted(m.to for m in box.sent)
    assert recipients == ["root@example.com", "wrn_admin2@example.com", "wrn_admin@example.com"]
    assert all("80%" in m.subject for m in box.sent)
    await gen(1)  # Rs 180: still over 80%, no second email
    assert len(box.sent) == 3
    events = await _events(sessionmaker, "ai.budget_warning")
    assert len(events) == 1 and events[0].institution_id == inst.id

    r = await client.get(f"/institutions/{inst.id}/ai/budget", headers=h)
    assert r.status_code == 200
    body = r.json()
    assert body["warning"] is True and body["used_up"] is False
    assert body["percent_used"] == 90 and body["spent_inr"] == "180.00"


async def test_budget_status_is_tenant_scoped(client, factory, sessionmaker):
    inst, _ = await _college(factory, sessionmaker, "STS", "100")
    other = await factory.institution("STX")
    await factory.user(email="stx_fac@example.com", role=RoleName.teacher, institution=other)
    await factory.user(email="sts_stu@example.com", role=RoleName.student, institution=inst)
    h = await _login(client, "stx_fac@example.com")
    assert (await client.get(f"/institutions/{inst.id}/ai/budget", headers=h)).status_code == 403
    h = await _login(client, "sts_fac@example.com")
    body = (await client.get(f"/institutions/{inst.id}/ai/budget", headers=h)).json()
    assert body["warning"] is False and body["percent_used"] == 0 and body["effective_budget_inr"] == "100.00"


async def test_topup_allows_more_spending_this_month_and_is_audited(client, factory, sessionmaker, monkeypatch):
    inst, fac = await _college(factory, sessionmaker, "TOP", "2000")
    root = await factory.user(email="root@example.com", is_super_admin=True)
    await _set_spend(sessionmaker, inst.id, "2000", warned=True)
    monkeypatch.setattr(generation_queue, "get_provider", lambda: MeteredProvider())
    hf = await _login(client, "top_fac@example.com")
    gen = lambda count: client.post(f"/institutions/{inst.id}/ai/generate",  # noqa: E731
                                    json={"question_type": "single_mcq", "count": count}, headers=hf)
    r = await gen(1)
    assert r.status_code == 403 and r.json()["detail"] == USED_UP

    hs = await _login(client, "root@example.com")
    r = await client.post(f"/admin/ai/budgets/{inst.id}/topups",
                          json={"amount_inr": "500", "reason": "  Extra end-semester question bank  "}, headers=hs)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["topup_inr"] == "500.00" and body["effective_budget_inr"] == "2500.00"
    assert body["used_up"] is False

    # Rs 30 per question estimated with no history: 17 (Rs 510) is over the
    # Rs 500 added, 16 (Rs 480) fits.
    assert (await gen(17)).status_code == 403
    assert (await gen(16)).status_code == 202
    row = await _spend(sessionmaker, inst.id)
    assert row.spent_inr == Decimal("2240.0000") and row.topup_inr == Decimal("500.00")

    events = await _events(sessionmaker, "ai.budget_topup")
    assert len(events) == 1
    ev = events[0]
    assert ev.actor_user_id == root.id and ev.institution_id == inst.id
    assert ev.detail["reason"] == "Extra end-semester question bank"
    assert ev.detail["amount_inr"] == "500.00" and ev.detail["effective_budget_inr"] == "2500.00"

    overview = (await client.get("/admin/ai/budgets", headers=hs)).json()
    college = next(c for c in overview["colleges"] if c["institution_id"] == inst.id)
    assert college["topup_inr"] == "500.00" and college["effective_budget_inr"] == "2500.00"


async def test_topup_below_80_percent_rearms_the_warning(client, factory, sessionmaker):
    inst, _ = await _college(factory, sessionmaker, "ARM", "2000")
    await factory.user(email="root@example.com", is_super_admin=True)
    await _set_spend(sessionmaker, inst.id, "1700", warned=True)
    hs = await _login(client, "root@example.com")
    r = await client.post(f"/admin/ai/budgets/{inst.id}/topups",
                          json={"amount_inr": "100", "reason": "small"}, headers=hs)
    assert r.json()["warning"] is True  # 1700 of 2100 is still over 80%
    assert (await _spend(sessionmaker, inst.id)).warned_at is not None
    r = await client.post(f"/admin/ai/budgets/{inst.id}/topups",
                          json={"amount_inr": "400.50", "reason": "more"}, headers=hs)
    assert r.json()["warning"] is False and r.json()["topup_inr"] == "500.50"
    assert (await _spend(sessionmaker, inst.id)).warned_at is None


async def test_topup_validation_and_access(client, factory, sessionmaker):
    inst, _ = await _college(factory, sessionmaker, "VAL", "100")
    await factory.user(email="val_admin@example.com", role=RoleName.institution_admin, institution=inst)
    await factory.user(email="root@example.com", is_super_admin=True)
    url = f"/admin/ai/budgets/{inst.id}/topups"
    ha = await _login(client, "val_admin@example.com")
    assert (await client.post(url, json={"amount_inr": "50", "reason": "please"}, headers=ha)).status_code == 403
    hs = await _login(client, "root@example.com")
    for bad in ({"amount_inr": "0", "reason": "zero"}, {"amount_inr": "-5", "reason": "neg"},
                {"amount_inr": "1.234", "reason": "fraction"}, {"amount_inr": "10000001", "reason": "big"}):
        r = await client.post(url, json=bad, headers=hs)
        assert r.status_code == 422 and "Enter a top-up" in r.text
    r = await client.post(url, json={"amount_inr": "50", "reason": "  "}, headers=hs)
    assert r.status_code == 422 and "A reason is required" in r.text
    r = await client.post("/admin/ai/budgets/999999/topups", json={"amount_inr": "50", "reason": "nope"}, headers=hs)
    assert r.status_code == 404
    assert await _events(sessionmaker, "ai.budget_topup") == []

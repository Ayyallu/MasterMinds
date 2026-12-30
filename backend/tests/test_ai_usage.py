"""US-39: AI usage and cost by college, faculty member, course and month."""
from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select

from tests.generation_helpers import run_generation
from app.services import generation_queue
from app.models import (
    AiMonthlySpend, AuditEvent, Course, CourseOffering, GenerationJob, OfferingFaculty, RoleName,
)
from app.services import ai_budget_service
from app.services.ai_usage_service import history_months, months_back
from tests.test_ai_budget_limits import MeteredProvider, _college


async def _login(client, email: str) -> dict:
    r = await client.post("/auth/login", json={"email": email, "password": "Password123!"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def _course(sessionmaker, inst_id: int, code: str, name: str) -> int:
    async with sessionmaker() as s:
        c = Course(institution_id=inst_id, code=code, name=name)
        s.add(c)
        await s.commit()
        return c.id


def test_month_helpers():
    from datetime import date

    assert months_back(date(2026, 2, 1), 3) == date(2025, 11, 1)
    assert history_months(date(2026, 3, 1)) == [
        date(2025, 10, 1), date(2025, 11, 1), date(2025, 12, 1),
        date(2026, 1, 1), date(2026, 2, 1), date(2026, 3, 1)]


async def test_college_view_by_faculty_course_and_month(client, factory, sessionmaker, monkeypatch):
    inst, fac = await _college(factory, sessionmaker, "USE", "1000")
    fac2 = await factory.user(email="use_fac2@example.com", role=RoleName.teacher, institution=inst,
                              full_name="Second Faculty")
    await factory.user(email="use_admin@example.com", role=RoleName.institution_admin, institution=inst)
    other, _ = await _college(factory, sessionmaker, "OTU", "1000")
    dsp = await _course(sessionmaker, inst.id, "EC301", "Digital Signal Processing")
    foreign = await _course(sessionmaker, other.id, "XX1", "Other college course")
    async with sessionmaker() as s:  # both faculty teach DSP (US-40 rule)
        off = CourseOffering(institution_id=inst.id, course_id=dsp, name="EC301 2026")
        s.add(off)
        await s.flush()
        s.add_all([OfferingFaculty(institution_id=inst.id, offering_id=off.id, user_id=u.id) for u in (fac, fac2)])
        await s.commit()
    monkeypatch.setattr(generation_queue, "get_provider", lambda: MeteredProvider())

    async def gen(h, count, course_id=None):
        body = {"question_type": "single_mcq", "count": count}
        if course_id is not None:
            body["course_id"] = course_id
        return await client.post(f"/institutions/{inst.id}/ai/generate", json=body, headers=h)

    h1 = await _login(client, "use_fac@example.com")
    h2 = await _login(client, "use_fac2@example.com")
    assert (await gen(h1, 4, dsp)).status_code == 202       # Rs 60
    assert (await gen(h1, 1)).status_code == 202            # Rs 15, no course
    assert (await gen(h2, 2, dsp)).status_code == 202       # Rs 30
    r = await gen(h1, 1, foreign)
    assert r.status_code == 422 and r.json()["detail"] == "Choose a course of this college"

    # An earlier month (3 months back) and a job in the other college.
    current = ai_budget_service.month_start("Asia/Kolkata")
    earlier = months_back(current, 3)
    async with sessionmaker() as s:
        s.add(AiMonthlySpend(institution_id=inst.id, month=earlier, spent_inr=Decimal("42.5"),
                             reserved_inr=Decimal("0"), job_count=2, topup_inr=Decimal("100")))
        s.add(GenerationJob(institution_id=inst.id, is_global=False, requested_by_user_id=fac2.id,
                            provider="metered", model="meter-1", status="completed", requested_count=3,
                            stored_count=3, cost_inr=Decimal("42.5"), spend_month=earlier, course_id=dsp))
        s.add(GenerationJob(institution_id=other.id, is_global=False, requested_by_user_id=fac.id,
                            provider="metered", model="meter-1", status="completed", requested_count=1,
                            cost_inr=Decimal("99"), spend_month=current))
        await s.commit()

    ha = await _login(client, "use_admin@example.com")
    r = await client.get(f"/institutions/{inst.id}/ai/usage", headers=ha)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["current"]["spent_inr"] == "105.00" and body["current"]["effective_budget_inr"] == "1000.00"
    assert [h["month"] for h in body["history"]] == [m.isoformat() for m in history_months(current)]
    assert body["history"][-1]["spent_inr"] == "105.00" and body["history"][-1]["job_count"] == 3
    assert body["history"][2] == {"month": earlier.isoformat(), "spent_inr": "42.50", "topup_inr": "100.00", "chat_inr": "0.00",
                                  "job_count": 2}
    assert body["month"] == current.isoformat()
    assert [(f["spent_inr"], f["job_count"], f["questions"]) for f in body["by_faculty"]] == [
        ("75.00", 2, 0), ("30.00", 1, 0)]
    assert body["by_faculty"][1]["name"] == "Second Faculty"
    assert body["by_faculty"][0]["user_id"] == fac.id
    assert [(c["code"], c["name"], c["spent_inr"], c["job_count"]) for c in body["by_course"]] == [
        ("EC301", "Digital Signal Processing", "90.00", 2), (None, "No course chosen", "15.00", 1)]

    r = await client.get(f"/institutions/{inst.id}/ai/usage?month={earlier.isoformat()[:7]}", headers=ha)
    body = r.json()
    assert body["month"] == earlier.isoformat()
    assert [(f["name"], f["spent_inr"]) for f in body["by_faculty"]] == [("Second Faculty", "42.50")]
    assert [(c["code"], c["spent_inr"]) for c in body["by_course"]] == [("EC301", "42.50")]

    for bad in ("2020-01", "2026-13", "december", months_back(current, 6).isoformat()[:7]):
        r = await client.get(f"/institutions/{inst.id}/ai/usage", params={"month": bad}, headers=ha)
        assert r.status_code == 422 and r.json()["detail"] == "Choose one of the last 6 months"


async def test_college_view_is_admin_only_and_tenant_scoped(client, factory, sessionmaker):
    inst, _ = await _college(factory, sessionmaker, "ACC", "100")
    other = await factory.institution("ACX")
    await factory.user(email="acx_admin@example.com", role=RoleName.institution_admin, institution=other)
    await factory.user(email="root@example.com", is_super_admin=True)
    url = f"/institutions/{inst.id}/ai/usage"
    assert (await client.get(url, headers=await _login(client, "acc_fac@example.com"))).status_code == 403
    assert (await client.get(url, headers=await _login(client, "acx_admin@example.com"))).status_code == 403
    r = await client.get(url, headers=await _login(client, "root@example.com"))
    assert r.status_code == 200 and r.json()["by_faculty"] == [] and r.json()["unpriced_jobs"] == 0


async def test_unpriced_jobs_are_counted_not_free(client, factory, sessionmaker):
    inst, fac = await _college(factory, sessionmaker, "UNP", "100")
    await factory.user(email="unp_admin@example.com", role=RoleName.institution_admin, institution=inst)
    month = ai_budget_service.month_start("Asia/Kolkata")
    async with sessionmaker() as s:
        s.add(GenerationJob(institution_id=inst.id, is_global=False, requested_by_user_id=fac.id,
                            provider="metered", model="nope", status="completed", requested_count=1,
                            cost_inr=None, spend_month=month))
        await s.commit()
    body = (await client.get(f"/institutions/{inst.id}/ai/usage",
                             headers=await _login(client, "unp_admin@example.com"))).json()
    assert body["unpriced_jobs"] == 1 and body["by_faculty"][0]["unpriced_jobs"] == 1
    assert body["by_faculty"][0]["spent_inr"] == "0.00"


async def test_platform_view(client, factory, sessionmaker):
    hot, _ = await _college(factory, sessionmaker, "HOT", "100")
    cold, _ = await _college(factory, sessionmaker, "CLD", "100")
    root = await factory.user(email="root@example.com", is_super_admin=True)
    month = ai_budget_service.month_start("Asia/Kolkata")
    utc_month = ai_budget_service.month_start("UTC")
    async with sessionmaker() as s:
        s.add(AiMonthlySpend(institution_id=hot.id, month=month, spent_inr=Decimal("85"),
                             reserved_inr=Decimal("0"), job_count=3, topup_inr=Decimal("0")))
        s.add(AiMonthlySpend(institution_id=cold.id, month=month, spent_inr=Decimal("10"),
                             reserved_inr=Decimal("0"), job_count=1, topup_inr=Decimal("0")))
        for cost in ("120", None):
            s.add(GenerationJob(institution_id=None, is_global=True, requested_by_user_id=root.id,
                                provider="metered", model="meter-1", status="completed", requested_count=1,
                                cost_inr=None if cost is None else Decimal(cost), spend_month=utc_month))
        await s.commit()
    hs = await _login(client, "root@example.com")
    body = (await client.get("/admin/ai/usage", headers=hs)).json()
    by_id = {c["institution_id"]: c for c in body["colleges"]}
    assert by_id[hot.id]["percent_used"] == 85 and by_id[hot.id]["above_80"] is True
    assert by_id[cold.id]["above_80"] is False
    assert body["above_80"] == [hot.id] and body["colleges"][0]["institution_id"] == hot.id
    g = body["global_library"]
    assert g["budget_inr"] is None and g["percent_used"] is None
    assert (g["spent_inr"], g["job_count"], g["unpriced_jobs"]) == ("120.00", 2, 1)

    r = await client.put("/admin/ai/global-budget", json={"global_monthly_budget_inr": "500"}, headers=hs)
    assert r.status_code == 200 and r.json() == {"global_monthly_budget_inr": "500.00"}
    g = (await client.get("/admin/ai/usage", headers=hs)).json()["global_library"]
    assert g["budget_inr"] == "500.00" and g["percent_used"] == 24
    r = await client.put("/admin/ai/global-budget", json={"global_monthly_budget_inr": "-1"}, headers=hs)
    assert r.status_code == 422
    r = await client.put("/admin/ai/global-budget", json={"global_monthly_budget_inr": None}, headers=hs)
    assert r.json() == {"global_monthly_budget_inr": None}
    async with sessionmaker() as s:
        events = (await s.scalars(select(AuditEvent).where(AuditEvent.event_type == "ai.global_budget_changed"))).all()
    assert [(e.detail["previous"], e.detail["new"]) for e in events] == [(None, "500.00"), ("500.00", None)]


async def test_platform_view_is_super_admin_only(client, factory, sessionmaker):
    inst, _ = await _college(factory, sessionmaker, "PSA", "100")
    await factory.user(email="psa_admin@example.com", role=RoleName.institution_admin, institution=inst)
    h = await _login(client, "psa_admin@example.com")
    assert (await client.get("/admin/ai/usage", headers=h)).status_code == 403
    assert (await client.put("/admin/ai/global-budget", json={"global_monthly_budget_inr": "5"},
                             headers=h)).status_code == 403


async def test_global_job_is_charged_to_the_utc_month(factory, sessionmaker):
    from app.ai.base import GenerationSpec
    from app.services import generation_service

    _, fac = await _college(factory, sessionmaker, "GLB", "100")
    async with sessionmaker() as s:
        job = await run_generation(
            s, provider=MeteredProvider(), institution_id=None, is_global=True, actor_id=fac.id,
            spec=GenerationSpec(question_type="single_mcq", count=2), course_id=None)
        await s.commit()
    assert job.spend_month == ai_budget_service.month_start("UTC") and job.cost_inr == Decimal("30.0000")

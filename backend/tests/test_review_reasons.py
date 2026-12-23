"""Gap #3 (2026-12-22): a reason is required to send back an exam or question, and the author sees it."""
from __future__ import annotations

from sqlalchemy import select

from app.models import AuditEvent, RoleName

from tests.test_questions import _single_mcq
from tests.test_scoring import _headers


async def _college(factory, code="RR"):
    inst = await factory.institution(code)
    await factory.user(email=f"adm@{code}.edu", role=RoleName.institution_admin, institution=inst)
    await factory.user(email=f"fac@{code}.edu", role=RoleName.teacher, institution=inst)
    return inst


async def test_question_reject_needs_a_reason_and_shows_it(client, factory, sessionmaker):
    inst = await _college(factory)
    fac, adm = await _headers(client, "fac@rr.edu"), await _headers(client, "adm@rr.edu")
    base = f"/institutions/{inst.id}"
    vid = (await client.post(f"{base}/questions", json=_single_mcq(), headers=fac)).json()["version_id"]
    await client.post(f"{base}/versions/{vid}/submit", headers=fac)

    for body in (None, {"reason": "   "}, {"reason": "x" * 501}):
        r = await client.post(f"{base}/versions/{vid}/review?approve=false", json=body, headers=adm)
        assert r.status_code == 422, body
    r = await client.post(f"{base}/versions/{vid}/review?approve=false",
                          json={"reason": "  Two   options are correct "}, headers=adm)
    assert r.json()["status"] == "rejected"

    rows = (await client.post(f"{base}/questions/search", json={}, headers=fac)).json()
    assert rows[0]["review_note"] == "Two options are correct"
    async with sessionmaker() as s:
        [ev] = (await s.execute(select(AuditEvent).where(AuditEvent.event_type == "question.reviewed"))).scalars().all()
    assert ev.detail["reason"] == "Two options are correct"

    # Resubmitted and approved: the old reason is cleared. Approving needs no body.
    await client.post(f"{base}/versions/{vid}/submit", headers=fac)
    assert (await client.post(f"{base}/versions/{vid}/review?approve=true", headers=adm)).json()["status"] == "approved"
    rows = (await client.post(f"{base}/questions/search", json={}, headers=fac)).json()
    assert rows[0]["review_note"] is None


async def test_exam_reject_needs_a_reason_shown_until_approved(client, factory, sessionmaker):
    from app.models import ClassGroup
    from tests.test_scoring import _approved_mcq

    inst = await _college(factory, "RE")
    adm = await _headers(client, "adm@re.edu")
    base = f"/institutions/{inst.id}/exams"
    async with sessionmaker() as s:
        cg = ClassGroup(institution_id=inst.id, name="C", kind="class")
        s.add(cg)
        await s.commit()
        cg_id = cg.id
    await _approved_mcq(sessionmaker, inst.id, 2)
    eid = (await client.post(base, json={"title": "Quiz", "class_group_id": cg_id, "duration_minutes": 30,
                                         "distribution": [{"type": "single_mcq", "count": 2}]}, headers=adm)).json()["id"]
    await client.post(f"{base}/{eid}/submit", headers=adm)

    assert (await client.post(f"{base}/{eid}/reject", headers=adm)).status_code == 422
    bad = await client.post(f"{base}/{eid}/reject", json={"reason": "no"}, headers=adm)
    assert bad.status_code == 422 and "A reason is required" in bad.text
    r = await client.post(f"{base}/{eid}/reject", json={"reason": "Add questions on CO2"}, headers=adm)
    assert r.status_code == 200 and r.json()["status"] == "draft"
    assert r.json()["rejection_reason"] == "Add questions on CO2" and r.json()["rejected_at"]
    assert (await client.get(f"{base}/{eid}", headers=adm)).json()["rejection_reason"] == "Add questions on CO2"
    async with sessionmaker() as s:
        [ev] = (await s.execute(select(AuditEvent).where(AuditEvent.event_type == "exam.rejected"))).scalars().all()
    assert ev.detail == {"reason": "Add questions on CO2"}

    await client.post(f"{base}/{eid}/submit", headers=adm)
    assert (await client.get(f"{base}/{eid}", headers=adm)).json()["rejection_reason"] == "Add questions on CO2"
    ok = await client.post(f"{base}/{eid}/approve", headers=adm)
    assert ok.json()["status"] == "approved" and ok.json()["rejection_reason"] is None

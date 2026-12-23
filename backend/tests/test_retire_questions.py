"""US-13 (gap #6): retire and restore questions."""
from __future__ import annotations

from sqlalchemy import select

from app.models import AuditEvent, RoleName
from tests.test_exams import _exam_payload, _headers, exam_env  # noqa: F401  (fixture)


async def _ids(client, inst_id, headers, **filters):
    r = await client.post(f"/institutions/{inst_id}/questions/search", json=filters, headers=headers)
    assert r.status_code == 200, r.text
    return [row["question_id"] for row in r.json()], r.json()


async def test_retire_hides_from_search_and_pools_then_restore(client, exam_env, sessionmaker):
    inst, cg_id = exam_env  # 3 approved questions
    admin = await _headers(client, "exadmin@example.com")
    teacher = await _headers(client, "exteacher@example.com")
    ids, _ = await _ids(client, inst.id, admin)
    assert len(ids) == 3
    qid = ids[0]

    # Only College Admins retire.
    r = await client.post(f"/institutions/{inst.id}/questions/{qid}/retire", headers=teacher)
    assert r.status_code == 403

    r = await client.post(f"/institutions/{inst.id}/questions/{qid}/retire", headers=admin)
    assert r.json() == {"question_id": qid, "retired": True, "changed": True}
    again = await client.post(f"/institutions/{inst.id}/questions/{qid}/retire", headers=admin)
    assert again.json()["changed"] is False

    active, _ = await _ids(client, inst.id, admin)
    assert qid not in active and len(active) == 2
    retired, rows = await _ids(client, inst.id, admin, retired=True)
    assert retired == [qid] and rows[0]["retired"] is True

    # Retired questions cannot be edited or resubmitted.
    v = await client.post(
        f"/institutions/{inst.id}/questions/{qid}/versions",
        json={"type": "true_false", "text": "Edited", "difficulty": "easy", "marks": 1,
              "options": [{"text": "True", "is_correct": True}, {"text": "False", "is_correct": False}]},
        headers=admin,
    )
    assert v.status_code == 409
    assert v.json()["detail"] == "This question is retired. Restore it before changing it."

    # A new exam needing all 3 questions now falls short.
    created = await client.post(f"/institutions/{inst.id}/exams", json=_exam_payload(cg_id, count=3), headers=teacher)
    eid = created.json()["id"]
    await client.post(f"/institutions/{inst.id}/exams/{eid}/submit", headers=teacher)
    short = await client.post(f"/institutions/{inst.id}/exams/{eid}/approve", headers=admin)
    assert short.status_code == 400 and "Not enough approved questions" in short.json()["detail"]

    r = await client.post(f"/institutions/{inst.id}/questions/{qid}/restore", headers=admin)
    assert r.json() == {"question_id": qid, "retired": False, "changed": True}
    ok = await client.post(f"/institutions/{inst.id}/exams/{eid}/approve", headers=admin)
    assert ok.status_code == 200, ok.text

    async with sessionmaker() as s:
        kinds = (await s.scalars(select(AuditEvent.event_type).where(
            AuditEvent.event_type.in_(["question.retired", "question.restored"])
        ).order_by(AuditEvent.id))).all()
    assert kinds == ["question.retired", "question.restored"]


async def test_retiring_keeps_questions_pinned_in_approved_exams(client, exam_env, factory):
    inst, cg_id = exam_env
    admin = await _headers(client, "exadmin@example.com")
    created = await client.post(f"/institutions/{inst.id}/exams", json=_exam_payload(cg_id, count=3), headers=admin)
    eid = created.json()["id"]
    await client.post(f"/institutions/{inst.id}/exams/{eid}/submit", headers=admin)
    assert (await client.post(f"/institutions/{inst.id}/exams/{eid}/approve", headers=admin)).status_code == 200

    ids, _ = await _ids(client, inst.id, admin)
    for qid in ids:
        await client.post(f"/institutions/{inst.id}/questions/{qid}/retire", headers=admin)
    preview = await client.get(f"/institutions/{inst.id}/exams/{eid}/preview", headers=admin)
    assert preview.status_code == 200
    body = preview.json()
    assert len(body if isinstance(body, list) else body["questions"]) == 3

    # Another college cannot touch this college's questions.
    other = await factory.institution("EY")
    await factory.user(email="eyadmin@example.com", role=RoleName.institution_admin, institution=other)
    oh = await _headers(client, "eyadmin@example.com")
    r = await client.post(f"/institutions/{other.id}/questions/{ids[0]}/restore", headers=oh)
    assert r.status_code == 404

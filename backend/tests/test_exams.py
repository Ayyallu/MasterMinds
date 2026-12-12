from __future__ import annotations

import pytest
from sqlalchemy import select

from app.models import (
    AuditEvent,
    ClassGroup,
    Enrollment,
    EnrollmentStatus,
    Question,
    QuestionOption,
    QuestionStatus,
    QuestionVersion,
    RoleName,
    TeacherAssignment,
)


async def _login(client, **body):
    return await client.post("/auth/login", json=body)


async def _headers(client, email, password="Password123!"):
    r = await _login(client, email=email, password=password)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def _make_approved_questions(sessionmaker, *, institution_id, n, is_global=False):
    async with sessionmaker() as s:
        for i in range(n):
            q = Question(
                institution_id=None if is_global else institution_id,
                is_global=is_global,
            )
            s.add(q)
            await s.flush()
            v = QuestionVersion(
                question_id=q.id, version_no=1, type="single_mcq",
                text=f"Q{i}-{'g' if is_global else 'p'}-{institution_id}",
                difficulty="easy", marks=2,
                status=QuestionStatus.approved.value,
            )
            s.add(v)
            await s.flush()
            s.add_all([
                QuestionOption(question_version_id=v.id, text="a", is_correct=True, order_index=0),
                QuestionOption(question_version_id=v.id, text="b", is_correct=False, order_index=1),
            ])
        await s.commit()


@pytest.fixture
async def exam_env(client, factory, sessionmaker):
    inst = await factory.institution("EX")
    admin = await factory.user(
        email="exadmin@example.com", role=RoleName.institution_admin, institution=inst
    )
    teacher = await factory.user(
        email="exteacher@example.com", role=RoleName.teacher, institution=inst
    )
    async with sessionmaker() as s:
        cg = ClassGroup(institution_id=inst.id, name="Class-A", kind="class")
        s.add(cg)
        await s.flush()
        s.add(TeacherAssignment(
            institution_id=inst.id, teacher_user_id=teacher.id, class_group_id=cg.id
        ))
        await s.commit()
        cg_id = cg.id
    await _make_approved_questions(sessionmaker, institution_id=inst.id, n=3)
    return inst, cg_id


def _exam_payload(cg_id, count=2):
    return {
        "title": "Midterm",
        "class_group_id": cg_id,
        "duration_minutes": 60,
        "distribution": [{"type": "single_mcq", "count": count}],
    }


async def test_teacher_authors_admin_approves(client, exam_env):
    inst, cg_id = exam_env
    teacher = await _headers(client, "exteacher@example.com")
    admin = await _headers(client, "exadmin@example.com")

    created = await client.post(
        f"/institutions/{inst.id}/exams", json=_exam_payload(cg_id), headers=teacher
    )
    assert created.status_code == 201, created.text
    eid = created.json()["id"]

    sub = await client.post(
        f"/institutions/{inst.id}/exams/{eid}/submit", headers=teacher
    )
    assert sub.json()["status"] == "awaiting_approval"

    # Teacher cannot approve.
    denied = await client.post(
        f"/institutions/{inst.id}/exams/{eid}/approve", headers=teacher
    )
    assert denied.status_code == 403

    appr = await client.post(
        f"/institutions/{inst.id}/exams/{eid}/approve", headers=admin
    )
    assert appr.status_code == 200
    body = appr.json()
    assert body["status"] == "approved"
    assert body["frozen"] is True
    assert body["num_questions"] == 2


async def test_teacher_cannot_schedule(client, exam_env):
    inst, cg_id = exam_env
    teacher = await _headers(client, "exteacher@example.com")
    created = await client.post(
        f"/institutions/{inst.id}/exams", json=_exam_payload(cg_id), headers=teacher
    )
    eid = created.json()["id"]
    r = await client.post(
        f"/institutions/{inst.id}/exams/{eid}/schedule",
        json={"start_at": "2027-01-01T09:00:00Z", "end_at": "2027-01-01T10:00:00Z"},
        headers=teacher,
    )
    assert r.status_code == 403


async def test_insufficient_pool_blocks_approval(client, exam_env):
    inst, cg_id = exam_env  # only 3 approved questions exist
    teacher = await _headers(client, "exteacher@example.com")
    admin = await _headers(client, "exadmin@example.com")
    created = await client.post(
        f"/institutions/{inst.id}/exams", json=_exam_payload(cg_id, count=10),
        headers=teacher,
    )
    eid = created.json()["id"]
    await client.post(f"/institutions/{inst.id}/exams/{eid}/submit", headers=teacher)
    appr = await client.post(
        f"/institutions/{inst.id}/exams/{eid}/approve", headers=admin
    )
    assert appr.status_code == 400
    detail = appr.json()["detail"]
    assert "Not enough approved questions" in detail
    assert "{" not in detail  # plain words, not a dump of the rule data


async def test_invalid_transition_rejected(client, exam_env):
    inst, cg_id = exam_env
    teacher = await _headers(client, "exteacher@example.com")
    admin = await _headers(client, "exadmin@example.com")
    created = await client.post(
        f"/institutions/{inst.id}/exams", json=_exam_payload(cg_id), headers=teacher
    )
    eid = created.json()["id"]
    # Approve directly from draft (not awaiting) -> invalid transition 409.
    r = await client.post(
        f"/institutions/{inst.id}/exams/{eid}/approve", headers=admin
    )
    assert r.status_code == 409


async def test_frozen_requires_reopen_to_edit(client, exam_env):
    inst, cg_id = exam_env
    teacher = await _headers(client, "exteacher@example.com")
    admin = await _headers(client, "exadmin@example.com")
    created = await client.post(
        f"/institutions/{inst.id}/exams", json=_exam_payload(cg_id), headers=teacher
    )
    eid = created.json()["id"]
    await client.post(f"/institutions/{inst.id}/exams/{eid}/submit", headers=teacher)
    await client.post(f"/institutions/{inst.id}/exams/{eid}/approve", headers=admin)

    # Editing a frozen (approved) exam is blocked.
    edit = await client.put(
        f"/institutions/{inst.id}/exams/{eid}",
        json=_exam_payload(cg_id, count=1), headers=teacher,
    )
    assert edit.status_code == 409

    # Reopen returns to draft (renewed approval required) and clears the freeze.
    reopen = await client.post(
        f"/institutions/{inst.id}/exams/{eid}/reopen", headers=admin
    )
    assert reopen.json()["status"] == "draft" and reopen.json()["frozen"] is False
    edit2 = await client.put(
        f"/institutions/{inst.id}/exams/{eid}",
        json=_exam_payload(cg_id, count=1), headers=teacher,
    )
    assert edit2.status_code == 200


async def test_preview_hides_answer_keys(client, exam_env):
    inst, cg_id = exam_env
    teacher = await _headers(client, "exteacher@example.com")
    admin = await _headers(client, "exadmin@example.com")
    created = await client.post(
        f"/institutions/{inst.id}/exams", json=_exam_payload(cg_id), headers=teacher
    )
    eid = created.json()["id"]
    await client.post(f"/institutions/{inst.id}/exams/{eid}/submit", headers=teacher)
    await client.post(f"/institutions/{inst.id}/exams/{eid}/approve", headers=admin)

    preview = await client.get(
        f"/institutions/{inst.id}/exams/{eid}/preview", headers=teacher
    )
    rows = preview.json()
    assert len(rows) == 2
    for q in rows:
        for opt in q["options"]:
            assert opt["is_correct"] is None


async def test_schedule_flow(client, exam_env):
    inst, cg_id = exam_env
    teacher = await _headers(client, "exteacher@example.com")
    admin = await _headers(client, "exadmin@example.com")
    created = await client.post(
        f"/institutions/{inst.id}/exams", json=_exam_payload(cg_id), headers=teacher
    )
    eid = created.json()["id"]
    await client.post(f"/institutions/{inst.id}/exams/{eid}/submit", headers=teacher)
    await client.post(f"/institutions/{inst.id}/exams/{eid}/approve", headers=admin)
    sched = await client.post(
        f"/institutions/{inst.id}/exams/{eid}/schedule",
        json={"start_at": "2027-01-01T09:00:00Z", "end_at": "2027-01-01T10:00:00Z",
              "timezone": "America/New_York"},
        headers=admin,
    )
    assert sched.json()["status"] == "scheduled"


async def test_teacher_scope_denied_unassigned_class(client, exam_env, factory, sessionmaker):
    inst, cg_id = exam_env
    # A second class group the teacher is NOT assigned to.
    async with sessionmaker() as s:
        cg2 = ClassGroup(institution_id=inst.id, name="Class-B", kind="class")
        s.add(cg2)
        await s.commit()
        cg2_id = cg2.id
    teacher = await _headers(client, "exteacher@example.com")
    r = await client.post(
        f"/institutions/{inst.id}/exams", json=_exam_payload(cg2_id), headers=teacher
    )
    assert r.status_code == 403


async def test_global_approved_questions_fill_pool(client, factory, sessionmaker):
    inst = await factory.institution("EXG")
    await factory.user(
        email="exgadmin@example.com", role=RoleName.institution_admin, institution=inst
    )
    async with sessionmaker() as s:
        cg = ClassGroup(institution_id=inst.id, name="C", kind="class")
        s.add(cg)
        await s.commit()
        cg_id = cg.id
    # No private questions; only approved GLOBAL ones.
    await _make_approved_questions(sessionmaker, institution_id=inst.id, n=2, is_global=True)
    admin = await _headers(client, "exgadmin@example.com")

    async def _new_exam():
        created = await client.post(
            f"/institutions/{inst.id}/exams", json=_exam_payload(cg_id, count=2),
            headers=admin,
        )
        eid = created.json()["id"]
        await client.post(f"/institutions/{inst.id}/exams/{eid}/submit", headers=admin)
        return eid

    # Global questions are NOT used until the institution adopts them
    # (an un-adopted global question may belong to another subject).
    eid = await _new_exam()
    appr = await client.post(
        f"/institutions/{inst.id}/exams/{eid}/approve", headers=admin
    )
    assert appr.status_code == 400 and "Not enough approved questions" in appr.text

    search = await client.post("/global/library/search", json={}, headers=admin)
    ids = [q["version_id"] for q in search.json()]
    assert len(ids) == 2
    adopt = await client.post(
        f"/institutions/{inst.id}/library/adopt", json={"version_ids": ids},
        headers=admin,
    )
    assert adopt.status_code == 200 and adopt.json()["adopted"] == 2

    appr = await client.post(
        f"/institutions/{inst.id}/exams/{eid}/approve", headers=admin
    )
    assert appr.status_code == 200 and appr.json()["num_questions"] == 2



async def test_exam_class_group_lookup_is_scoped_to_teacher_assignments(client, exam_env, sessionmaker):
    inst, assigned_group_id = exam_env
    async with sessionmaker() as session:
        other = ClassGroup(
            institution_id=inst.id,
            name="Unassigned Class",
            kind="class",
        )
        session.add(other)
        await session.commit()
        other_id = other.id

    teacher = await _headers(client, "exteacher@example.com")
    response = await client.get(
        f"/institutions/{inst.id}/class-groups/available-for-exam",
        headers=teacher,
    )
    assert response.status_code == 200
    assert [row["id"] for row in response.json()] == [assigned_group_id]
    assert other_id not in [row["id"] for row in response.json()]

    admin = await _headers(client, "exadmin@example.com")
    admin_response = await client.get(
        f"/institutions/{inst.id}/class-groups/available-for-exam",
        headers=admin,
    )
    assert admin_response.status_code == 200
    assert {row["id"] for row in admin_response.json()} == {
        assigned_group_id,
        other_id,
    }


async def test_exam_defaults_to_institution_time_zone(client, factory, sessionmaker):
    from app.models import Institution

    inst = await factory.institution("TZI")
    async with sessionmaker() as s:
        row = await s.get(Institution, inst.id)
        row.time_zone = "Asia/Kolkata"
        await s.commit()
    await factory.user(email="tzadmin@example.com", role=RoleName.institution_admin, institution=inst)
    login = await client.post("/auth/login", json={"email": "tzadmin@example.com", "password": "Password123!"})
    h = {"Authorization": f"Bearer {login.json()['access_token']}"}
    created = await client.post(
        f"/institutions/{inst.id}/exams",
        json={"title": "TZ", "duration_minutes": 30, "distribution": [{"count": 1}]},
        headers=h,
    )
    assert created.status_code == 201, created.text
    assert created.json()["timezone"] == "Asia/Kolkata"
    bad = await client.post(
        f"/institutions/{inst.id}/exams",
        json={"title": "TZ", "timezone": "Mars/Base", "distribution": [{"count": 1}]},
        headers=h,
    )
    assert bad.status_code == 422


# --- US-02: cancel and archive ------------------------------------------------

async def _scheduled_future_exam(client, inst, cg_id, admin):
    created = await client.post(
        f"/institutions/{inst.id}/exams", json=_exam_payload(cg_id), headers=admin
    )
    eid = created.json()["id"]
    await client.post(f"/institutions/{inst.id}/exams/{eid}/submit", headers=admin)
    await client.post(f"/institutions/{inst.id}/exams/{eid}/approve", headers=admin)
    await client.post(
        f"/institutions/{inst.id}/exams/{eid}/schedule",
        json={"start_at": "2034-01-01T09:00:00Z", "end_at": "2034-01-01T10:00:00Z"},
        headers=admin,
    )
    return eid


async def test_admin_cancels_scheduled_exam_hidden_from_students(
    client, exam_env, factory, sessionmaker
):
    inst, cg_id = exam_env
    student = await factory.user(
        email="exstudent@example.com", role=RoleName.student, institution=inst
    )
    async with sessionmaker() as s:
        s.add(Enrollment(
            institution_id=inst.id, student_user_id=student.id,
            class_group_id=cg_id, status=EnrollmentStatus.active.value,
        ))
        await s.commit()
    admin = await _headers(client, "exadmin@example.com")
    sh = await _headers(client, "exstudent@example.com")
    eid = await _scheduled_future_exam(client, inst, cg_id, admin)
    before = (await client.get("/student/exams", headers=sh)).json()
    assert eid in [e["id"] for e in before]

    res = await client.post(
        f"/institutions/{inst.id}/exams/{eid}/cancel",
        json={"reason": "  Exam moved to next term  "}, headers=admin,
    )
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "cancelled"
    after = (await client.get("/student/exams", headers=sh)).json()
    assert eid not in [e["id"] for e in after]

    # Idempotent, and nothing can move a cancelled exam on.
    again = await client.post(
        f"/institutions/{inst.id}/exams/{eid}/cancel", json={"reason": "again"}, headers=admin
    )
    assert again.status_code == 200 and again.json()["status"] == "cancelled"
    assert (await client.post(
        f"/institutions/{inst.id}/exams/{eid}/reopen", headers=admin
    )).status_code == 409

    async with sessionmaker() as s:
        event = (await s.execute(
            select(AuditEvent).where(
                AuditEvent.event_type == "exam.cancelled", AuditEvent.target == str(eid)
            )
        )).scalar_one()
    assert event.detail["reason"] == "Exam moved to next term"
    assert event.detail["previous_status"] == "scheduled"


async def test_cancel_requires_reason_and_admin(client, exam_env):
    inst, cg_id = exam_env
    teacher = await _headers(client, "exteacher@example.com")
    admin = await _headers(client, "exadmin@example.com")
    created = await client.post(
        f"/institutions/{inst.id}/exams", json=_exam_payload(cg_id), headers=teacher
    )
    eid = created.json()["id"]
    url = f"/institutions/{inst.id}/exams/{eid}/cancel"
    assert (await client.post(url, json={"reason": "   "}, headers=admin)).status_code == 422
    assert (await client.post(url, json={}, headers=admin)).status_code == 422
    assert (await client.post(url, json={"reason": "No longer needed"}, headers=teacher)).status_code == 403
    ok = await client.post(url, json={"reason": "No longer needed"}, headers=admin)
    assert ok.json()["status"] == "cancelled"


async def test_live_exam_cannot_be_cancelled(client, exam_env):
    inst, cg_id = exam_env
    admin = await _headers(client, "exadmin@example.com")
    created = await client.post(
        f"/institutions/{inst.id}/exams", json=_exam_payload(cg_id), headers=admin
    )
    eid = created.json()["id"]
    await client.post(f"/institutions/{inst.id}/exams/{eid}/submit", headers=admin)
    await client.post(f"/institutions/{inst.id}/exams/{eid}/approve", headers=admin)
    await client.post(
        f"/institutions/{inst.id}/exams/{eid}/schedule",
        json={"start_at": "2020-01-01T09:00:00Z", "end_at": "2035-01-01T10:00:00Z"},
        headers=admin,
    )
    res = await client.post(
        f"/institutions/{inst.id}/exams/{eid}/cancel",
        json={"reason": "Too late"}, headers=admin,
    )
    assert res.status_code == 409
    assert "Close the exam instead" in res.json()["detail"]
    got = (await client.get(f"/institutions/{inst.id}/exams/{eid}", headers=admin)).json()
    assert got["status"] == "live"


async def test_archive_refused_before_results_published(client, exam_env):
    inst, cg_id = exam_env
    admin = await _headers(client, "exadmin@example.com")
    eid = await _scheduled_future_exam(client, inst, cg_id, admin)
    res = await client.post(f"/institutions/{inst.id}/exams/{eid}/archive", headers=admin)
    assert res.status_code == 409
    assert "results are published" in res.json()["detail"]

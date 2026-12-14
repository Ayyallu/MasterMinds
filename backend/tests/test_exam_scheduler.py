"""US-20: exams go live, close and auto-publish on the clock with no traffic."""
from __future__ import annotations

import asyncio
import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import Settings, get_settings
from app.models import (
    AttemptStatus,
    AuditEvent,
    Exam,
    ExamAttempt,
    ExamStatus,
    Institution,
    InstitutionStatus,
    User,
)
from app.services import scheduler_service

from tests.test_scoring import _complete_attempt, _headers, _set_rule, scored_env  # noqa: F401


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _audit(sessionmaker, event_type, eid):
    async with sessionmaker() as s:
        return list((await s.execute(
            select(AuditEvent).where(AuditEvent.event_type == event_type, AuditEvent.target == str(eid))
        )).scalars())


async def _start_open_attempt(client, eid, sh):
    start = await client.post(f"/exams/{eid}/attempts/start", headers=sh)
    assert start.status_code in (200, 201), start.text
    aid = start.json()["id"]
    q = start.json()["questions"][0]
    oid = next(o["id"] for o in q["options"] if o["text"] == "a")
    await client.put(
        f"/attempts/{aid}/answers/{q['question_version_id']}",
        json={"selected_option_ids": [oid]}, headers=sh,
    )
    return aid


async def _end_window(sessionmaker, eid, aid=None, minutes_ago=2):
    past = _now() - timedelta(minutes=minutes_ago)
    async with sessionmaker() as s:
        exam = await s.get(Exam, eid)
        exam.end_at = past
        if aid is not None:
            attempt = await s.get(ExamAttempt, aid)
            attempt.deadline_at = past
        await s.commit()


async def test_exam_closes_with_no_traffic(client, scored_env, sessionmaker):
    inst, eid = scored_env
    sh = await _headers(client, "scstudent@example.com")
    aid = await _start_open_attempt(client, eid, sh)
    await _end_window(sessionmaker, eid, aid)

    result = await scheduler_service.run_tick()
    assert result["exams_advanced"] == 1

    async with sessionmaker() as s:
        exam = await s.get(Exam, eid)
        attempt = await s.get(ExamAttempt, aid)
    assert exam.status == ExamStatus.closed.value  # manual rule: waits for an admin
    assert exam.results_published is False
    assert attempt.status == AttemptStatus.submitted.value and attempt.auto_submitted is True
    [event] = await _audit(sessionmaker, "exam.closed", eid)
    assert event.actor_user_id is None
    assert event.detail == {"automatic": True, "auto_submitted_attempts": 1}


async def test_after_close_exam_publishes_on_schedule(client, scored_env, sessionmaker):
    inst, eid = scored_env
    await _set_rule(sessionmaker, eid)
    sh = await _headers(client, "scstudent@example.com")
    aid = await _start_open_attempt(client, eid, sh)
    await _end_window(sessionmaker, eid, aid)

    await scheduler_service.run_tick()

    async with sessionmaker() as s:
        exam = await s.get(Exam, eid)
    assert exam.status == ExamStatus.published.value and exam.results_published is True
    assert len(await _audit(sessionmaker, "exam.closed", eid)) == 1
    [published] = await _audit(sessionmaker, "results.published", eid)
    assert published.detail["automatic"] is True and published.detail["scored_attempts"] == 1
    # The student sees the score without anyone having opened the exam.
    result = await client.get(f"/attempts/{aid}/result", headers=sh)
    assert result.status_code == 200 and result.json()["awarded_marks"] == 2


async def test_scheduled_exam_goes_live_on_time(client, scored_env, sessionmaker):
    inst, eid = scored_env
    async with sessionmaker() as s:
        exam = await s.get(Exam, eid)
        exam.status = ExamStatus.scheduled.value
        exam.start_at = _now() - timedelta(seconds=30)
        exam.end_at = _now() + timedelta(hours=1)
        await s.commit()
    assert (await scheduler_service.run_tick())["exams_advanced"] == 1
    async with sessionmaker() as s:
        assert (await s.get(Exam, eid)).status == ExamStatus.live.value
    assert await _audit(sessionmaker, "exam.closed", eid) == []


async def test_running_twice_is_safe(client, scored_env, sessionmaker):
    inst, eid = scored_env
    await _set_rule(sessionmaker, eid)
    sh = await _headers(client, "scstudent@example.com")
    aid = await _start_open_attempt(client, eid, sh)
    await _end_window(sessionmaker, eid, aid)

    first = await scheduler_service.run_tick()
    second = await scheduler_service.run_tick()
    assert first["exams_advanced"] == 1 and second["exams_advanced"] == 0
    # A later read on the request path does not repeat it either.
    admin = await _headers(client, "scadmin@example.com")
    await client.get(f"/institutions/{inst.id}/exams", headers=admin)
    assert len(await _audit(sessionmaker, "exam.closed", eid)) == 1
    assert len(await _audit(sessionmaker, "results.published", eid)) == 1


async def test_request_path_close_is_audited_once(client, scored_env, sessionmaker):
    """Without the scheduler, the first read after the end time closes it (once)."""
    inst, eid = scored_env
    await _end_window(sessionmaker, eid)
    admin = await _headers(client, "scadmin@example.com")
    for _ in range(2):
        await client.get(f"/institutions/{inst.id}/exams", headers=admin)
    assert len(await _audit(sessionmaker, "exam.closed", eid)) == 1


async def test_admin_close_is_not_double_audited(client, scored_env, sessionmaker):
    inst, eid = scored_env
    admin = await _headers(client, "scadmin@example.com")
    await client.post(f"/institutions/{inst.id}/exams/{eid}/close", headers=admin)
    await scheduler_service.run_tick()
    [event] = await _audit(sessionmaker, "exam.closed", eid)
    assert event.actor_user_id is not None


async def test_expired_attempt_submitted_while_exam_still_live(client, scored_env, sessionmaker):
    inst, eid = scored_env
    sh = await _headers(client, "scstudent@example.com")
    aid = await _start_open_attempt(client, eid, sh)
    deadline = _now() - timedelta(minutes=1)
    async with sessionmaker() as s:
        (await s.get(ExamAttempt, aid)).deadline_at = deadline
        await s.commit()

    assert (await scheduler_service.run_tick())["attempts_submitted"] == 1
    async with sessionmaker() as s:
        attempt = await s.get(ExamAttempt, aid)
        exam = await s.get(Exam, eid)
    assert attempt.status == AttemptStatus.submitted.value and attempt.auto_submitted
    assert exam.status == ExamStatus.live.value


async def test_tick_endpoint_needs_the_secret(client, monkeypatch, scored_env, sessionmaker):
    inst, eid = scored_env
    await _end_window(sessionmaker, eid)
    settings = get_settings()
    monkeypatch.setattr(settings, "scheduler_secret", "")
    assert (await client.post("/internal/scheduler/tick")).status_code == 404

    secret = "s" * 40
    monkeypatch.setattr(settings, "scheduler_secret", secret)
    assert (await client.post("/internal/scheduler/tick")).status_code == 403
    bad = await client.post("/internal/scheduler/tick", headers={"X-Scheduler-Secret": "x" * 40})
    assert bad.status_code == 403
    ok = await client.post("/internal/scheduler/tick", headers={"X-Scheduler-Secret": secret})
    assert ok.status_code == 200 and ok.json()["exams_advanced"] == 1
    async with sessionmaker() as s:
        assert (await s.get(Exam, eid)).status == ExamStatus.closed.value


def test_short_scheduler_secret_refused():
    with pytest.raises(RuntimeError, match="scheduler_secret"):
        Settings(scheduler_secret="short").validate_production_secrets()


# --- Real PostgreSQL: two scheduler instances at the same moment -------------
PG_URL = os.getenv("PG_TEST_DATABASE_URL")
pg_only = pytest.mark.skipif(not PG_URL, reason="set PG_TEST_DATABASE_URL to a migrated PostgreSQL DB")


@pg_only
async def test_two_instances_close_exam_exactly_once():
    engines = [create_async_engine(PG_URL, pool_size=5) for _ in range(2)]
    makers = [async_sessionmaker(e, class_=AsyncSession, expire_on_commit=False) for e in engines]
    a, b = makers
    tag = uuid.uuid4().hex[:10]
    past = _now() - timedelta(minutes=2)
    async with a() as s:
        inst = Institution(name=f"Sched {tag}", code=f"SCH{tag}", status=InstitutionStatus.active.value)
        s.add(inst)
        await s.flush()
        student = User(full_name="Synthetic Student", email=f"sched-{tag}@example.com",
                       hashed_password="x", status="active")
        s.add(student)
        await s.flush()
        exams = []
        for i in range(5):
            exam = Exam(institution_id=inst.id, title=f"E{i}", status=ExamStatus.live.value,
                        start_at=past - timedelta(hours=1), end_at=past,
                        result_release_rule="after_close")
            s.add(exam)
            await s.flush()
            s.add(ExamAttempt(exam_id=exam.id, institution_id=inst.id, student_user_id=student.id,
                              status=AttemptStatus.in_progress.value, snapshot={"questions": []},
                              started_at=past - timedelta(minutes=30), deadline_at=past))
            exams.append(exam.id)
        await s.commit()
        inst_id, student_id = inst.id, student.id
    try:
        await asyncio.gather(*(scheduler_service.run_tick(maker=m) for m in (a, b, a, b)))
        async with a() as s:
            closed = (await s.execute(select(func.count()).select_from(AuditEvent).where(
                AuditEvent.event_type == "exam.closed", AuditEvent.institution_id == inst_id))).scalar_one()
            published = (await s.execute(select(func.count()).select_from(AuditEvent).where(
                AuditEvent.event_type == "results.published", AuditEvent.institution_id == inst_id))).scalar_one()
            statuses = set((await s.execute(select(Exam.status).where(Exam.institution_id == inst_id))).scalars())
            open_attempts = (await s.execute(select(func.count()).select_from(ExamAttempt).where(
                ExamAttempt.institution_id == inst_id,
                ExamAttempt.status == AttemptStatus.in_progress.value))).scalar_one()
        assert closed == 5 and published == 5
        assert statuses == {ExamStatus.published.value}
        assert open_attempts == 0
    finally:
        async with a() as s:
            from app.models import AttemptScore, ScoreHistory

            attempt_ids = select(ExamAttempt.id).where(ExamAttempt.institution_id == inst_id)
            await s.execute(delete(ScoreHistory).where(ScoreHistory.attempt_id.in_(attempt_ids)))
            await s.execute(delete(AttemptScore).where(AttemptScore.attempt_id.in_(attempt_ids)))
            await s.execute(delete(AuditEvent).where(AuditEvent.institution_id == inst_id))
            await s.execute(delete(ExamAttempt).where(ExamAttempt.institution_id == inst_id))
            await s.execute(delete(Exam).where(Exam.institution_id == inst_id))
            await s.execute(delete(User).where(User.id == student_id))
            await s.execute(delete(Institution).where(Institution.id == inst_id))
            await s.commit()
        for e in engines:
            await e.dispose()

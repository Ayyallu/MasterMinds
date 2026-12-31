"""Two people doing the same thing at the same moment (PostgreSQL only)."""
from __future__ import annotations

import asyncio
import os
import uuid
from collections import Counter

import pytest
import pytest_asyncio
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import create_async_engine

from app.models import (
    AttemptScore, AuditEvent, ClassGroup, Enrollment, EnrollmentStatus, Exam, ExamQuestion, RoleName, ScoreHistory,
)
from app.services import scheduler_service
from tests.test_descriptive_questions import _approved_descriptive
from tests.test_scoring import _approved_mcq, _headers

pytestmark = pytest.mark.skipif(not os.getenv("PG_TEST_DATABASE_URL"), reason="needs PostgreSQL")


@pytest_asyncio.fixture
async def engine():
    eng = create_async_engine(os.environ["PG_TEST_DATABASE_URL"], pool_size=12)
    yield eng
    await eng.dispose()


async def _college(client, factory, sessionmaker, *, students, rule="after_close"):
    tag = uuid.uuid4().hex[:10]
    inst = await factory.institution(tag)
    for who in ("a1", "a2"):
        await factory.user(email=f"{who}{tag}@example.com", role=RoleName.institution_admin, institution=inst)
    people = [
        await factory.user(email=f"s{i}{tag}@example.com", role=RoleName.student, institution=inst,
                           register_number=f"R{i}")
        for i in range(students)
    ]
    async with sessionmaker() as s:
        group = ClassGroup(institution_id=inst.id, name="C", kind="class")
        s.add(group)
        await s.flush()
        s.add_all([Enrollment(institution_id=inst.id, student_user_id=p.id, class_group_id=group.id,
                              status=EnrollmentStatus.active.value) for p in people])
        await s.commit()
    await _approved_mcq(sessionmaker, inst.id, 1)
    essay = await _approved_descriptive(sessionmaker, inst.id, "essay", 10)
    admins = [await _headers(client, f"{who}{tag}@example.com") for who in ("a1", "a2")]
    base = f"/institutions/{inst.id}"
    r = await client.post(f"{base}/exams", headers=admins[0], json={
        "title": "Race", "class_group_id": group.id, "duration_minutes": 60, "result_release_rule": rule,
        "distribution": [{"type": "single_mcq", "count": 1}, {"type": "essay", "count": 1}]})
    assert r.status_code == 201, r.text
    url = f"{base}/exams/{r.json()['id']}"
    assert (await client.post(f"{url}/submit", headers=admins[0])).status_code == 200
    return {"id": r.json()["id"], "inst": inst.id, "base": base, "url": url, "admins": admins, "essay": essay,
            "students": [f"s{i}{tag}@example.com" for i in range(students)]}


async def _sat(client, college, *, text="Written"):
    """Everybody has written the exam, and it is closed."""
    admin = college["admins"][0]
    assert (await client.post(f"{college['url']}/approve", headers=admin)).status_code == 200
    r = await client.post(f"{college['url']}/schedule", headers=admin,
                          json={"start_at": "2020-01-01T00:00:00Z", "end_at": "2035-01-01T00:00:00Z"})
    assert r.status_code == 200, r.text
    attempts = []
    for email in college["students"]:
        sh = await _headers(client, email)
        paper = (await client.post(f"/exams/{college['id']}/attempts/start", headers=sh)).json()
        await client.put(f"/attempts/{paper['id']}/answers/{college['essay']}", json={"text": text}, headers=sh)
        await client.post(f"/attempts/{paper['id']}/submit", headers=sh)
        attempts.append(paper["id"])
    assert (await client.post(f"{college['url']}/close", headers=admin)).status_code == 200
    return attempts


async def _at_once(*calls):
    return await asyncio.wait_for(asyncio.gather(*calls), 30)


async def test_marking_at_once_releases_the_results_once(client, factory, sessionmaker):
    college = await _college(client, factory, sessionmaker, students=6)
    attempts = await _sat(client, college)

    def mark(i, aid):
        return client.put(f"{college['base']}/attempts/{aid}/marks/{college['essay']}", json={"marks": 5},
                          headers=college["admins"][i % 2])

    for start in (0, 3):  # everybody marks while the scheduler and the report look at the exam
        some = attempts[start:start + 3]
        got = await _at_once(
            *[mark(i, a) for i, a in enumerate(some)],
            client.get(f"{college['url']}/report", headers=college["admins"][0]),
            scheduler_service.run_tick(),
        )
        assert [r.status_code for r in got[:4]] == [200] * 4
    looks = await _at_once(*[client.get(f"{college['url']}/report", headers=college["admins"][i % 2]) for i in range(6)])
    assert {r.status_code for r in looks} == {200}
    async with sessionmaker() as s:
        assert (await s.get(Exam, college["id"])).results_published is True
        assert await s.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.institution_id == college["inst"], AuditEvent.event_type == "results.published")) == 1
        versions = Counter((await s.execute(
            select(ScoreHistory.attempt_id, ScoreHistory.score_version)
            .where(ScoreHistory.attempt_id.in_(attempts)))).all())
        assert set(versions.values()) == {1}


async def test_two_approvers_at_once(client, factory, sessionmaker):
    college = await _college(client, factory, sessionmaker, students=0)
    got = await _at_once(*[client.post(f"{college['url']}/approve", headers=h) for h in college["admins"]])
    assert sorted(r.status_code for r in got) == [200, 409]
    async with sessionmaker() as s:
        assert await s.scalar(select(func.count()).select_from(ExamQuestion).where(
            ExamQuestion.exam_id == college["id"])) == 2


async def test_approving_and_sending_back_at_once(client, factory, sessionmaker):
    college = await _college(client, factory, sessionmaker, students=0)
    one, two = college["admins"]
    got = await _at_once(
        client.post(f"{college['url']}/approve", headers=one),
        client.post(f"{college['url']}/reject", json={"reason": "Too short"}, headers=two),
    )
    # Approved first, it can still go back to draft; never approved after it was sent back.
    exam = (await client.get(college["url"], headers=one)).json()
    async with sessionmaker() as s:
        pinned = await s.scalar(select(func.count()).select_from(ExamQuestion).where(
            ExamQuestion.exam_id == college["id"]))
    assert 200 in [r.status_code for r in got]
    if got[0].status_code == 200 and got[1].status_code != 200:
        assert exam["status"] == "approved" and pinned == 2
    else:
        assert exam["status"] == "draft"


async def test_scoring_at_once_keeps_a_correction(client, factory, sessionmaker):
    college = await _college(client, factory, sessionmaker, students=4, rule="manual")
    attempts = await _sat(client, college, text="")
    one, two = college["admins"]
    assert (await client.post(f"{college['url']}/score", headers=one)).status_code == 200
    got = await _at_once(*[
        client.post(f"{college['base']}/attempts/{a}/correct", json={"awarded_marks": 7, "reason": "Checked again"},
                    headers=two) for a in attempts
    ], *[client.post(f"{college['url']}/score", headers=one) for _ in range(3)])
    assert {r.status_code for r in got} == {200}
    async with sessionmaker() as s:
        assert set(await s.scalars(select(AttemptScore.awarded_marks).where(
            AttemptScore.attempt_id.in_(attempts)))) == {7}

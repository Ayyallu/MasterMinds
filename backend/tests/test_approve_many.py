"""US-110: approve or submit many questions at once."""
from __future__ import annotations

import asyncio
import os

import pytest
from sqlalchemy import func, select

from app.models import AuditEvent, Notification, QuestionVersion, RoleName
from tests.test_hod import _mcq, _setup
from tests.test_offerings import _headers


async def _questions(client, base, headers, course_id, n, *, submit=True):
    ids = []
    for i in range(n):
        body = {**_mcq(course_id), "text": f"Course {course_id} question {i} by {headers['Authorization'][-6:]}"}
        r = await client.post(f"{base}/questions", json=body, headers=headers)
        assert r.status_code == 201, r.text
        ids.append(r.json()["version_id"])
        if submit:
            assert (await client.post(f"{base}/versions/{ids[-1]}/submit", headers=headers)).status_code == 200
    return ids


async def _env(client, factory, sessionmaker):
    c = await _setup(client, factory, sessionmaker)
    await client.put(f"{c['base']}/departments/{c['cse']}/hod", json={"user_id": c["iyer"].id}, headers=c["h"])
    rows = (await client.get(f"{c['base']}/courses", headers=c["h"])).json()
    c["courses"] = {x["code"]: x["id"] for x in rows}
    c["rao_h"] = await _headers(client, "rao@COL1.edu")
    c["hod_h"] = await _headers(client, "iyer@COL1.edu")
    return c


async def _count(sessionmaker, event):
    async with sessionmaker() as s:
        return await s.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.event_type == event))


async def test_good_ones_are_approved_and_the_others_listed(client, factory, sessionmaker):
    c = await _env(client, factory, sessionmaker)
    base, h = c["base"], c["h"]
    waiting = await _questions(client, base, c["rao_h"], c["courses"]["CSE401"], 3)
    [draft] = await _questions(client, base, h, c["courses"]["CSE401"], 1, submit=False)
    # Somebody else decides one of them meanwhile.
    await client.post(f"{base}/versions/{waiting[0]}/review?approve=true", headers=h)
    before = await _count(sessionmaker, "question.reviewed")

    r = await client.post(f"{base}/versions/approve-many",
                          json={"version_ids": [*waiting, waiting[1], draft, 999999]}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json() == {"done": waiting[1:], "refused": [
        {"version_id": waiting[0], "reason": "Already approved"},
        {"version_id": draft, "reason": "Not submitted for review yet"},
        {"version_id": 999999, "reason": "Version not found"},
    ]}
    # One audit event for each, as if approved one by one; the author hears about each.
    assert await _count(sessionmaker, "question.reviewed") == before + 2
    async with sessionmaker() as s:
        rows = [await s.get(QuestionVersion, v) for v in waiting[1:]]
        assert all(v.status == "approved" and v.approved_by_user_id and v.approved_at for v in rows)
        assert (await s.get(QuestionVersion, draft)).status == "draft"
        assert await s.scalar(select(func.count()).select_from(Notification).where(
            Notification.user_id == c["rao"].id, Notification.kind == "question_reviewed",
            Notification.channel == "email")) == 3


async def test_hod_only_in_own_department_and_own_questions_allowed(client, factory, sessionmaker):
    c = await _env(client, factory, sessionmaker)
    base = c["base"]
    # Owner decision 2026-12-30: a person may approve their own questions.
    [own] = await _questions(client, base, c["hod_h"], c["courses"]["CSE401"], 1)
    [ece] = await _questions(client, base, c["rao_h"], c["courses"]["ECE401"], 1)
    r = await client.post(f"{base}/versions/approve-many", json={"version_ids": [own, ece]}, headers=c["hod_h"])
    assert r.json() == {"done": [own], "refused": [
        {"version_id": ece, "reason": "You can only review questions of courses in the department you head"}]}
    assert await _count(sessionmaker, "question.review_denied") == 1
    # Faculty who head no department cannot approve at all.
    r = await client.post(f"{base}/versions/approve-many", json={"version_ids": [ece]}, headers=c["rao_h"])
    assert r.status_code == 403
    async with sessionmaker() as s:
        assert (await s.get(QuestionVersion, ece)).status == "in_review"


async def test_submit_many_own_drafts(client, factory, sessionmaker):
    c = await _env(client, factory, sessionmaker)
    base = c["base"]
    drafts = await _questions(client, base, c["rao_h"], c["courses"]["CSE401"], 3, submit=False)
    others = await _questions(client, base, c["h"], c["courses"]["CSE401"], 1, submit=False)
    found = (await client.post(f"{base}/questions/search", json={"status": "draft"}, headers=c["rao_h"])).json()
    assert {q["version_id"]: q["mine"] for q in found} == {**{d: True for d in drafts}, others[0]: False}
    qid = next(q["question_id"] for q in found if q["version_id"] == drafts[2])
    await client.post(f"{base}/questions/{qid}/retire", headers=c["h"])

    r = await client.post(f"{base}/versions/submit-many", json={"version_ids": drafts}, headers=c["rao_h"])
    assert r.status_code == 200 and r.json()["done"] == drafts[:2]
    assert r.json()["refused"][0]["reason"].startswith("This question is retired")
    again = await client.post(f"{base}/versions/submit-many", json={"version_ids": drafts[:1]}, headers=c["rao_h"])
    assert again.json() == {"done": [], "refused": [{"version_id": drafts[0], "reason": "Already in review"}]}


async def test_limits_and_other_people(client, factory, sessionmaker):
    c = await _env(client, factory, sessionmaker)
    base = c["base"]
    [vid] = await _questions(client, base, c["rao_h"], c["courses"]["CSE401"], 1)
    for ids in ([], list(range(1, 52))):
        r = await client.post(f"{base}/versions/approve-many", json={"version_ids": ids}, headers=c["h"])
        assert r.status_code == 422
    other = await factory.institution("OTHX")
    await factory.user(email="admin@othx.edu", role=RoleName.institution_admin, institution=other)
    oh = await _headers(client, "admin@othx.edu")
    for action in ("approve-many", "submit-many"):
        # Neither through this college nor through their own.
        assert (await client.post(f"{base}/versions/{action}", json={"version_ids": [vid]}, headers=oh)).status_code == 403
        r = await client.post(f"/institutions/{other.id}/versions/{action}", json={"version_ids": [vid]}, headers=oh)
        assert r.json()["done"] == [] and r.json()["refused"][0]["reason"]
        assert (await client.post(f"{base}/versions/{action}", json={"version_ids": [vid]})).status_code == 401
    async with sessionmaker() as s:
        assert (await s.get(QuestionVersion, vid)).status == "in_review"


@pytest.mark.skipif(not os.getenv("PG_TEST_DATABASE_URL"), reason="needs PostgreSQL")
async def test_two_reviewers_at_once_approve_each_question_once():
    import uuid

    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.dependencies import CurrentUser
    from app.models import Institution, Question, User
    from app.services import question_service

    engine = create_async_engine(os.environ["PG_TEST_DATABASE_URL"])
    make = async_sessionmaker(engine, expire_on_commit=False)
    tag = uuid.uuid4().hex[:10]
    try:
        async with make() as s:
            inst = Institution(name=tag, code=tag, status="active")
            user = User(full_name="Synthetic", email=f"{tag}@example.com", hashed_password="x", status="active")
            s.add_all([inst, user])
            await s.flush()
            ids = []
            for i in range(20):
                q = Question(institution_id=inst.id, created_by_user_id=user.id)
                s.add(q)
                await s.flush()
                v = QuestionVersion(question_id=q.id, version_no=1, type="essay", text=f"{tag} {i}", marks=1,
                                    difficulty="easy", status="in_review", created_by_user_id=user.id)
                s.add(v)
                await s.flush()
                ids.append(v.id)
            await s.commit()
        me = CurrentUser(id=user.id, email=user.email, full_name="Synthetic", roles={"institution_admin"},
                         institution_ids={inst.id}, is_super_admin=False)

        async def approve(order):
            async with make() as s:
                out = await question_service.approve_many(s, inst.id, order, me, any_department=True)
                await s.commit()
                return out

        a, b = await asyncio.wait_for(asyncio.gather(approve(ids), approve(ids[::-1])), 30)
        assert sorted(a["done"] + b["done"]) == ids
        async with make() as s:
            assert await s.scalar(select(func.count()).select_from(AuditEvent).where(
                AuditEvent.institution_id == inst.id, AuditEvent.event_type == "question.reviewed")) == 20
    finally:
        await engine.dispose()

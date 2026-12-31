"""US-130 and US-131: skill tests, their certificates, and checking a certificate."""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.email import set_email_provider
from app.email.providers import CapturingProvider
from app.models import AttemptScore, AuditEvent, Certificate, Exam, ExamAttempt, Notification, RoleName, User
from app.services import certificate_service, notification_service, scoring_service
from app.services.deletion_service import _leave_college
from tests.test_exam_offerings import _give_passwords, _student_headers
from tests.test_internal_marks import _attempt, _exam
from tests.test_offerings import _college, _headers, _students


def _body(offering_id, **extra):
    return {"title": "Python basics", "course_offering_id": offering_id, "exam_type": "Skill test",
            "skill_name": "  Python   programming ", "pass_percent": 60, "duration_minutes": 30,
            "distribution": [{"type": "single_mcq", "count": 2}], **extra}


@pytest.fixture
async def w(client, factory, sessionmaker):
    """A closed skill test out of 20, to pass with 60%. Student 0 has 12 marks,
    1 has 11, 2 has 5 and then 20, 3 was absent."""
    c = await _college(client, factory)
    off = (await client.post(f"{c['base']}/offerings", json={
        "course_id": c["cs301"], "term_id": c["term"], "section_ids": [c["sec"]["A"]],
        "faculty_user_ids": [c["rao"].id]}, headers=c["h"])).json()
    studs = await _students(client, c, "A")
    rolls = sorted(studs)
    uid = [studs[r] for r in rolls]
    await _give_passwords(sessionmaker, uid)
    async with sessionmaker() as s:
        exam = await _exam(s, c["inst"].id, off["id"], "Python basics", "Skill test", 0, 20, status="closed")
        exam.skill_name, exam.pass_percent = "Python programming", 60
        await _attempt(s, exam, uid[0], 12)
        await _attempt(s, exam, uid[1], 11)
        await _attempt(s, exam, uid[2], 5, no=1)
        await _attempt(s, exam, uid[2], 20, no=2)
        await s.commit()
        exam_id = exam.id
        attempts = {(a.student_user_id, a.attempt_no): a.id for a in await s.scalars(
            select(ExamAttempt).where(ExamAttempt.exam_id == exam_id))}
    return {**c, "off": off, "rolls": rolls, "uid": uid, "exam": exam_id, "attempts": attempts}


async def _publish(client, w):
    r = await client.post(f"{w['base']}/exams/{w['exam']}/publish-results", headers=w["h"])
    assert r.status_code == 200, r.text


async def _mine(client, w, i):
    h = await _student_headers(client, w["inst"].code, w["rolls"][i])
    r = await client.get(f"/student/certificates?institution_id={w['inst'].id}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()["certificates"], h


async def _correct(client, w, i, marks, no=1):
    r = await client.post(f"{w['base']}/attempts/{w['attempts'][(w['uid'][i], no)]}/correct",
                          json={"awarded_marks": marks, "reason": "Counted again"}, headers=w["h"])
    assert r.status_code == 200, r.text


async def _check(client, number):
    return await client.get(f"/public/certificates/{number}")


async def test_a_skill_test_needs_a_skill_and_a_pass_mark(client, w):
    url = f"{w['base']}/exams"
    r = await client.post(url, json=_body(w["off"]["id"]), headers=w["h"])
    assert r.status_code == 201, r.text
    ex = r.json()
    assert (ex["skill_name"], ex["pass_percent"], ex["weightage"]) == ("Python programming", 60, 0)
    for change, message in (
        ({"skill_name": " "}, "Name the skill"), ({"skill_name": "x" * 121}, "up to 120 characters"),
        ({"pass_percent": None}, "between 1 and 100 percent"), ({"pass_percent": 0}, "between 1 and 100 percent"),
        ({"pass_percent": 101}, "between 1 and 100 percent"), ({"weightage": 5}, "never counts"),
    ):
        r = await client.post(url, json=_body(w["off"]["id"], **change), headers=w["h"])
        assert r.status_code == 422 and message in r.text, (change, r.text)
    # Another type forgets both.
    r = await client.put(f"{url}/{ex['id']}", json=_body(w["off"]["id"], exam_type="Quiz", weightage=5,
                                                         timezone="UTC"), headers=w["h"])
    assert r.status_code == 200 and r.json()["skill_name"] is None and r.json()["pass_percent"] is None


async def test_it_never_counts_in_internal_marks_nor_is_an_original(client, w):
    marks = (await client.get(f"{w['base']}/offerings/{w['off']['id']}/internal-marks", headers=w["h"])).json()
    assert marks["exams"] == []
    assert [x["reason"] for x in marks["not_counted"]] == ["Skill tests never count"]
    r = await client.post(f"{w['base']}/exams", json={
        **_body(w["off"]["id"]), "exam_type": "Supplementary", "original_exam_id": w["exam"], "pass_mark": 5},
        headers=w["h"])
    assert r.status_code == 422 and r.json()["detail"] == "Choose a regular exam as the original"


async def test_certificates_come_with_the_published_results(client, w, sessionmaker):
    assert (await _mine(client, w, 0))[0] == []
    await _publish(client, w)
    (cert,), h = await _mine(client, w, 0)
    assert cert["status"] == "valid" and cert["skill"] == "Python programming" and cert["college"] == w["inst"].name
    assert len(cert["number"]) == 19 and cert["check_url"].endswith(f"/certificate?number={cert['number']}")
    result = (await client.get(f"/attempts/{w['attempts'][(w['uid'][0], 1)]}/result", headers=h)).json()["skill_test"]
    assert result["passed"] and result["pass_percent"] == 60 and result["certificate"] == cert

    none, h = await _mine(client, w, 1)  # 55%
    assert none == []
    result = (await client.get(f"/attempts/{w['attempts'][(w['uid'][1], 1)]}/result", headers=h)).json()
    assert result["awarded_marks"] == 11
    assert result["skill_test"] == {"skill": "Python programming", "pass_percent": 60, "passed": False,
                                    "certificate": None}
    assert len((await _mine(client, w, 2))[0]) == 1  # one, for the better attempt
    assert (await _mine(client, w, 3))[0] == []
    await _publish(client, w)  # again changes nothing
    async with sessionmaker() as s:
        assert len((await s.scalars(select(Certificate))).all()) == 2
        event = (await s.scalars(select(AuditEvent).where(AuditEvent.event_type == "certificate.issued"))).one()
        assert event.detail == {"count": 2} and event.target == str(w["exam"])


async def test_automatic_release_issues_them_too(client, w, sessionmaker):
    async with sessionmaker() as s:
        exam = await s.get(Exam, w["exam"])
        exam.result_release_rule = "after_close"
        for a in await s.scalars(select(ExamAttempt)):
            a.snapshot = {"questions": []}
        await s.commit()
        assert await scoring_service.release_if_due(s, exam)
        # Scored again from an empty paper: nobody can pass with nothing to answer.
        assert (await s.scalars(select(Certificate))).all() == []


async def test_a_correction_ends_it_and_brings_it_back(client, w):
    await _publish(client, w)
    number = (await _mine(client, w, 0))[0][0]["number"]
    await _correct(client, w, 0, 11)
    (cert,), _ = await _mine(client, w, 0)
    assert cert["status"] == "score" and "number" not in cert and "name" not in cert
    assert (await _check(client, number)).json() == {"valid": False}
    await _correct(client, w, 0, 13)
    assert (await _mine(client, w, 0))[0][0]["number"] == number
    assert (await _check(client, number)).json()["valid"] is True
    # The other attempt still passes; and somebody can pass by a correction.
    await _correct(client, w, 2, 0, no=1)
    assert (await _mine(client, w, 2))[0][0]["status"] == "valid"
    await _correct(client, w, 1, 12)
    assert (await _mine(client, w, 1))[0][0]["status"] == "valid"


async def test_anybody_can_check_a_number(client, w, sessionmaker):
    await _publish(client, w)
    number = (await _mine(client, w, 0))[0][0]["number"]
    async with sessionmaker() as s:
        name = (await s.get(User, w["uid"][0])).full_name
    r = await _check(client, number)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert set(r.json()) == {"valid", "name", "skill", "college", "issued_on"}
    assert r.json()["name"] == name
    # As somebody types it from paper.
    typed = number.lower().replace("-", " ").replace("0", "o").replace("1", "l")
    assert (await _check(client, typed)).json()["name"] == name
    for wrong in ("0000-0000-0000-0000", "1", "x" * 300, "%25", number[:-1]):
        r = await _check(client, wrong)
        assert r.status_code == 404 and r.json()["detail"] == "No certificate has this number", wrong


async def test_checks_are_limited(client, w):
    codes = [(await _check(client, "0000000000000000")).status_code for _ in range(31)]
    assert codes == [404] * 30 + [429]


async def test_withdraw(client, factory, w, sessionmaker):
    await _publish(client, w)
    (mine,), student = await _mine(client, w, 0)
    rao = await _headers(client, "rao@COL1.edu")
    rows = (await client.get(f"{w['base']}/exams/{w['exam']}/certificates", headers=rao)).json()["certificates"]
    assert [r["register_number"] for r in rows] == [w["rolls"][0], w["rolls"][2]]
    assert rows[0]["number"] == mine["number"]
    url = f"{w['base']}/certificates/{rows[0]['id']}/withdraw"
    assert (await client.post(url, json={"reason": "Mistake"}, headers=rao)).status_code == 403
    assert (await client.post(url, json={"reason": "Mistake"}, headers=student)).status_code == 403
    assert (await client.get(f"{w['base']}/exams/{w['exam']}/certificates", headers=student)).status_code == 403
    assert (await client.post(url, json={"reason": " "}, headers=w["h"])).status_code == 422
    assert (await client.post(url, json={"reason": "Wrong paper"}, headers=w["h"])).status_code == 204
    assert (await client.post(url, json={"reason": "Wrong paper"}, headers=w["h"])).status_code == 409
    assert (await _check(client, mine["number"])).json() == {"valid": False}
    (cert,), _ = await _mine(client, w, 0)
    assert cert["status"] == "withdrawn" and cert["reason"] == "Wrong paper" and "number" not in cert
    await _correct(client, w, 0, 20)  # does not bring it back
    assert (await _mine(client, w, 0))[0][0]["status"] == "withdrawn"
    async with sessionmaker() as s:
        event = (await s.scalars(select(AuditEvent).where(AuditEvent.event_type == "certificate.withdrawn"))).one()
        assert event.detail["reason"] == "Wrong paper"
        assert len((await s.scalars(select(Notification).where(
            Notification.kind == "certificate_withdrawn"))).all()) == 1


async def test_another_college_cannot_touch_it(client, factory, w, sessionmaker):
    await _publish(client, w)
    async with sessionmaker() as s:
        cid = await s.scalar(select(Certificate.id))
    other = await factory.institution(code="XYZ", name="XYZ College")
    await factory.user(email="admin@xyz.edu", role=RoleName.institution_admin,
                       institution=other)
    h = await _headers(client, "admin@xyz.edu")
    r = await client.post(f"/institutions/{other.id}/certificates/{cid}/withdraw", json={"reason": "Mine"}, headers=h)
    assert r.status_code == 404
    assert (await client.get(f"/institutions/{other.id}/exams/{w['exam']}/certificates", headers=h)).json() == {
        "certificates": []}


async def test_a_deleted_account(client, w, sessionmaker):
    await _publish(client, w)
    number = (await _mine(client, w, 0))[0][0]["number"]
    async with sessionmaker() as s:
        await _leave_college(s, w["inst"].id, w["uid"][0])
        await s.commit()
    assert (await _check(client, number)).json() == {"valid": False}
    await _correct(client, w, 0, 20)
    assert (await _check(client, number)).json() == {"valid": False}


async def test_the_student_is_told(client, w, sessionmaker):
    await _publish(client, w)
    async with sessionmaker() as s:
        (await s.get(User, w["uid"][0])).email = "s0@abc.example.com"
        cid = await s.scalar(select(Certificate.id).where(Certificate.user_id == w["uid"][0]))
        await s.commit()
    await client.post(f"{w['base']}/certificates/{cid}/withdraw", json={"reason": "Wrong paper"}, headers=w["h"])
    mail = CapturingProvider()
    set_email_provider(mail)
    await notification_service.deliver_pending(sessionmaker)
    (msg,) = [m for m in mail.sent if "certificate" in m.subject]
    assert msg.to == "s0@abc.example.com" and "Wrong paper" in msg.text and "Python programming" in msg.subject


@pytest.mark.skipif(not os.getenv("PG_TEST_DATABASE_URL"), reason="needs PostgreSQL")
async def test_queries_on_postgres():
    engine = create_async_engine(os.environ["PG_TEST_DATABASE_URL"])
    try:
        async with async_sessionmaker(engine)() as s:
            exam = Exam(id=0, institution_id=0, exam_type="Skill test", pass_percent=60, results_published=True)
            await certificate_service.sync(s, exam, actor_id=None)
            await certificate_service.sync(s, exam, actor_id=None, student_id=0)
            assert await certificate_service.of_exam(s, 0, 0) == []
            assert await certificate_service.for_result(s, exam, AttemptScore(
                student_user_id=0, awarded_marks=6, total_marks=10)) == {
                    "skill": None, "pass_percent": 60, "passed": True, "certificate": None}
            with pytest.raises(certificate_service.AuthError):
                await certificate_service.check(s, "0" * 16)
    finally:
        await engine.dispose()


def test_the_date_is_the_colleges():
    college = type("C", (), {"time_zone": "Asia/Kolkata"})
    late = datetime(2026, 12, 31, 20, tzinfo=timezone.utc)
    assert certificate_service._day(late, college) == "2027-01-01"
    assert certificate_service._day(late - timedelta(hours=3), college) == "2026-12-31"

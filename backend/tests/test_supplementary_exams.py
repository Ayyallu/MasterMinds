"""US-108: supplementary exams for students absent from or below the pass mark in an original exam."""
from __future__ import annotations

import csv
import io
import os
import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.models import (
    AttemptAnswer,
    AttemptScore,
    AuditEvent,
    Exam,
    ExamAttempt,
    Institution,
    InstitutionStatus,
    Question,
    QuestionStatus,
    QuestionVersion,
    User,
)
from app.services import notification_service
from app.services.exam_audience import student_can_take, student_exam_filter
from tests.test_attempts import _approved_questions
from tests.test_exam_offerings import _give_passwords, _schedule, _student_headers, _visible
from tests.test_internal_marks import _attempt, _exam
from tests.test_offerings import _college, _headers, _students

PASS = 10  # out of the original's 20


async def _question(s, inst_id, qtype="essay"):
    q = Question(institution_id=inst_id, is_global=False)
    s.add(q)
    await s.flush()
    v = QuestionVersion(question_id=q.id, version_no=1, type=qtype, text=f"Explain ({qtype})",
                        difficulty="easy", marks=5, status=QuestionStatus.approved.value)
    s.add(v)
    await s.flush()
    return v.id


async def _written(s, exam_id, student_id, version_id, text, marks=None, no=1):
    """US-11: a written answer on the student's attempt; marks None = still to mark."""
    attempt = await s.scalar(select(ExamAttempt).where(
        ExamAttempt.exam_id == exam_id, ExamAttempt.student_user_id == student_id, ExamAttempt.attempt_no == no))
    row = AttemptAnswer(attempt_id=attempt.id, question_version_id=version_id, answer={"text": text},
                        marks_awarded=marks)
    s.add(row)
    await s.flush()
    return row


def _supp(offering_id, original_id, **extra):
    return {"title": "CIA-1 Supplementary", "course_offering_id": offering_id, "exam_type": "Supplementary",
            "original_exam_id": original_id, "pass_mark": PASS, "duration_minutes": 30,
            "distribution": [{"type": "single_mcq", "count": 2}], **extra}


async def _setup(client, factory, sessionmaker):
    """CIA-1 (out of 20, published) for sections A and B, 8 students:
    0: 8 (below), 1: 15, 2: absent, 3: submitted, not scored, 4: only an unfinished attempt,
    5: 6 then 12 (best 12), 6: exactly 10, 7: expired attempt scored 9 (below).
    Invited: 0, 2, 4, 7. Section C is not registered."""
    c = await _college(client, factory)
    await _approved_questions(sessionmaker, c["inst"].id, 3, c["cs301"])
    off = (await client.post(f"{c['base']}/offerings", json={
        "course_id": c["cs301"], "term_id": c["term"], "section_ids": [c["sec"]["A"], c["sec"]["B"]],
        "faculty_user_ids": [c["rao"].id]}, headers=c["h"])).json()
    ab = {**await _students(client, c, "A"), **await _students(client, c, "B")}
    rolls = sorted(ab)
    uid = [ab[r] for r in rolls]
    async with sessionmaker() as s:
        cia1 = await _exam(s, c["inst"].id, off["id"], "Unit 1", "CIA-1", 20, 20, day=0)
        await _attempt(s, cia1, uid[0], 8)
        await _attempt(s, cia1, uid[1], 15)
        await _attempt(s, cia1, uid[3], None)
        await _attempt(s, cia1, uid[4], None, status="in_progress")
        await _attempt(s, cia1, uid[5], 6, no=1)
        await _attempt(s, cia1, uid[5], 12, no=2)
        await _attempt(s, cia1, uid[6], 10)
        await _attempt(s, cia1, uid[7], 9, status="expired")
        await s.commit()
        cia1_id = cia1.id
    return c, off, rolls, uid, cia1_id


async def test_create_supplementary_exam(client, factory, sessionmaker):
    c, off, _, uid, cia1 = await _setup(client, factory, sessionmaker)
    r = await client.post(f"{c['base']}/exams", json=_supp(off["id"], cia1, weightage=30), headers=c["h"])
    assert r.status_code == 201, r.text
    ex = r.json()
    assert ex["exam_type"] == "Supplementary" and ex["course_offering_id"] == off["id"]
    assert ex["original_exam_id"] == cia1 and ex["pass_mark"] == 10.0
    assert ex["weightage"] is None  # counts in the original's slot
    one = (await client.get(f"{c['base']}/exams/{ex['id']}", headers=c["h"])).json()
    assert one["original_exam_title"] == "Unit 1" and one["audience_count"] == 4
    listed = {e["id"]: e for e in (await client.get(f"{c['base']}/exams", headers=c["h"])).json()}
    assert listed[ex["id"]]["original_exam_title"] == "Unit 1"
    assert listed[cia1]["original_exam_id"] is None and listed[cia1]["audience_count"] is None
    async with sessionmaker() as s:
        ev = (await s.scalars(select(AuditEvent).where(AuditEvent.event_type == "exam.created"))).one()
        assert ev.detail["original_exam_id"] == cia1 and ev.detail["pass_mark"] == "10.00"
    # Editing the draft keeps the link; a regular type drops it.
    r = await client.put(f"{c['base']}/exams/{ex['id']}", json=_supp(off["id"], cia1, pass_mark=12, timezone="UTC"), headers=c["h"])
    assert r.status_code == 200 and r.json()["pass_mark"] == 12.0
    r = await client.put(f"{c['base']}/exams/{ex['id']}", json=_supp(
        off["id"], cia1, exam_type="Quiz", weightage=5, timezone="UTC"), headers=c["h"])
    assert r.status_code == 200, r.text
    assert r.json()["original_exam_id"] is None and r.json()["pass_mark"] is None


async def test_create_refusals(client, factory, sessionmaker):
    c, off, _, _, cia1 = await _setup(client, factory, sessionmaker)
    url = f"{c['base']}/exams"
    other_off = (await client.post(f"{c['base']}/offerings", json={
        "course_id": c["cs351"], "term_id": c["term"], "section_ids": [c["sec"]["C"]]}, headers=c["h"])).json()
    async with sessionmaker() as s:
        supp = await _exam(s, c["inst"].id, off["id"], "Supp", "Supplementary", None, 20, day=5)
        supp.original_exam_id = cia1
        planned = await _exam(s, c["inst"].id, off["id"], "Unit 2", "CIA-2", 20, 20, status="scheduled", day=30)
        elsewhere = await _exam(s, c["inst"].id, other_off["id"], "ML CIA-1", "CIA-1", 20, 20)
        await s.commit()
        ids = (supp.id, planned.id, elsewhere.id)

    r = await client.post(url, json=_supp(off["id"], ids[0]), headers=c["h"])
    assert r.status_code == 422 and r.json()["detail"] == "Choose a regular exam as the original"
    r = await client.post(url, json=_supp(off["id"], ids[1]), headers=c["h"])
    assert r.status_code == 422 and r.json()["detail"] == "The original exam has not been held yet"
    r = await client.post(url, json=_supp(off["id"], ids[2]), headers=c["h"])
    assert r.status_code == 422 and r.json()["detail"] == "Choose an original exam of the same course offering"
    r = await client.post(url, json=_supp(off["id"], cia1, pass_mark=21), headers=c["h"])
    assert r.status_code == 422 and "pass mark between 0 and the original exam's total marks (20)" in r.json()["detail"]
    for bad in (-1, "x", 1.234):
        assert (await client.post(url, json=_supp(off["id"], cia1, pass_mark=bad), headers=c["h"])).status_code == 422
    assert (await client.post(url, json=_supp(off["id"], None), headers=c["h"])).status_code == 422
    assert (await client.post(url, json=_supp(off["id"], cia1, pass_mark=None), headers=c["h"])).status_code == 422
    assert (await client.post(url, json=_supp(off["id"], 999999), headers=c["h"])).status_code == 404
    # Another college's exam is not found.
    other = await _college(client, factory, code="COL2")
    r = await client.post(f"{other['base']}/exams", json=_supp(None, cia1, course_offering_id=None), headers=other["h"])
    assert r.status_code == 404
    # A pass mark equal to the total is allowed.
    assert (await client.post(url, json=_supp(off["id"], cia1, pass_mark=20), headers=c["h"])).status_code == 201
    # A regular exam type stores no original or pass mark.
    r = await client.post(url, json=_supp(off["id"], cia1, exam_type="CIA-2", weightage=20), headers=c["h"])
    assert r.status_code == 201 and r.json()["original_exam_id"] is None and r.json()["pass_mark"] is None


async def test_audience_python_sql_and_emails_agree(client, factory, sessionmaker):
    c, off, _, uid, cia1 = await _setup(client, factory, sessionmaker)
    cc = await _students(client, c, "C")
    everyone = uid + list(cc.values())
    async with sessionmaker() as s:
        supp = await _exam(s, c["inst"].id, off["id"], "Supp", "Supplementary", None, 20, status="scheduled", day=5)
        supp.original_exam_id, supp.pass_mark = cia1, PASS
        no_mark = await _exam(s, c["inst"].id, off["id"], "Supp 0", "Supplementary", None, 20, status="scheduled", day=6)
        no_mark.original_exam_id, no_mark.pass_mark = cia1, 0  # only absentees
        await s.flush()
        exams = [await s.get(Exam, cia1), supp, no_mark]
        expected = {cia1: set(uid), supp.id: {uid[0], uid[2], uid[4], uid[7]}, no_mark.id: {uid[2], uid[4]}}
        for e in exams:
            py = {u for u in everyone if await student_can_take(s, e, u)}
            assert py == expected[e.id], e.title
            assert await notification_service.exam_student_ids(s, e) == expected[e.id], e.title
        for u in everyone:
            sql = set(await s.scalars(select(Exam.id).where(Exam.id.in_([e.id for e in exams]),
                                                            student_exam_filter(u))))
            assert sql == {e.id for e in exams if await student_can_take(s, e, u)}, u
        # Live rule: a correction above the pass mark takes student 0 out; scoring student 3 below brings them in.
        score0 = await s.scalar(select(AttemptScore).where(AttemptScore.exam_id == cia1,
                                                           AttemptScore.student_user_id == uid[0]))
        score0.awarded_marks = 11
        await _attempt(s, exams[0], uid[3], 4, no=2)
        await s.flush()
        now = {uid[2], uid[3], uid[4], uid[7]}
        assert {u for u in everyone if await student_can_take(s, supp, u)} == now
        assert await notification_service.exam_student_ids(s, supp) == now
        for u in everyone:
            hit = await s.scalar(select(Exam.id).where(Exam.id == supp.id, student_exam_filter(u)))
            assert (hit is not None) == (u in now)


async def test_answers_still_to_mark_wait_for_marking(client, factory, sessionmaker):
    """US-11: a provisional score (written answers not marked yet) is not below
    the pass mark until marking is complete; a blank answer needs no marking."""
    c, off, _, uid, cia1 = await _setup(client, factory, sessionmaker)
    async with sessionmaker() as s:
        essay = await _question(s, c["inst"].id)
        mcq = await _question(s, c["inst"].id, "single_mcq")
        supp = await _exam(s, c["inst"].id, off["id"], "Supp", "Supplementary", None, 20, status="scheduled", day=5)
        supp.original_exam_id, supp.pass_mark = cia1, PASS
        await s.flush()

        async def audience():
            py = {u for u in uid if await student_can_take(s, supp, u)}
            assert await notification_service.exam_student_ids(s, supp) == py
            for u in uid:
                hit = await s.scalar(select(Exam.id).where(Exam.id == supp.id, student_exam_filter(u)))
                assert (hit is not None) == (u in py), u
            return py

        assert await audience() == {uid[0], uid[2], uid[4], uid[7]}
        pending = await _written(s, cia1, uid[0], essay, "Because of the load.")  # 8 so far
        await _written(s, cia1, uid[1], essay, "An essay.")                       # 15 so far
        await _written(s, cia1, uid[7], essay, " \n\t\u3000")              # blank: scores 0
        await _written(s, cia1, uid[7], mcq, "not a written type")          # never marked by hand
        assert await audience() == {uid[2], uid[4], uid[7]}
        pending.marks_awarded = 1  # marking done; the score stays below the pass mark
        await s.flush()
        assert await audience() == {uid[0], uid[2], uid[4], uid[7]}


async def test_only_invited_students_see_and_start(client, factory, sessionmaker):
    c, off, rolls, uid, cia1 = await _setup(client, factory, sessionmaker)
    ex = (await client.post(f"{c['base']}/exams", json=_supp(off["id"], cia1), headers=c["h"])).json()
    await _schedule(client, c, ex["id"])
    await _give_passwords(sessionmaker, uid)
    for i, roll in enumerate(rolls):
        h = await _student_headers(client, "COL1", roll)
        invited = i in (0, 2, 4, 7)
        assert (ex["id"] in await _visible(client, h)) is invited, roll
        if not invited:
            assert (await client.post(f"/exams/{ex['id']}/attempts/start", headers=h)).status_code == 403
    h = await _student_headers(client, "COL1", rolls[0])
    assert (await client.post(f"/exams/{ex['id']}/attempts/start", headers=h)).status_code == 200


async def test_report_lists_only_its_own_audience(client, factory, sessionmaker):
    c, off, _, uid, cia1 = await _setup(client, factory, sessionmaker)
    async with sessionmaker() as s:
        supp = await _exam(s, c["inst"].id, off["id"], "Supp", "Supplementary", None, 20, status="closed", day=5)
        supp.original_exam_id, supp.pass_mark = cia1, PASS
        await s.flush()
        await _attempt(s, supp, uid[0], 14)
        await s.commit()
        supp_id = supp.id
    rep = (await client.get(f"{c['base']}/exams/{supp_id}/report", headers=c["h"])).json()
    assert {a["student_user_id"] for a in rep["absentees"]} == {uid[2], uid[4], uid[7]}
    assert rep["expected"] == 4
    assert {r["student_user_id"]: r["status"] for r in rep["marksheet"]["rows"]} == {
        uid[0]: "present", uid[2]: "absent", uid[4]: "absent", uid[7]: "absent"}


async def test_internal_marks_count_the_better_result(client, factory, sessionmaker):
    c = await _college(client, factory)
    off = (await client.post(f"{c['base']}/offerings", json={
        "course_id": c["cs301"], "term_id": c["term"], "section_ids": [c["sec"]["A"], c["sec"]["B"]]},
        headers=c["h"])).json()
    ab = {**await _students(client, c, "A"), **await _students(client, c, "B")}
    rolls = sorted(ab)
    u = [ab[r] for r in rolls]
    async with sessionmaker() as s:
        cia1 = await _exam(s, c["inst"].id, off["id"], "Unit 1", "CIA-1", 20, 20, day=0)
        supp = await _exam(s, c["inst"].id, off["id"], "Unit 1 supp", "Supplementary", None, 25, day=10)
        supp.original_exam_id, supp.pass_mark = cia1.id, PASS
        later = await _exam(s, c["inst"].id, off["id"], "Not yet", "Supplementary", None, 20,
                            status="scheduled", day=20)
        later.original_exam_id, later.pass_mark = cia1.id, PASS
        await s.flush()
        await _attempt(s, cia1, u[0], 8)
        await _attempt(s, supp, u[0], 14)    # 14/25 = 0.56 > 0.40: supplementary counts
        await _attempt(s, cia1, u[1], 9)
        await _attempt(s, supp, u[1], 6)     # worse: CIA-1's 9/20 stays
        await _attempt(s, supp, u[2], 15)    # absent from CIA-1, sat the supplementary
        await _attempt(s, cia1, u[3], 8)
        await _attempt(s, supp, u[3], 10)    # 10/25 = 8/20: tie keeps the original
        await _attempt(s, cia1, u[4], 7)
        await _attempt(s, later, u[4], 20)   # not held yet: not counted
        await _attempt(s, supp, u[5], None)  # absent from CIA-1, supplementary not scored
        await _attempt(s, cia1, u[6], 16)
        await s.commit()
        ids = (cia1.id, supp.id)

    sheet = (await client.get(f"{c['base']}/offerings/{off['id']}/internal-marks", headers=c["h"])).json()
    assert [e["exam_id"] for e in sheet["exams"]] == [ids[0]]  # no column of its own
    assert sheet["not_counted"] == [] and sheet["internal_max"] == "20.00"
    rows = {r["roll_number"]: r for r in sheet["rows"]}
    sup = {"exam_id": ids[1], "title": "Unit 1 supp", "out_of": 25}

    assert rows[rolls[0]]["exams"][0] == {"exam_id": ids[0], "state": "scored", "marks": 14,
                                          "weighted": "11.20", "supplementary": sup}
    assert rows[rolls[0]]["internal_total"] == "11.20"
    assert rows[rolls[1]]["exams"][0] == {"exam_id": ids[0], "state": "scored", "marks": 9, "weighted": "9.00"}
    assert rows[rolls[2]]["exams"][0]["supplementary"] == sup and rows[rolls[2]]["exams"][0]["weighted"] == "12.00"
    assert rows[rolls[2]]["complete"] is True
    assert "supplementary" not in rows[rolls[3]]["exams"][0] and rows[rolls[3]]["exams"][0]["weighted"] == "8.00"
    assert rows[rolls[4]]["exams"][0]["weighted"] == "7.00" and "supplementary" not in rows[rolls[4]]["exams"][0]
    assert rows[rolls[5]]["exams"][0]["state"] == "not_scored" and rows[rolls[5]]["complete"] is False
    assert rows[rolls[6]]["exams"][0]["weighted"] == "16.00"
    assert rows[rolls[7]]["exams"][0]["state"] == "absent"

    r = await client.get(f"{c['base']}/offerings/{off['id']}/internal-marks.csv", headers=c["h"])
    lines = list(csv.reader(io.StringIO(r.text)))
    assert lines[0] == ["roll_number", "full_name", "CIA-1 Unit 1 (out of 20)", "CIA-1 Unit 1 weighted (out of 20.00)",
                        "internal_total (out of 20.00)", "complete"]
    by_roll = {row[0]: row for row in lines[1:]}
    assert by_roll[rolls[0]][2:] == ["14 (Supplementary, out of 25)", "11.20", "11.20", "yes"]
    assert by_roll[rolls[1]][2:] == ["9", "9.00", "9.00", "yes"]
    assert by_roll[rolls[5]][2] == "Not scored" and by_roll[rolls[7]][2] == "Absent"


async def test_internal_marks_with_answers_still_to_mark(client, factory, sessionmaker):
    """US-11 counts a provisional score in an exam's slot; the comparison with
    the supplementary result does the same on either side."""
    c = await _college(client, factory)
    off = (await client.post(f"{c['base']}/offerings", json={
        "course_id": c["cs301"], "term_id": c["term"], "section_ids": [c["sec"]["A"]]}, headers=c["h"])).json()
    studs = await _students(client, c, "A")
    rolls = sorted(studs)
    u = [studs[r] for r in rolls]
    async with sessionmaker() as s:
        essay = await _question(s, c["inst"].id)
        cia1 = await _exam(s, c["inst"].id, off["id"], "Unit 1", "CIA-1", 20, 20, day=0)
        supp = await _exam(s, c["inst"].id, off["id"], "Unit 1 supp", "Supplementary", None, 25, day=10)
        supp.original_exam_id, supp.pass_mark = cia1.id, PASS
        await s.flush()
        await _attempt(s, cia1, u[0], 12)     # 12/20 so far, still to mark
        await _written(s, cia1.id, u[0], essay, "Original answer")
        await _attempt(s, supp, u[0], 14)     # 14/25 = 0.56 < 0.60: the original's score so far counts
        await _attempt(s, cia1, u[1], 8)
        await _attempt(s, supp, u[1], 20)     # 20/25 so far, still to mark: counts as it stands
        await _written(s, supp.id, u[1], essay, "Supplementary answer")
        await _attempt(s, cia1, u[2], 8)
        await _attempt(s, supp, u[2], None)   # still to mark, not scored at all: the original counts
        await _written(s, supp.id, u[2], essay, "Not scored yet")
        await _attempt(s, cia1, u[3], 5)      # no supplementary: the plain US-11 slot
        await _written(s, cia1.id, u[3], essay, "Only the original")
        await s.commit()
        ids = (cia1.id, supp.id)

    sheet = (await client.get(f"{c['base']}/offerings/{off['id']}/internal-marks", headers=c["h"])).json()
    cell = {r["roll_number"]: r["exams"][0] for r in sheet["rows"]}
    assert cell[rolls[0]] == {"exam_id": ids[0], "state": "scored", "marks": 12, "weighted": "12.00"}
    assert cell[rolls[1]] == {"exam_id": ids[0], "state": "scored", "marks": 20, "weighted": "16.00",
                              "supplementary": {"exam_id": ids[1], "title": "Unit 1 supp", "out_of": 25}}
    assert cell[rolls[2]] == {"exam_id": ids[0], "state": "scored", "marks": 8, "weighted": "8.00"}
    assert cell[rolls[3]] == {"exam_id": ids[0], "state": "scored", "marks": 5, "weighted": "5.00"}


async def test_faculty_scope_for_supplementary(client, factory, sessionmaker):
    c, off, _, _, cia1 = await _setup(client, factory, sessionmaker)
    rao = await _headers(client, "rao@COL1.edu")  # teaches the offering
    r = await client.post(f"{c['base']}/exams", json=_supp(off["id"], cia1), headers=rao)
    assert r.status_code == 201, r.text
    iyer = await _headers(client, "iyer@COL1.edu")  # does not
    assert (await client.post(f"{c['base']}/exams", json=_supp(off["id"], cia1), headers=iyer)).status_code == 403


# --- Real PostgreSQL: the SQL filter agrees with student_can_take -------------
PG_URL = os.getenv("PG_TEST_DATABASE_URL")
pg_only = pytest.mark.skipif(not PG_URL, reason="set PG_TEST_DATABASE_URL to a migrated PostgreSQL DB")


@pg_only
async def test_audience_equivalence_on_postgres():
    engine = create_async_engine(PG_URL)
    tag = uuid.uuid4().hex[:10]
    try:
        async with async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)() as s:
            inst = Institution(name=f"Supp {tag}", code=f"SUP{tag}", status=InstitutionStatus.active.value)
            s.add(inst)
            await s.flush()
            users = [User(full_name=f"Synthetic {i}", email=f"supp-{tag}-{i}@example.com",
                          hashed_password="x", status="active") for i in range(6)]
            s.add_all(users)
            await s.flush()
            uid = [u.id for u in users]
            original = await _exam(s, inst.id, None, "College-wide", "CIA-1", 20, 20)
            supp = await _exam(s, inst.id, None, "Supp", "Supplementary", None, 20, status="scheduled")
            supp.original_exam_id, supp.pass_mark = original.id, PASS
            await s.flush()
            await _attempt(s, original, uid[0], 8)       # below
            await _attempt(s, original, uid[1], 10)      # at the pass mark
            await _attempt(s, original, uid[2], None)    # not scored
            await _attempt(s, original, uid[3], None, status="in_progress")  # absent
            await _attempt(s, original, uid[5], 8)       # below so far, still to mark (US-11)
            essay = await _question(s, inst.id)
            await _written(s, original.id, uid[5], essay, "Still to mark")
            await _written(s, original.id, uid[0], essay, "\u3000\n\x1f ")  # blank: nothing to mark
            await s.flush()
            for u in uid:
                sql = set(await s.scalars(select(Exam.id).where(
                    Exam.id.in_([original.id, supp.id]), student_exam_filter(u))))
                py = {e.id for e in (original, supp) if await student_can_take(s, e, u)}
                assert sql == py, u
                assert (supp.id in py) is (u in (uid[0], uid[3], uid[4]))
            # No memberships here, so nobody is emailed; the query still runs on PostgreSQL.
            assert await notification_service.exam_student_ids(s, supp) == set()
            await s.rollback()
    finally:
        await engine.dispose()

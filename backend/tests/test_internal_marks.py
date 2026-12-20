"""US-35: internal assessment marks per course offering from weighted exams."""
from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta, timezone

from app.models import AttemptScore, Exam, ExamAttempt
from tests.test_offerings import _college, _headers, _students

NOW = datetime(2026, 9, 1, tzinfo=timezone.utc)


async def _exam(s, inst_id, off_id, title, exam_type, weightage, out_of, status="published", day=0):
    e = Exam(institution_id=inst_id, title=title, course_offering_id=off_id, exam_type=exam_type,
             weightage=weightage, status=status, frozen=True, frozen_snapshot={"total_marks": out_of},
             start_at=NOW + timedelta(days=day), end_at=NOW + timedelta(days=day, hours=1))
    s.add(e)
    await s.flush()
    return e


async def _attempt(s, exam, student_id, awarded=None, status="submitted", no=1):
    a = ExamAttempt(exam_id=exam.id, institution_id=exam.institution_id, student_user_id=student_id,
                    attempt_no=no, status=status, snapshot={}, started_at=NOW, deadline_at=NOW + timedelta(hours=1))
    s.add(a)
    await s.flush()
    if awarded is not None:
        s.add(AttemptScore(attempt_id=a.id, exam_id=exam.id, institution_id=exam.institution_id,
                           student_user_id=student_id, total_marks=exam.frozen_snapshot["total_marks"],
                           awarded_marks=awarded))


async def _setup(client, factory, sessionmaker):
    c = await _college(client, factory)
    off = (await client.post(f"{c['base']}/offerings", json={
        "course_id": c["cs301"], "term_id": c["term"], "section_ids": [c["sec"]["A"]],
        "faculty_user_ids": [c["rao"].id]}, headers=c["h"])).json()
    studs = await _students(client, c, "A")  # roll -> user id, 4 students
    rolls = sorted(studs)
    async with sessionmaker() as s:
        cia1 = await _exam(s, c["inst"].id, off["id"], "Unit 1", "CIA-1", 20, 50, day=0)
        cia2 = await _exam(s, c["inst"].id, off["id"], "Unit 2", "CIA-2", 20, 50, day=30)
        quiz = await _exam(s, c["inst"].id, off["id"], "Quiz 1", "Quiz", 5, 10, status="scheduled", day=60)
        await _exam(s, c["inst"].id, off["id"], "Practice", None, None, 10, day=1)
        # Student 0: 40/50 and 30/50 -> 16.00 + 12.00 = 28.00 / 40.
        await _attempt(s, cia1, studs[rolls[0]], 40)
        await _attempt(s, cia2, studs[rolls[0]], 30)
        # Student 1 missed CIA-2 (no attempt); took CIA-1 twice, best counts.
        await _attempt(s, cia1, studs[rolls[1]], 25, no=1)
        await _attempt(s, cia1, studs[rolls[1]], 45, no=2)
        # Student 2: CIA-2 submitted but not scored; an in-progress attempt is not counted.
        await _attempt(s, cia1, studs[rolls[2]], 33)
        await _attempt(s, cia2, studs[rolls[2]], None)
        # Student 3: only an unfinished attempt on CIA-1.
        await _attempt(s, cia1, studs[rolls[3]], None, status="in_progress")
        await s.commit()
        ids = {"cia1": cia1.id, "cia2": cia2.id, "quiz": quiz.id}
    return c, off, rolls, ids


async def test_weighted_internal_marks(client, factory, sessionmaker):
    c, off, rolls, ids = await _setup(client, factory, sessionmaker)
    r = await client.get(f"{c['base']}/offerings/{off['id']}/internal-marks", headers=c["h"])
    assert r.status_code == 200, r.text
    sheet = r.json()
    assert sheet["course_code"] == "CS301" and sheet["internal_max"] == "40.00"
    assert [(e["exam_type"], e["weightage"], e["out_of"]) for e in sheet["exams"]] == [
        ("CIA-1", "20.00", 50), ("CIA-2", "20.00", 50)]
    assert {n["title"]: n["reason"] for n in sheet["not_counted"]} == {
        "Quiz 1": "Not held yet", "Practice": "No exam type or weightage"}
    rows = {r["roll_number"]: r for r in sheet["rows"]}
    assert len(rows) == 4

    a = rows[rolls[0]]
    assert [x["weighted"] for x in a["exams"]] == ["16.00", "12.00"]
    assert a["internal_total"] == "28.00" and a["complete"] is True

    b = rows[rolls[1]]
    assert b["exams"][0] == {"exam_id": ids["cia1"], "state": "scored", "marks": 45, "weighted": "18.00"}
    assert b["exams"][1]["state"] == "absent" and b["exams"][1]["weighted"] == "0.00"
    assert b["internal_total"] == "18.00" and b["complete"] is False

    c2 = rows[rolls[2]]
    assert c2["exams"][0]["weighted"] == "13.20"  # 33/50 x 20
    assert c2["exams"][1]["state"] == "not_scored" and c2["complete"] is False

    d = rows[rolls[3]]
    assert [x["state"] for x in d["exams"]] == ["absent", "absent"] and d["internal_total"] == "0.00"


async def test_csv_export(client, factory, sessionmaker):
    c, off, rolls, _ = await _setup(client, factory, sessionmaker)
    r = await client.get(f"{c['base']}/offerings/{off['id']}/internal-marks.csv", headers=c["h"])
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "internal-marks-CS301-" in r.headers["content-disposition"]
    lines = list(csv.reader(io.StringIO(r.text)))
    assert lines[0] == ["roll_number", "full_name", "CIA-1 Unit 1 (out of 50)", "CIA-1 Unit 1 weighted (out of 20.00)",
                        "CIA-2 Unit 2 (out of 50)", "CIA-2 Unit 2 weighted (out of 20.00)",
                        "internal_total (out of 40.00)", "complete"]
    by_roll = {row[0]: row for row in lines[1:]}
    assert by_roll[rolls[0]][2:] == ["40", "16.00", "30", "12.00", "28.00", "yes"]
    assert by_roll[rolls[1]][2:] == ["45", "18.00", "Absent", "0.00", "18.00", "no"]
    assert by_roll[rolls[2]][4] == "Not scored"


async def test_access_scope(client, factory, sessionmaker):
    c, off, _, _ = await _setup(client, factory, sessionmaker)
    url = f"{c['base']}/offerings/{off['id']}/internal-marks"
    rao = await _headers(client, "rao@COL1.edu")  # teaches the offering
    assert (await client.get(url, headers=rao)).status_code == 200
    iyer = await _headers(client, "iyer@COL1.edu")  # does not
    assert (await client.get(url, headers=iyer)).status_code == 404
    assert (await client.get(url + ".csv", headers=iyer)).status_code == 404
    # HoD of the course's department may view it.
    depts = (await client.get(f"{c['base']}/departments", headers=c["h"])).json()
    cse = depts[0]["id"]
    await client.put(f"{c['base']}/courses/{c['cs301']}", json={"code": "CS301", "name": "Operating Systems",
                                                                "course_type": "theory", "department_id": cse},
                     headers=c["h"])
    await client.put(f"{c['base']}/departments/{cse}/hod", json={"user_id": c["iyer"].id}, headers=c["h"])
    iyer = await _headers(client, "iyer@COL1.edu")
    assert (await client.get(url, headers=iyer)).status_code == 200
    # Other colleges and students cannot.
    other = await _college(client, factory, code="COL2")
    assert (await client.get(url, headers=other["h"])).status_code == 403
    assert (await client.get(f"{c['base']}/offerings/999999/internal-marks", headers=c["h"])).status_code == 404


async def test_empty_offering(client, factory):
    c = await _college(client, factory)
    off = (await client.post(f"{c['base']}/offerings", json={
        "course_id": c["cs351"], "term_id": c["term"], "section_ids": [c["sec"]["B"]]}, headers=c["h"])).json()
    sheet = (await client.get(f"{c['base']}/offerings/{off['id']}/internal-marks", headers=c["h"])).json()
    assert sheet["exams"] == [] and sheet["internal_max"] == "0.00"
    assert all(r["internal_total"] == "0.00" and r["complete"] for r in sheet["rows"])

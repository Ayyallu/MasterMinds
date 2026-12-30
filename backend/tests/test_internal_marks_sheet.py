"""US-107: printable internal marks sheet for a course offering."""
from __future__ import annotations

import csv
import io
from datetime import datetime

from sqlalchemy import select, update

from app.models import AttemptAnswer, AuditEvent, Exam, Institution, RoleName
from tests.test_internal_marks import _attempt, _exam, _setup
from tests.test_offerings import _college, _headers, _students
from tests.test_supplementary_exams import _question, _written


def _sheet_url(c, off):
    return f"{c['base']}/offerings/{off['id']}/internal-marks/sheet"


async def test_sheet_numbers_match_csv(client, factory, sessionmaker):
    c, off, rolls, ids = await _setup(client, factory, sessionmaker)
    r = await client.get(_sheet_url(c, off), headers=c["h"])
    assert r.status_code == 200, r.text
    sheet = r.json()
    plain = (await client.get(f"{c['base']}/offerings/{off['id']}/internal-marks", headers=c["h"])).json()
    for key in ("internal_max", "exams", "not_counted", "rows", "course_code", "course_name", "offering_name"):
        assert sheet[key] == plain[key]
    lines = list(csv.reader(io.StringIO(
        (await client.get(f"{c['base']}/offerings/{off['id']}/internal-marks.csv", headers=c["h"])).text)))
    by_roll = {row[0]: row for row in lines[1:]}
    for row in sheet["rows"]:
        line = by_roll[row["roll_number"]]
        cells = []
        for cell in row["exams"]:
            cells += [str(cell["marks"]) if cell["state"] == "scored"
                      else {"absent": "Absent", "not_scored": "Not scored"}[cell["state"]], cell["weighted"]]
        assert line[2:] == cells + [row["internal_total"], "yes" if row["complete"] else "no"]
    # Absent and Not scored are kept, and the sheet is provisional.
    states = {r["roll_number"]: [x["state"] for x in r["exams"]] for r in sheet["rows"]}
    assert states[rolls[1]] == ["scored", "absent"] and states[rolls[2]] == ["scored", "not_scored"]
    assert sheet["provisional"] is True


async def test_sheet_header_details(client, factory, sessionmaker):
    c, off, _, _ = await _setup(client, factory, sessionmaker)
    async with sessionmaker() as s:
        await s.execute(update(Institution).where(Institution.id == c["inst"].id)
                        .values(time_zone="Asia/Kolkata", logo_data=b"\x89PNG", logo_content_type="image/png"))
        await s.commit()
    sheet = (await client.get(_sheet_url(c, off), headers=c["h"])).json()
    assert sheet["college_name"] == c["inst"].name and sheet["has_logo"] is True
    assert sheet["course_code"] == "CS301" and sheet["course_name"] == "Operating Systems"
    assert sheet["offering_name"] == off["name"] and sheet["term_name"] == "Odd 2026 2026-27"
    assert sheet["sections"] == ["BTCSE 2023-27 A"] and sheet["faculty"] == ["Dr. Rao"]
    assert sheet["time_zone"] == "Asia/Kolkata"
    assert datetime.fromisoformat(sheet["printed_at"]).utcoffset().total_seconds() == 5.5 * 3600


async def test_complete_published_sheet_is_not_provisional(client, factory, sessionmaker):
    c = await _college(client, factory)
    off = (await client.post(f"{c['base']}/offerings", json={
        "course_id": c["cs351"], "term_id": c["term"], "section_ids": [c["sec"]["B"]]}, headers=c["h"])).json()
    detail = (await client.get(f"{c['base']}/offerings/{off['id']}", headers=c["h"])).json()
    async with sessionmaker() as s:
        e = await _exam(s, c["inst"].id, off["id"], "Unit 1", "CIA-1", 20, 50, status="closed")
        for st in detail["students"]:
            await _attempt(s, e, st["student_user_id"], 40)
        await s.commit()
        eid = e.id
    sheet = (await client.get(_sheet_url(c, off), headers=c["h"])).json()
    assert all(r["complete"] for r in sheet["rows"])
    # All scored, but results are not published yet: marks may still change.
    assert sheet["provisional"] is True
    async with sessionmaker() as s:
        await s.execute(update(Exam).where(Exam.id == eid).values(status="published", results_published=True))
        await s.commit()
    sheet = (await client.get(_sheet_url(c, off), headers=c["h"])).json()
    assert sheet["provisional"] is False and sheet["has_logo"] is False


async def test_sheet_access(client, factory, sessionmaker):
    c, off, _, _ = await _setup(client, factory, sessionmaker)
    url = _sheet_url(c, off)
    assert (await client.get(url, headers=await _headers(client, "rao@COL1.edu"))).status_code == 200
    # Faculty who do not teach the offering get the same answer as an unknown offering.
    assert (await client.get(url, headers=await _headers(client, "iyer@COL1.edu"))).status_code == 404
    # Students cannot open it.
    await factory.user(email="stu@COL1.edu", role=RoleName.student, institution=c["inst"])
    assert (await client.get(url, headers=await _headers(client, "stu@COL1.edu"))).status_code == 403
    # Another college cannot.
    other = await _college(client, factory, code="COL2")
    assert (await client.get(url, headers=other["h"])).status_code == 403
    other_off = (await client.post(f"{other['base']}/offerings", json={
        "course_id": other["cs301"], "term_id": other["term"], "section_ids": [other["sec"]["A"]]},
        headers=other["h"])).json()
    assert (await client.get(f"{c['base']}/offerings/{other_off['id']}/internal-marks/sheet",
                             headers=c["h"])).status_code == 404
    # HoD of the course's department may.
    depts = (await client.get(f"{c['base']}/departments", headers=c["h"])).json()
    cse = depts[0]["id"]
    await client.put(f"{c['base']}/courses/{c['cs301']}", json={"code": "CS301", "name": "Operating Systems",
                                                                "course_type": "theory", "department_id": cse},
                     headers=c["h"])
    await client.put(f"{c['base']}/departments/{cse}/hod", json={"user_id": c["iyer"].id}, headers=c["h"])
    r = await client.get(url, headers=await _headers(client, "iyer@COL1.edu"))
    assert r.status_code == 200 and r.json()["department_name"] == "CSE"


async def test_sheet_load_is_audited(client, factory, sessionmaker):
    c, off, _, ids = await _setup(client, factory, sessionmaker)
    assert (await client.get(_sheet_url(c, off), headers=c["h"])).status_code == 200
    async with sessionmaker() as s:
        ev = (await s.scalars(select(AuditEvent).where(AuditEvent.event_type == "internal_marks.sheet_viewed"))).one()
    assert ev.institution_id == c["inst"].id and ev.target == f"offering:{off['id']}"
    assert ev.detail == {"offering_id": off["id"], "exam_ids": [ids["cia1"], ids["cia2"]]}
    # A refused request records nothing.
    await client.get(_sheet_url(c, off), headers=await _headers(client, "iyer@COL1.edu"))
    async with sessionmaker() as s:
        n = len((await s.scalars(select(AuditEvent).where(
            AuditEvent.event_type == "internal_marks.sheet_viewed"))).all())
    assert n == 1


async def _one_exam_offering(client, c):
    off = (await client.post(f"{c['base']}/offerings", json={
        "course_id": c["cs301"], "term_id": c["term"], "section_ids": [c["sec"]["A"]]}, headers=c["h"])).json()
    studs = await _students(client, c, "A")
    rolls = sorted(studs)
    return off, rolls, [studs[r] for r in rolls]


async def test_sheet_with_supplementary_result_matches_csv(client, factory, sessionmaker):
    """US-108: the better supplementary result counts in the original's cell on
    the sheet exactly as in the CSV, and an unpublished supplementary exam keeps
    the sheet provisional."""
    c = await _college(client, factory)
    off, rolls, u = await _one_exam_offering(client, c)
    async with sessionmaker() as s:
        cia1 = await _exam(s, c["inst"].id, off["id"], "Unit 1", "CIA-1", 20, 20, day=0)
        supp = await _exam(s, c["inst"].id, off["id"], "Unit 1 supp", "Supplementary", None, 25, day=10)
        supp.original_exam_id, supp.pass_mark = cia1.id, 10
        await s.flush()
        await _attempt(s, cia1, u[0], 8)
        await _attempt(s, supp, u[0], 14)  # 14/25 beats 8/20
        await _attempt(s, cia1, u[1], 15)
        await _attempt(s, supp, u[2], 15)  # absent from CIA-1
        await _attempt(s, cia1, u[3], 10)
        await s.commit()
        cia1_id, supp_id = cia1.id, supp.id
    sheet = (await client.get(_sheet_url(c, off), headers=c["h"])).json()
    plain = (await client.get(f"{c['base']}/offerings/{off['id']}/internal-marks", headers=c["h"])).json()
    assert sheet["rows"] == plain["rows"] and sheet["exams"] == plain["exams"]
    assert [e["exam_id"] for e in sheet["exams"]] == [cia1_id]
    lines = list(csv.reader(io.StringIO(
        (await client.get(f"{c['base']}/offerings/{off['id']}/internal-marks.csv", headers=c["h"])).text)))
    by_roll = {row[0]: row for row in lines[1:]}
    for row in sheet["rows"]:
        cell = row["exams"][0]
        marks = (f"{cell['marks']} (Supplementary, out of {cell['supplementary']['out_of']})"
                 if "supplementary" in cell else str(cell["marks"]))
        assert by_roll[row["roll_number"]][2:] == [marks, cell["weighted"], row["internal_total"], "yes"]
    sup = {r["roll_number"]: r["exams"][0].get("supplementary") for r in sheet["rows"]}
    assert sup[rolls[0]] == {"exam_id": supp_id, "title": "Unit 1 supp", "out_of": 25}
    assert by_roll[rolls[0]][2:4] == ["14 (Supplementary, out of 25)", "11.20"]
    assert sup[rolls[1]] is None and sup[rolls[2]] is not None
    # Both exams published: final.
    assert sheet["provisional"] is False
    async with sessionmaker() as s:
        await s.execute(update(Exam).where(Exam.id == supp_id).values(status="closed", results_published=False))
        await s.commit()
    assert (await client.get(_sheet_url(c, off), headers=c["h"])).json()["provisional"] is True


async def test_answers_still_to_mark_keep_the_sheet_provisional(client, factory, sessionmaker):
    """US-11: a score with written answers still to mark is provisional."""
    c = await _college(client, factory)
    off, _, u = await _one_exam_offering(client, c)
    async with sessionmaker() as s:
        essay = await _question(s, c["inst"].id)
        cia1 = await _exam(s, c["inst"].id, off["id"], "Unit 1", "CIA-1", 20, 20, day=0)
        for uid in u:
            await _attempt(s, cia1, uid, 12)
        answer = await _written(s, cia1.id, u[0], essay, "Paging moves pages")
        await s.commit()
        answer_id = answer.id
    assert (await client.get(_sheet_url(c, off), headers=c["h"])).json()["provisional"] is True
    async with sessionmaker() as s:
        await s.execute(update(AttemptAnswer).where(AttemptAnswer.id == answer_id).values(marks_awarded=4))
        await s.commit()
    assert (await client.get(_sheet_url(c, off), headers=c["h"])).json()["provisional"] is False

"""US-107: printable internal marks sheet for a course offering."""
from __future__ import annotations

import csv
import io
from datetime import datetime

from sqlalchemy import select, update

from app.models import AuditEvent, Exam, Institution, RoleName
from tests.test_internal_marks import _attempt, _exam, _setup
from tests.test_offerings import _college, _headers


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

"""US-126: students read the files of their courses. US-128: exams in their own calendar."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.config import get_settings
from app.models import AuditEvent, CourseRegistration, Exam
from app.services import exam_calendar
from tests.test_exam_offerings import _student_headers
from tests.test_offerings import _headers
from tests.test_practice_tests import _setup
from tests.test_syllabus import PDF, _upload, storage_root  # noqa: F401  (fixture)

YES = {"readable": True, "no_exam_questions": True}


class World:
    def __init__(self, client, maker, c):
        self.client, self.maker, self.c, self.inst = client, maker, c, c["inst"].id

    def path(self, doc, course=None):
        return f"{self.c['base']}/courses/{course or self.c['cs301']}/syllabus/{doc}"

    async def upload(self, course, name, data=PDF):
        r = await _upload(self.client, self.inst, course, self.c["h"], data=data, name=name, title=name)
        assert r.status_code == 201, r.text
        return r.json()["id"]

    async def allow(self, doc, body=YES, h=None, course=None):
        return await self.client.put(f"{self.path(doc, course)}/reading", json=body, headers=h or self.rao)

    async def courses(self, h=None):
        r = await self.client.get("/student/material", params={"institution_id": self.inst}, headers=h or self.h)
        assert r.status_code == 200, r.text
        return r.json()["courses"]

    async def open(self, doc, h=None):
        return await self.client.get(f"/student/material/{doc}", headers=h or self.h)

    async def exam(self, **values):
        now = datetime.now(timezone.utc)
        async with self.maker() as s:
            exam = Exam(**{"institution_id": self.inst, "title": "CIA", "course_offering_id": self.oid,
                           "exam_type": "CIA-1", "status": "live", "start_at": now - timedelta(hours=1),
                           "end_at": now + timedelta(hours=1), "duration_minutes": 30} | values)
            s.add(exam)
            await s.commit()
            return exam.id


@pytest.fixture
async def w(client, factory, sessionmaker, storage_root):  # noqa: F811
    c, oid, rolls = await _setup(client, factory, sessionmaker)
    world = World(client, sessionmaker, c)
    world.oid = oid
    world.h = await _student_headers(client, "COL1", rolls[0])
    world.rao = await _headers(client, "rao@COL1.edu")
    world.iyer = await _headers(client, "iyer@COL1.edu")
    world.doc = await world.upload(c["cs301"], "unit1.pdf")
    return world


async def test_faculty_open_a_file_and_close_it_again(w):
    assert await w.courses() == [] and (await w.open(w.doc)).status_code == 404
    r = await w.allow(w.doc, {"readable": True})
    assert r.status_code == 422 and "no exam questions" in r.json()["detail"]
    assert (await w.allow(w.doc)).json() == {"id": w.doc, "readable_by_students": True}
    await w.allow(w.doc)  # again: nothing new
    (course,) = await w.courses()
    assert (course["code"], course["locked"]) == ("CS301", False)
    (file,) = course["files"]
    assert (file["id"], file["title"], file["page_count"], file["size_bytes"]) == (w.doc, "unit1.pdf", 3, len(PDF))
    r = await w.open(w.doc)
    assert r.content == PDF and r.headers["content-type"] == "application/pdf"
    assert "no-store" in r.headers["cache-control"] and "unit1.pdf" in r.headers["content-disposition"]

    assert (await w.allow(w.doc, {"readable": False})).status_code == 200
    assert await w.courses() == [] and (await w.open(w.doc)).status_code == 404
    async with w.maker() as s:
        events = [e for e in await s.scalars(select(AuditEvent.event_type).order_by(AuditEvent.id)) if e.endswith("to_students")]
    assert events == ["syllabus.opened_to_students", "syllabus.closed_to_students"]


async def test_the_chatbot_switch_and_this_one_are_apart(w, monkeypatch):
    monkeypatch.setattr(get_settings(), "chat_enabled", True)
    r = await w.client.put(f"{w.path(w.doc)}/sharing", json={"shared": True, "no_exam_questions": True}, headers=w.rao)
    assert r.status_code == 200, r.text
    assert await w.courses() == [] and (await w.open(w.doc)).status_code == 404
    # A college without the chatbot, and a scan without text.
    monkeypatch.setattr(get_settings(), "chat_enabled", False)
    blank = await w.upload(w.c["cs301"], "scan.txt", b"  \n ")
    assert (await w.allow(blank)).status_code == 200
    assert [f["id"] for f in (await w.courses())[0]["files"]] == [blank]


async def test_who_may_change_it_and_who_may_read(w):
    assert (await w.allow(w.doc, h=w.iyer)).status_code == 403
    assert (await w.allow(w.doc, h=w.h)).status_code == 403
    assert (await w.allow(w.doc, course=w.c["cs351"])).status_code == 404
    other = await w.upload(w.c["cs351"], "ml.pdf")
    assert (await w.allow(other, h=w.c["h"], course=w.c["cs351"])).status_code == 200
    r = await w.open(other)  # not registered for this course
    assert r.status_code == 404 and r.json()["detail"] == "Not found"
    assert await w.courses() == []
    await w.allow(w.doc)
    assert (await w.open(w.doc, w.rao)).status_code == 404  # staff have their own download
    r = await w.client.get("/student/material", params={"institution_id": w.inst + 1}, headers=w.h)
    assert r.status_code == 403
    async with w.maker() as s:
        for reg in await s.scalars(select(CourseRegistration)):
            reg.status = "inactive"
        await s.commit()
    assert await w.courses() == [] and (await w.open(w.doc)).status_code == 404


async def test_closed_during_an_exam(w):
    await w.allow(w.doc)
    await w.exam()
    (course,) = await w.courses()
    assert course["locked"] and course["locked_until"] and course["files"] == []
    r = await w.open(w.doc)
    assert r.status_code == 409 and r.json()["locked"] is True and r.json()["locked_until"]


# --- US-128 ----------------------------------------------------------------
async def _ics(w, eid, h=None):
    return await w.client.get(f"/student/exams/{eid}/calendar.ics", headers=h or w.h)


async def test_calendar_entry_of_my_exam(w):
    start = datetime(2035, 1, 8, 4, 30, tzinfo=timezone.utc)
    eid = await w.exam(title="CIA-1; memory, paging", status="scheduled", start_at=start,
                       end_at=start + timedelta(hours=2), timezone="Asia/Kolkata")
    (row,) = (await w.client.get("/student/exams", headers=w.h)).json()
    assert row["time_zone"] == "Asia/Kolkata"
    r = await _ics(w, eid)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/calendar")
    lines = r.text.split("\r\n")
    for line in (f"UID:exam-{eid}@masterminds", "DTSTART:20350108T043000Z", "DTEND:20350108T063000Z",
                 "SUMMARY:CIA-1\\; memory\\, paging"):
        assert line in lines
    assert "/student" in r.text and "CS301 Operating Systems" in r.text


async def test_no_entry_for_other_exams(w):
    mine = dict(status="scheduled", start_at=datetime(2035, 1, 8, tzinfo=timezone.utc),
                end_at=datetime(2035, 1, 9, tzinfo=timezone.utc))
    assert (await _ics(w, 999)).status_code == 404
    assert (await _ics(w, await w.exam(**mine | {"status": "cancelled"}))).status_code == 404
    assert (await _ics(w, await w.exam(**mine | {"status": "draft"}))).status_code == 404
    eid = await w.exam(**mine)
    assert (await _ics(w, eid, w.iyer)).status_code == 404
    async with w.maker() as s:
        for reg in await s.scalars(select(CourseRegistration)):
            reg.status = "inactive"
        await s.commit()
    assert (await _ics(w, eid)).status_code == 404  # no longer registered


def test_long_lines_are_folded_between_characters():
    when = datetime(2026, 1, 1, tzinfo=timezone.utc)
    title = "தேர்வு " * 20
    text = exam_calendar.entry(exam_id=1, title=title, course=None, start=when, end=when, url="https://x.test/student")
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))
    assert title in text.replace("\r\n ", "")
    later = exam_calendar.entry(exam_id=1, title="A", course=None, start=when, end=when, url="u",
                                now=datetime(2099, 1, 1, tzinfo=timezone.utc))
    number = [int(t.split("SEQUENCE:")[1].split("\r\n")[0]) for t in (text, later)]
    assert number[0] < number[1] < 2**31

"""US-122: students see their own internal marks, only from published exams."""
from __future__ import annotations

from sqlalchemy import select, update

from app.models import AttemptScore, AuditEvent, Exam
from tests.test_exam_offerings import _give_passwords, _student_headers
from tests.test_internal_marks import _attempt, _exam, _setup
from tests.test_offerings import _college, _headers


async def _open(client, factory, sessionmaker, publish=("cia1", "cia2")):
    c, off, rolls, ids = await _setup(client, factory, sessionmaker)
    sheet = (await client.get(f"{c['base']}/offerings/{off['id']}/internal-marks", headers=c["h"])).json()
    users = {r["roll_number"]: r["student_user_id"] for r in sheet["rows"]}
    await _give_passwords(sessionmaker, list(users.values()))
    await _publish(sessionmaker, [ids[k] for k in publish])
    return c, off, rolls, ids, users


async def _publish(sessionmaker, exam_ids, published=True):
    async with sessionmaker() as s:
        await s.execute(update(Exam).where(Exam.id.in_(exam_ids)).values(
            results_published=published, status="published" if published else "results_pending"))
        await s.commit()


async def _marks(client, c, roll):
    h = await _student_headers(client, "COL1", roll)
    r = await client.get("/student/internal-marks", params={"institution_id": c["inst"].id}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


async def test_totals_equal_the_faculty_sheet_once_all_is_published(client, factory, sessionmaker):
    c, off, rolls, ids, _ = await _open(client, factory, sessionmaker)
    sheet = (await client.get(f"{c['base']}/offerings/{off['id']}/internal-marks", headers=c["h"])).json()
    for row in sheet["rows"]:
        out = await _marks(client, c, row["roll_number"])
        assert out["enabled"] is True
        (course,) = out["courses"]
        assert (course["course_code"], course["term_name"]) == ("CS301", "Odd 2026")
        assert (course["total"], course["maximum"]) == (row["internal_total"], sheet["internal_max"])
        # Practice and the exam that is not held yet are not listed.
        assert [e["exam_id"] for e in course["exams"]] == [ids["cia1"], ids["cia2"]]
        assert [{k: e[k] for k in ("state", "marks", "weighted")} for e in course["exams"]] == [
            {k: e[k] for k in ("state", "marks", "weighted")} for e in row["exams"]]


async def test_nothing_about_an_unpublished_exam(client, factory, sessionmaker):
    c, _, rolls, ids, _ = await _open(client, factory, sessionmaker, publish=("cia1",))
    await _publish(sessionmaker, [ids["cia2"]], published=False)
    seen = []
    for roll in rolls[:3]:  # scored, absent and not scored in CIA-2
        (course,) = (await _marks(client, c, roll))["courses"]
        assert course["maximum"] == "20.00"
        seen.append(course["exams"][1])
    assert seen[0] == seen[1] == seen[2]
    assert seen[0]["state"] == "not_published" and seen[0]["marks"] is None and seen[0]["weighted"] is None

    await _publish(sessionmaker, [ids["cia1"]], published=False)
    (course,) = (await _marks(client, c, rolls[0]))["courses"]
    assert course["total"] is None and course["maximum"] is None


async def test_supplementary_counts_only_when_published(client, factory, sessionmaker):
    c, off, rolls, ids, users = await _open(client, factory, sessionmaker)
    async with sessionmaker() as s:
        supp = await _exam(s, c["inst"].id, off["id"], "Second chance", "Supplementary", None, 25,
                           status="results_pending", day=40)
        supp.original_exam_id, supp.pass_mark = ids["cia2"], 20
        await _attempt(s, supp, users[rolls[1]], 20)
        await s.commit()
        supp_id = supp.id
    (course,) = (await _marks(client, c, rolls[1]))["courses"]
    assert course["exams"][1]["state"] == "absent" and len(course["exams"]) == 2
    assert "Second chance" not in str(course)

    await _publish(sessionmaker, [supp_id])
    (course,) = (await _marks(client, c, rolls[1]))["courses"]
    cell = course["exams"][1]
    assert (cell["state"], cell["marks"], cell["weighted"]) == ("scored", 20, "16.00")
    assert cell["supplementary"] == {"exam_id": supp_id, "title": "Second chance", "out_of": 25}
    assert course["total"] == "34.00"


async def test_a_corrected_mark_is_shown(client, factory, sessionmaker):
    c, _, rolls, ids, users = await _open(client, factory, sessionmaker)
    async with sessionmaker() as s:
        await s.execute(update(AttemptScore).where(
            AttemptScore.exam_id == ids["cia1"], AttemptScore.student_user_id == users[rolls[0]]
        ).values(awarded_marks=50))
        await s.commit()
    (course,) = (await _marks(client, c, rolls[0]))["courses"]
    assert course["exams"][0]["marks"] == 50 and course["total"] == "32.00"


async def test_the_college_can_hide_the_page(client, factory, sessionmaker):
    c, _, rolls, _, _ = await _open(client, factory, sessionmaker)
    url = f"{c['base']}/student-settings"
    student = await _student_headers(client, "COL1", rolls[0])
    assert (await client.get("/auth/me", headers=student)).json()["colleges"][0]["internal_marks"] is True
    assert (await client.get(url, headers=c["h"])).json() == {"internal_marks": True}
    for _ in range(2):  # the second changes nothing
        r = await client.put(url, json={"internal_marks": False}, headers=c["h"])
        assert r.status_code == 200 and r.json() == {"internal_marks": False}
    assert await _marks(client, c, rolls[0]) == {"enabled": False, "courses": []}
    assert (await client.get("/auth/me", headers=student)).json()["colleges"][0]["internal_marks"] is False
    async with sessionmaker() as s:
        events = (await s.scalars(select(AuditEvent.event_type).where(
            AuditEvent.event_type.like("internal_marks.%")))).all()
    assert events == ["internal_marks.hidden_from_students"]
    for h in (student, await _headers(client, "rao@COL1.edu")):
        assert (await client.get(url, headers=h)).status_code == 403
        assert (await client.put(url, json={"internal_marks": True}, headers=h)).status_code == 403


async def test_only_a_student_of_that_college(client, factory, sessionmaker):
    c, _, rolls, _, _ = await _open(client, factory, sessionmaker)
    other = await _college(client, factory, "COL2")
    student = await _student_headers(client, "COL1", rolls[0])
    params = {"institution_id": c["inst"].id}
    assert (await client.get("/student/internal-marks", params=params)).status_code == 401
    assert (await client.get("/student/internal-marks", params=params, headers=c["h"])).status_code == 403
    assert (await client.get("/student/internal-marks", params={"institution_id": other["inst"].id},
                             headers=student)).status_code == 403


async def test_no_course_yet(client, factory, sessionmaker):
    c, off, rolls, _, users = await _open(client, factory, sessionmaker)
    r = await client.delete(f"{c['base']}/offerings/{off['id']}/registrations/{users[rolls[0]]}", headers=c["h"])
    assert r.status_code in (200, 204), r.text
    assert await _marks(client, c, rolls[0]) == {"enabled": True, "courses": []}

"""Gap #2 (2026-12-22): a College Admin adds one student or corrects one student's record."""
from __future__ import annotations

from sqlalchemy import select

from app.email import set_email_provider
from app.email.providers import CapturingProvider
from app.models import AuditEvent, CourseOffering, OfferingSection, RoleName, StudentProfile

from tests.test_cohorts import _batch, _headers, _setup


def _body(batch, section="A", **kw):
    sec = next(s["id"] for s in batch["sections"] if s["name"] == section)
    body = {"full_name": "Asha  Rao", "email": None, "roll_number": " 23CS001 ",
            "programme_id": batch["programme_id"], "batch_id": batch["id"], "section_id": sec}
    body.update(kw)
    return body


async def test_add_student_returns_link_once_and_places_them(client, factory, sessionmaker):
    inst, h, base, pid = await _setup(client, factory)
    b = await _batch(client, base, h, pid)
    opts = (await client.get(f"{base}/students/options", headers=h)).json()
    assert opts["programmes"][0]["batches"][0]["sections"][0]["name"] == "A"

    r = await client.post(f"{base}/students", json=_body(b), headers=h)
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["email_sent"] is False and out["token"] and out["roll_number"] == "23CS001"
    listed = (await client.get(f"{base}/students", params={"q": "23cs001"}, headers=h)).json()["items"]
    assert listed[0]["full_name"] == "Asha Rao" and listed[0]["section"] == "A"
    assert listed[0]["current_semester"] == 4  # the batch's semester

    # The roll number is taken, ignoring case.
    again = await client.post(f"{base}/students", json=_body(b, roll_number="23cs001"), headers=h)
    assert again.status_code == 409 and again.json()["detail"] == "This roll number is already used in this college"
    # A section of another batch is refused.
    other = await _batch(client, base, h, pid, name="2024-28", sections=["X"])
    bad = _body(b, roll_number="23CS009", section_id=other["sections"][0]["id"])
    assert (await client.post(f"{base}/students", json=bad, headers=h)).json()["detail"] == "Choose a section of that batch"
    async with sessionmaker() as s:
        [ev] = (await s.execute(select(AuditEvent).where(AuditEvent.event_type == "student.created"))).scalars().all()
    assert "Asha" not in str(ev.detail) and ev.detail["has_email"] is False


async def test_add_student_with_email_sends_the_link(client, factory):
    box = CapturingProvider()
    set_email_provider(box)
    inst, h, base, pid = await _setup(client, factory)
    b = await _batch(client, base, h, pid)
    r = await client.post(f"{base}/students", json=_body(b, email="Asha@Student.example.com"), headers=h)
    assert r.json()["email_sent"] is True and "token" not in r.json()
    assert box.sent[0].to == "asha@student.example.com"
    dup = await client.post(f"{base}/students", json=_body(b, roll_number="X1", email="asha@student.example.com"), headers=h)
    assert dup.status_code == 409


async def test_edit_moves_student_and_reports_registrations(client, factory, sessionmaker):
    inst, h, base, pid = await _setup(client, factory)
    b = await _batch(client, base, h, pid)
    uid = (await client.post(f"{base}/students", json=_body(b), headers=h)).json()["user_id"]
    await client.post(f"{base}/students", json=_body(b, roll_number="23CS002", full_name="Bala"), headers=h)
    sec_a = next(s["id"] for s in b["sections"] if s["name"] == "A")
    sec_b = next(s["id"] for s in b["sections"] if s["name"] == "B")
    async with sessionmaker() as s:  # section-mode offerings on A and on B
        for sec in (sec_a, sec_b):
            off = CourseOffering(institution_id=inst.id, name=f"Off {sec}", registration_mode="section")
            s.add(off)
            await s.flush()
            s.add(OfferingSection(offering_id=off.id, section_id=sec))
            if sec == sec_a:
                from app.models import CourseRegistration
                s.add(CourseRegistration(institution_id=inst.id, offering_id=off.id, student_user_id=uid, status="active"))
        await s.commit()

    r = await client.put(f"{base}/students/{uid}", json=_body(b, "B", roll_number="23CS001A", current_semester=5,
                                                             email="asha@student.example.com"), headers=h)
    assert r.status_code == 200, r.text
    assert r.json() == {"user_id": uid, "stale_registrations": 1, "offerings_not_registered": 1}
    async with sessionmaker() as s:
        p = (await s.execute(select(StudentProfile).where(StudentProfile.user_id == uid))).scalar_one()
        assert (p.section_id, p.current_semester, p.legacy_derived) == (sec_b, 5, False)
        [ev] = (await s.execute(select(AuditEvent).where(AuditEvent.event_type == "student.updated"))).scalars().all()
        assert ev.detail["previous"]["section_id"] == sec_a and ev.detail["previous"]["roll_number_changed"] is True

    # Email was added once; changing it is refused. Another student's roll number is refused.
    changed = await client.put(f"{base}/students/{uid}", json=_body(b, "B", roll_number="23CS001A", email="new@example.com"), headers=h)
    assert changed.status_code == 409 and "Super Admin" in changed.json()["detail"]
    taken = await client.put(f"{base}/students/{uid}", json=_body(b, roll_number="23cs002"), headers=h)
    assert taken.status_code == 409
    # Semester beyond the programme.
    assert (await client.put(f"{base}/students/{uid}", json=_body(b, roll_number="23CS001A", current_semester=9), headers=h)).status_code == 422


async def test_only_admins_of_this_college_and_only_students(client, factory):
    inst, h, base, pid = await _setup(client, factory)
    b = await _batch(client, base, h, pid)
    staff = await factory.user(email="fac@col1.edu", role=RoleName.teacher, institution=inst)
    fh = await _headers(client, "fac@col1.edu")
    assert (await client.post(f"{base}/students", json=_body(b), headers=fh)).status_code == 403
    assert (await client.put(f"{base}/students/{staff.id}", json=_body(b), headers=h)).status_code == 404

    other, oh, obase, opid = await _setup(client, factory, code="COL2")
    uid = (await client.post(f"{base}/students", json=_body(b), headers=h)).json()["user_id"]
    ob = await _batch(client, obase, oh, opid)
    assert (await client.put(f"{obase}/students/{uid}", json=_body(ob), headers=oh)).status_code == 404
    assert (await client.put(f"{base}/students/{uid}", json=_body(ob), headers=oh)).status_code == 403

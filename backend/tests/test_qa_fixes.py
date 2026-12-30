"""Failures F1, F2, F5, F6, F9 of docs/QA_ROLES_2026-12-30.md."""
from __future__ import annotations

from sqlalchemy import select

from app.models import (
    AuditEvent, InstitutionMembership, InstitutionStatus, Question, QuestionVersion, RoleName, User, UserStatus,
)
from tests.test_hod import _setup as _hod_setup
from tests.test_offerings import _headers as _h


async def _roll(client, roll, code="ABC", password="Password123!"):
    return await client.post("/auth/login", json={"institution_code": code, "register_number": roll,
                                                  "password": password})


async def _register(client, roll, code="ABC"):
    return await client.post("/students/self-register", json={
        "institution_code": code, "register_number": roll, "full_name": "New Student", "password": "Password123!"})


async def test_roll_number_signs_in_in_any_case(client, factory):
    inst = await factory.institution("ABC")
    a = await factory.user(email="a@abc.edu", role=RoleName.student, institution=inst, register_number="CS001")
    for roll in ("cs001", " Cs001 ", "CS001"):
        r = await _roll(client, roll, code="abc")
        assert r.status_code == 200, (roll, r.text)
        me = await client.get("/auth/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"})
        assert me.json()["id"] == a.id
    assert (await _roll(client, "CS00_")).status_code == 401
    assert (await _roll(client, " ")).status_code in (401, 422)


async def test_old_duplicates_still_sign_in_by_exact_spelling_only(client, factory):
    inst = await factory.institution("ABC")
    ids = {}
    for i, roll in enumerate(("CS001", "cs001")):
        ids[roll] = (await factory.user(email=f"d{i}@abc.edu", role=RoleName.student, institution=inst,
                                        register_number=roll)).id
    for roll, uid in ids.items():
        r = await _roll(client, roll)
        me = await client.get("/auth/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"})
        assert me.json()["id"] == uid
    assert (await _roll(client, "Cs001")).status_code == 401  # never a guess


async def test_spelling_variants_share_the_sign_in_limit(client, factory):
    inst = await factory.institution("ABC")
    await factory.user(email="a@abc.edu", role=RoleName.student, institution=inst, register_number="CS001")
    codes = [(await _roll(client, roll, password="wrong")).status_code
             for roll in ("CS001", "cs001", "Cs001", "cS001", "CS001", "cs001")]
    assert codes == [401] * 5 + [429]


async def test_roll_number_is_unique_ignoring_case(client, factory, sessionmaker):
    inst = await factory.institution("ABC")
    await factory.institution("XYZ")
    await factory.user(email="admin@abc.edu", role=RoleName.institution_admin, institution=inst)
    await factory.user(email="a@abc.edu", role=RoleName.student, institution=inst, register_number="CS001")
    h, base = await _h(client, "admin@abc.edu"), f"/institutions/{inst.id}"
    for roll in ("cs001", " CS001 "):
        assert (await _register(client, roll)).status_code == 409
        r = await client.post(f"{base}/invitations", json={"role": "student", "register_number": roll}, headers=h)
        assert r.status_code == 409 and r.json()["detail"] == "This roll number is already used in this college"
    assert (await _register(client, "   ")).status_code == 422
    assert (await _register(client, "cs001", code="xyz")).status_code == 201  # another college
    # The old roster import treats the other spelling as the same student.
    body = {"csv_text": "register_number,full_name\ncs001,Again\nCS777,New\ncs777,Twice\n", "commit": False}
    r = await client.post(f"{base}/roster/import", json=body, headers=h)
    assert r.json()["error_rows"] == 1, r.text

    # An invitation whose number was given away meanwhile, and an old pending duplicate.
    inv = (await client.post(f"{base}/invitations", json={"role": "student", "register_number": "CS050"},
                             headers=h)).json()
    first = await _register(client, "cs050")
    assert first.status_code == 201
    r = await client.post("/invitations/accept", json={"token": inv["invitation_token"], "full_name": "X Y",
                                                       "password": "Password123!"})
    assert r.status_code == 409
    uid = first.json()["user_id"]
    async with sessionmaker() as s:
        m = await s.scalar(select(InstitutionMembership).where(InstitutionMembership.user_id == uid))
        m.register_number = "cs001"
        await s.commit()
    r = await client.post(f"{base}/memberships/approve", json={"user_id": uid}, headers=h)
    assert r.status_code == 409 and "already used" in r.json()["detail"]
    async with sessionmaker() as s:
        assert (await s.get(User, uid)).status == UserStatus.pending.value


async def test_student_records_list_only_approved_students(client, factory):
    inst = await factory.institution("ABC")
    await factory.user(email="admin@abc.edu", role=RoleName.institution_admin, institution=inst)
    h, base = await _h(client, "admin@abc.edu"), f"/institutions/{inst.id}"
    ids = [(await _register(client, roll)).json()["user_id"] for roll in ("CS1", "CS2", "CS3")]
    assert (await client.post(f"{base}/memberships/approve", json={"user_id": ids[0]}, headers=h)).status_code == 200
    assert (await client.post(f"{base}/memberships/reject", json={"user_id": ids[1]}, headers=h)).status_code == 200
    page = (await client.get(f"{base}/students", headers=h)).json()
    assert [x["roll_number"] for x in page["items"]] == ["CS1"] and page["total"] == 1
    everyone = (await client.get(f"{base}/members?role=student", headers=h)).json()
    assert {m["status"] for m in everyone} == {"active", "disabled", "pending"}
    assert all(m["placement"] is None for m in everyone)


async def _two_colleges(client, factory):
    a, b = await factory.institution("AAA"), await factory.institution("BBB")
    await factory.user(email="admin@bbb.edu", role=RoleName.institution_admin, institution=b)
    farah = await factory.user(email="farah@aaa.edu", role=RoleName.teacher, institution=a)
    return a, b, farah, await _h(client, "admin@bbb.edu")


async def _invite(client, inst, h, **body):
    r = await client.post(f"/institutions/{inst.id}/invitations", json={"role": "teacher", **body}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["invitation_token"]


async def _join(client, token, h=None):
    return await client.post("/invitations/accept-signed-in", json={"token": token}, headers=h or {})


async def test_existing_account_joins_a_second_college(client, factory, sessionmaker):
    a, b, farah, h = await _two_colleges(client, factory)
    token = await _invite(client, b, h, email="Farah@AAA.edu")
    r = await client.post("/invitations/accept", json={"token": token, "full_name": "Farah", "password": "Other-pass-1"})
    assert r.status_code == 409 and "Sign in with it to join" in r.json()["detail"]
    assert (await _join(client, token)).status_code == 401

    fh = await _h(client, "farah@aaa.edu")
    r = await _join(client, token, fh)
    assert r.status_code == 200, r.text
    assert r.json() == {"institution_id": b.id, "college": (await client.get(f"/institutions/{b.id}/profile", headers=h)).json()["name"], "role": "teacher"}
    me = (await client.get("/auth/me", headers=fh)).json()  # the password and the session stay
    assert {c["code"] for c in me["colleges"]} == {"AAA", "BBB"} and me["last_institution_id"] == b.id
    assert me["roles_by_institution"] == {str(a.id): ["teacher"], str(b.id): ["teacher"]}
    assert (await _join(client, token, fh)).status_code == 400  # once
    async with sessionmaker() as s:
        ev = (await s.scalars(select(AuditEvent).where(AuditEvent.event_type == "account.invitation_accepted"))).one()
        assert (ev.institution_id, ev.actor_user_id) == (b.id, farah.id)
        assert ev.detail == {"role": "teacher", "existing_account": True}


async def test_only_the_invited_account_joins(client, factory, sessionmaker):
    a, b, farah, h = await _two_colleges(client, factory)
    await factory.user(email="other@aaa.edu", role=RoleName.teacher, institution=a)
    await factory.user(email="reviewer@x.edu", role=RoleName.central_academic_reviewer)
    await factory.user(email="root@x.edu", is_super_admin=True)
    token = await _invite(client, b, h, email="farah@aaa.edu")
    r = await _join(client, token, await _h(client, "other@aaa.edu"))
    assert r.status_code == 403 and "another email" in r.json()["detail"]
    # A platform account never becomes a student, a Super Admin never a member.
    student = await _invite(client, b, h, role="student", register_number="B1")
    assert (await _join(client, student, await _h(client, "reviewer@x.edu"))).status_code == 409
    assert (await _join(client, await _invite(client, b, h), await _h(client, "root@x.edu"))).status_code == 409
    # Someone who belongs to the college already, also when that ended, is refused.
    fh = await _h(client, "farah@aaa.edu")
    assert (await _join(client, token, fh)).status_code == 200
    again = await _invite(client, b, h, role="student", register_number="B2")
    assert (await _join(client, again, fh)).status_code == 409
    async with sessionmaker() as s:
        m = await s.scalar(select(InstitutionMembership).where(
            InstitutionMembership.user_id == farah.id, InstitutionMembership.institution_id == b.id))
        m.status = UserStatus.disabled.value
        await s.commit()
    assert (await _join(client, again, fh)).status_code == 409


async def test_revoked_or_closed_college_cannot_be_joined(client, factory, sessionmaker):
    a, b, farah, h = await _two_colleges(client, factory)
    fh = await _h(client, "farah@aaa.edu")
    r = (await client.post(f"/institutions/{b.id}/invitations", json={"role": "teacher"}, headers=h)).json()
    await client.post(f"/institutions/{b.id}/invitations/{r['id']}/revoke", headers=h)
    assert (await _join(client, r["invitation_token"], fh)).status_code == 400
    token = await _invite(client, b, h)
    async with sessionmaker() as s:
        inst = await s.get(type(b), b.id)
        inst.status = InstitutionStatus.disabled.value
        await s.commit()
    assert (await _join(client, token, fh)).status_code == 403
    assert (await _join(client, "nonsense", fh)).status_code == 400


async def test_hod_sees_how_many_questions_wait(client, factory, sessionmaker):
    c = await _hod_setup(client, factory, sessionmaker)
    base = c["base"]
    await client.put(f"{base}/departments/{c['cse']}/hod", json={"user_id": c["iyer"].id}, headers=c["h"])
    ids = {}
    async with sessionmaker() as s:
        from app.models import Course
        for code, course_id in (await s.execute(select(Course.code, Course.id))).all():
            ids[code] = course_id
        for code in ("CSE401", "CSE2401", "ECE401", None):
            q = Question(institution_id=c["inst"].id, created_by_user_id=c["rao"].id)
            s.add(q)
            await s.flush()
            s.add(QuestionVersion(question_id=q.id, version_no=1, type="true_false", text="x", difficulty="easy",
                                  marks=1, status="in_review", course_id=ids.get(code),
                                  created_by_user_id=c["rao"].id))
        await s.commit()

    async def numbers(email):
        d = (await client.get(f"{base}/dashboard", headers=await _h(client, email))).json()
        return d["questions_in_review"], d["questions_to_review"]

    assert await numbers("iyer@COL1.edu") == (0, 2)  # the two of CSE, none of them own
    assert await numbers("rao@COL1.edu") == (4, 0)
    admin = (await client.get(f"{base}/dashboard", headers=c["h"])).json()
    assert (admin["questions_in_review"], admin["questions_to_review"]) == (4, 4)

"""US-49: people in several colleges switch between them, and a role only
counts in the college it was granted in."""
from __future__ import annotations

from sqlalchemy import select

from app.models import Institution, InstitutionMembership, RoleName, User, UserStatus
from app.services import provisioning
from tests.test_attempts import delivery_env  # noqa: F401  (fixture)
from tests.test_offerings import _headers


async def _also(sessionmaker, user_id: int, inst_id: int, role: RoleName, register_number=None):
    async with sessionmaker() as s:
        await provisioning.grant_role(s, user_id, role, inst_id)
        s.add(InstitutionMembership(user_id=user_id, institution_id=inst_id,
                                    register_number=register_number, status=UserStatus.active.value))
        await s.commit()


async def _two(factory, sessionmaker):
    abc = await factory.institution("ABC", "ABC Engineering College")
    xyz = await factory.institution("XYZ", "XYZ Arts College")
    u = await factory.user(email="meena@abc.edu", role=RoleName.institution_admin, institution=abc)
    await _also(sessionmaker, u.id, xyz.id, RoleName.teacher)
    return abc, xyz, u


async def test_me_lists_colleges_and_roles_per_college(client, factory, sessionmaker):
    abc, xyz, _ = await _two(factory, sessionmaker)
    h = await _headers(client, "meena@abc.edu")
    me = (await client.get("/auth/me", headers=h)).json()
    assert [c["code"] for c in me["colleges"]] == ["ABC", "XYZ"]
    assert me["roles_by_institution"] == {str(abc.id): ["institution_admin"], str(xyz.id): ["teacher"]}
    assert me["platform_roles"] == [] and me["last_institution_id"] is None


async def test_admin_role_does_not_carry_into_another_college(client, factory, sessionmaker):
    abc, xyz, _ = await _two(factory, sessionmaker)
    h = await _headers(client, "meena@abc.edu")
    ok = await client.post(f"/institutions/{abc.id}/departments", json={"name": "CSE"}, headers=h)
    assert ok.status_code == 201, ok.text
    r = await client.post(f"/institutions/{xyz.id}/departments", json={"name": "CSE"}, headers=h)
    assert r.status_code == 403 and r.json()["detail"] == "Institution Admin required"
    # Faculty rights in XYZ still work.
    assert (await client.get(f"/institutions/{xyz.id}/offerings", headers=h)).status_code == 200
    # Staff audit log is admin-only: allowed in ABC, refused in XYZ.
    assert (await client.get(f"/institutions/{abc.id}/audit-events", headers=h)).status_code == 200
    assert (await client.get(f"/institutions/{xyz.id}/audit-events", headers=h)).status_code == 403


async def test_student_in_one_college_is_not_staff_there(client, factory, sessionmaker):
    abc = await factory.institution("ABC")
    xyz = await factory.institution("XYZ")
    u = await factory.user(email="ravi@xyz.edu", role=RoleName.teacher, institution=xyz)
    await _also(sessionmaker, u.id, abc.id, RoleName.student, register_number="21CS001")
    h = await _headers(client, "ravi@xyz.edu")
    assert (await client.get(f"/institutions/{xyz.id}/offerings", headers=h)).status_code == 200
    r = await client.get(f"/institutions/{abc.id}/offerings", headers=h)
    assert r.status_code == 403 and r.json()["detail"] == "Staff access required"
    # Question bank (answer keys) stays closed in the college where they study.
    assert (await client.post(f"/institutions/{abc.id}/questions/search", json={}, headers=h)).status_code == 403


async def test_switch_college_is_remembered(client, factory, sessionmaker):
    abc, xyz, u = await _two(factory, sessionmaker)
    other = await factory.institution("OTH")
    h = await _headers(client, "meena@abc.edu")
    r = await client.put("/auth/me/college", json={"institution_id": xyz.id}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["last_institution_id"] == xyz.id
    h2 = await _headers(client, "meena@abc.edu")  # a new sign-in lands in XYZ
    assert (await client.get("/auth/me", headers=h2)).json()["last_institution_id"] == xyz.id
    async with sessionmaker() as s:
        assert (await s.get(User, u.id)).last_institution_id == xyz.id

    r = await client.put("/auth/me/college", json={"institution_id": other.id}, headers=h)
    assert r.status_code == 403 and r.json()["detail"] == "You are not a member of this college"

    # A disabled college drops out of the list and is no longer the last one.
    async with sessionmaker() as s:
        inst = await s.get(Institution, xyz.id)
        inst.status = "disabled"
        await s.commit()
    me = (await client.get("/auth/me", headers=h)).json()
    assert [c["code"] for c in me["colleges"]] == ["ABC"] and me["last_institution_id"] is None
    r = await client.put("/auth/me/college", json={"institution_id": xyz.id}, headers=h)
    assert r.status_code == 403


async def test_hod_rights_only_in_their_college(client, factory, sessionmaker):
    abc, xyz, u = await _two(factory, sessionmaker)
    from app.models import Department
    async with sessionmaker() as s:
        s.add(Department(institution_id=xyz.id, name="Maths", hod_user_id=u.id))
        await s.commit()
        did = await s.scalar(select(Department.id).where(Department.institution_id == xyz.id))
    h = await _headers(client, "meena@abc.edu")
    me = (await client.get("/auth/me", headers=h)).json()
    assert me["hod_department_ids"] == [did]
    assert me["hod_by_institution"] == {str(xyz.id): [did]}


async def test_student_elsewhere_cannot_take_exam_where_they_are_staff(
    client, delivery_env, factory, sessionmaker
):
    from app.models import ClassGroup, Enrollment, EnrollmentStatus
    inst, eid = delivery_env
    other = await factory.institution("OTH")
    u = await factory.user(email="tutor@example.com", role=RoleName.teacher, institution=inst)
    await _also(sessionmaker, u.id, other.id, RoleName.student, register_number="R1")
    async with sessionmaker() as s:  # even a stray enrolment in the exam's class
        cg = await s.scalar(select(ClassGroup.id).where(ClassGroup.institution_id == inst.id))
        s.add(Enrollment(institution_id=inst.id, student_user_id=u.id, class_group_id=cg,
                         status=EnrollmentStatus.active.value))
        await s.commit()
    h = await _headers(client, "tutor@example.com")
    r = await client.post(f"/exams/{eid}/attempts/start", headers=h)
    assert r.status_code == 403 and r.json()["detail"] == "Not eligible for this exam"

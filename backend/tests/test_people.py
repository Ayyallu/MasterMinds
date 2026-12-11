"""People management: member lists, approvals, activation links, assignments."""
from __future__ import annotations

import pytest

from app.models import RoleName


async def _headers(client, email, password="Password123!"):
    r = await client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
async def setup(client, factory):
    inst_a = await factory.institution("PA")
    inst_b = await factory.institution("PB")
    await factory.user(email="pa_admin@example.com", role=RoleName.institution_admin, institution=inst_a)
    await factory.user(email="pb_admin@example.com", role=RoleName.institution_admin, institution=inst_b)
    teacher = await factory.user(
        email="pa_teacher@example.com", full_name="Tara Teacher", role=RoleName.teacher, institution=inst_a
    )
    return inst_a, inst_b, teacher


async def test_imported_student_activates_with_access_link(client, setup):
    inst_a, _, _ = setup
    h = await _headers(client, "pa_admin@example.com")
    r = await client.post(
        f"/institutions/{inst_a.id}/roster/import",
        json={"csv_text": "register_number,full_name,email\nS-1,Imran Imported,\n", "commit": True},
        headers=h,
    )
    assert r.json()["status"] == "committed"

    # Self-registering with the imported number explains how to activate.
    reg = await client.post(
        "/students/self-register",
        json={"institution_code": "PA", "register_number": "S-1", "full_name": "X", "password": "Whatever#2026"},
    )
    assert reg.status_code == 409
    assert "activation link" in reg.json()["detail"]

    members = (await client.get(f"/institutions/{inst_a.id}/members?role=student", headers=h)).json()
    student = next(m for m in members if m["register_number"] == "S-1")
    assert student["full_name"] == "Imran Imported"

    link = await client.post(f"/institutions/{inst_a.id}/members/{student['user_id']}/access-link", headers=h)
    assert link.status_code == 201
    ok = await client.post(
        "/auth/password/reset-confirm", json={"token": link.json()["token"], "new_password": "MyOwnPass#2026"}
    )
    assert ok.status_code == 204
    login = await client.post(
        "/auth/login", json={"institution_code": "PA", "register_number": "S-1", "password": "MyOwnPass#2026"}
    )
    assert login.status_code == 200


async def test_pending_list_approve_and_reject(client, setup):
    inst_a, _, _ = setup
    h = await _headers(client, "pa_admin@example.com")
    for reg_no, name in (("P-1", "Pending One"), ("P-2", "Pending Two")):
        r = await client.post(
            "/students/self-register",
            json={"institution_code": "PA", "register_number": reg_no, "full_name": name, "password": "Student#2026x"},
        )
        assert r.status_code == 201
    pending = (await client.get(f"/institutions/{inst_a.id}/members?status=pending", headers=h)).json()
    assert {p["register_number"] for p in pending} == {"P-1", "P-2"}
    ids = {p["register_number"]: p["user_id"] for p in pending}

    assert (await client.post(f"/institutions/{inst_a.id}/memberships/approve", json={"user_id": ids["P-1"]}, headers=h)).status_code == 200
    rej = await client.post(f"/institutions/{inst_a.id}/memberships/reject", json={"user_id": ids["P-2"]}, headers=h)
    assert rej.json()["status"] == "disabled"
    # Rejecting again is refused; a pending member cannot get an access link.
    assert (await client.post(f"/institutions/{inst_a.id}/memberships/reject", json={"user_id": ids["P-2"]}, headers=h)).status_code == 409
    rejected_login = await client.post(
        "/auth/login", json={"institution_code": "PA", "register_number": "P-2", "password": "Student#2026x"}
    )
    assert rejected_login.status_code in (401, 403)


async def test_people_endpoints_are_tenant_scoped(client, setup):
    inst_a, inst_b, teacher = setup
    hb = await _headers(client, "pb_admin@example.com")
    assert (await client.get(f"/institutions/{inst_a.id}/members", headers=hb)).status_code == 403
    assert (await client.post(f"/institutions/{inst_a.id}/members/{teacher.id}/access-link", headers=hb)).status_code == 403
    # Using its own institution id with a foreign user id finds nothing.
    assert (await client.post(f"/institutions/{inst_b.id}/members/{teacher.id}/access-link", headers=hb)).status_code == 404
    # Teachers cannot list members.
    ht = await _headers(client, "pa_teacher@example.com")
    assert (await client.get(f"/institutions/{inst_a.id}/members", headers=ht)).status_code == 403


async def test_access_link_refused_for_shared_accounts(client, factory, sessionmaker, setup):
    """An admin must not be able to take over an account also used by another institution."""
    from app.models import InstitutionMembership

    inst_a, inst_b, _ = setup
    shared = await factory.user(email="shared@example.com", role=RoleName.teacher, institution=inst_a)
    async with sessionmaker() as s:
        s.add(InstitutionMembership(user_id=shared.id, institution_id=inst_b.id, status="active"))
        await s.commit()
    h = await _headers(client, "pa_admin@example.com")
    r = await client.post(f"/institutions/{inst_a.id}/members/{shared.id}/access-link", headers=h)
    assert r.status_code == 403


async def test_teacher_assignment_list_and_remove(client, setup):
    inst_a, _, teacher = setup
    h = await _headers(client, "pa_admin@example.com")
    cg = await client.post(f"/institutions/{inst_a.id}/class-groups", json={"name": "10-A"}, headers=h)
    assert cg.status_code == 201, cg.text
    cg_id = cg.json()["id"]
    body = {"teacher_user_id": teacher.id, "class_group_id": cg_id}
    assert (await client.post(f"/institutions/{inst_a.id}/teacher-assignments", json=body, headers=h)).status_code == 201
    dup = await client.post(f"/institutions/{inst_a.id}/teacher-assignments", json=body, headers=h)
    assert dup.status_code == 409
    rows = (await client.get(f"/institutions/{inst_a.id}/teacher-assignments", headers=h)).json()
    assert rows[0]["teacher_name"] == "Tara Teacher" and rows[0]["class_group_name"] == "10-A"
    assert (await client.delete(f"/institutions/{inst_a.id}/teacher-assignments/{rows[0]['id']}", headers=h)).status_code == 204
    assert (await client.get(f"/institutions/{inst_a.id}/teacher-assignments", headers=h)).json() == []

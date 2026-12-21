"""US-46: Super Admin finds, disables, re-enables and recovers accounts."""
from __future__ import annotations

from sqlalchemy import select

from app.email import set_email_provider
from app.email.providers import CapturingProvider, ConsoleProvider
from app.models import AuditEvent, RefreshToken, RoleName


async def _login(client, email: str) -> tuple[dict, str]:
    r = await client.post("/auth/login", json={"email": email, "password": "Password123!"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}, r.json()["refresh_token"]


async def _setup(factory):
    abc = await factory.institution("ABC")
    xyz = await factory.institution("XYZ")
    ids = {"abc": abc.id, "xyz": xyz.id}
    ids["root"] = (await factory.user(email="root@platform.example.com", is_super_admin=True)).id
    ids["root2"] = (await factory.user(email="root2@platform.example.com", is_super_admin=True)).id
    ids["admin"] = (await factory.user(email="admin@abc.example.com", role=RoleName.institution_admin,
                                       institution=abc, full_name="Asha Admin")).id
    ids["fac"] = (await factory.user(email="priya.n@abc.example.com", role=RoleName.teacher, institution=abc,
                                     full_name="Priya Nair")).id
    ids["fac2"] = (await factory.user(email="priya.k@xyz.example.com", role=RoleName.teacher, institution=xyz,
                                      full_name="Priya Kumar")).id
    ids["stu"] = (await factory.user(email="s1@abc.example.com", role=RoleName.student, institution=abc,
                                     register_number="23CS001", full_name="Ravi Student")).id
    for i in range(55):
        await factory.user(email=f"bulk{i:02d}@xyz.example.com", role=RoleName.student, institution=xyz,
                           register_number=f"24EC{i:03d}", full_name=f"Bulk Learner {i:02d}")
    return ids


async def test_search_across_colleges(client, factory):
    ids = await _setup(factory)
    h, _ = await _login(client, "root@platform.example.com")
    r = await client.get("/admin/users", params={"q": "priya"}, headers=h)
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 2 and [u["full_name"] for u in body["items"]] == ["Priya Kumar", "Priya Nair"]
    nair = body["items"][1]
    assert nair["colleges"][0]["code"] == "ABC" and nair["colleges"][0]["roles"] == ["teacher"]

    # Roll number, email and college filter.
    r = await client.get("/admin/users", params={"q": "23cs0"}, headers=h)
    assert [u["id"] for u in r.json()["items"]] == [ids["stu"]]
    assert r.json()["items"][0]["colleges"][0]["roll_number"] == "23CS001"
    r = await client.get("/admin/users", params={"q": "xyz.example", "institution_id": ids["xyz"]}, headers=h)
    assert r.json()["total"] == 56
    r = await client.get("/admin/users", params={"q": "%"}, headers=h)
    assert r.status_code == 422

    # 50 per page.
    r = await client.get("/admin/users", params={"q": "learner"}, headers=h)
    assert (r.json()["total"], len(r.json()["items"]), r.json()["pages"]) == (55, 50, 2)
    r = await client.get("/admin/users", params={"q": "learner", "page": 2}, headers=h)
    assert len(r.json()["items"]) == 5
    r = await client.get("/admin/users", params={"role": "super_admin"}, headers=h)
    assert r.json()["total"] == 2
    r = await client.get("/admin/users", params={"role": "teacher", "institution_id": ids["abc"]}, headers=h)
    assert [u["id"] for u in r.json()["items"]] == [ids["fac"]]


async def test_college_admin_keeps_own_screen(client, factory):
    ids = await _setup(factory)
    h, _ = await _login(client, "admin@abc.example.com")
    assert (await client.get("/admin/users", params={"q": "priya"}, headers=h)).status_code == 403
    r = await client.post(f"/admin/users/{ids['fac']}/disable", json={"reason": "Left the college"}, headers=h)
    assert r.status_code == 403
    # Their own People list still works and shows only their college.
    r = await client.get(f"/institutions/{ids['abc']}/members", headers=h)
    assert r.status_code == 200
    assert ids["fac2"] not in {m["user_id"] for m in r.json()}


async def test_disable_signs_out_everywhere_and_is_audited(client, factory, sessionmaker):
    ids = await _setup(factory)
    h, _ = await _login(client, "root@platform.example.com")
    fac_h, fac_refresh = await _login(client, "priya.n@abc.example.com")
    assert (await client.get("/auth/me", headers=fac_h)).status_code == 200

    url = f"/admin/users/{ids['fac']}"
    r = await client.post(f"{url}/disable", json={"reason": "  "}, headers=h)
    assert r.status_code == 422 and "A reason is required" in r.text
    r = await client.post(f"{url}/disable", json={"reason": "Reported  lost phone"}, headers=h)
    assert r.status_code == 200 and r.json()["status"] == "disabled"

    assert (await client.get("/auth/me", headers=fac_h)).status_code == 401
    assert (await client.post("/auth/refresh", json={"refresh_token": fac_refresh})).status_code in (401, 403)
    r = await client.post("/auth/login", json={"email": "priya.n@abc.example.com", "password": "Password123!"})
    assert r.status_code == 403
    async with sessionmaker() as s:
        open_tokens = (await s.scalars(select(RefreshToken).where(
            RefreshToken.user_id == ids["fac"], RefreshToken.revoked_at.is_(None)))).all()
        event = await s.scalar(select(AuditEvent).where(AuditEvent.event_type == "user.disabled"))
    assert open_tokens == []
    assert event.institution_id == ids["abc"] and event.actor_user_id == ids["root"]
    assert event.detail["reason"] == "Reported lost phone" and event.detail["by_platform"] is True

    assert (await client.post(f"{url}/disable", json={"reason": "again"}, headers=h)).status_code == 409
    r = await client.post(f"{url}/enable", json={"reason": "Verified by phone"}, headers=h)
    assert r.status_code == 200 and r.json()["status"] == "active"
    assert (await client.post(f"{url}/enable", json={"reason": "again"}, headers=h)).status_code == 409
    await _login(client, "priya.n@abc.example.com")


async def test_super_admin_guards(client, factory):
    ids = await _setup(factory)
    h, _ = await _login(client, "root@platform.example.com")
    r = await client.post(f"/admin/users/{ids['root']}/disable", json={"reason": "test"}, headers=h)
    assert r.status_code == 400
    r = await client.post(f"/admin/users/{ids['root2']}/disable", json={"reason": "Left the team"}, headers=h)
    assert r.status_code == 200
    h2, _ = await _login(client, "root@platform.example.com")
    r = await client.post(f"/admin/users/{ids['root2']}/access-link", headers=h2)
    assert r.status_code == 403


async def test_access_link_emailed_or_returned_once(client, factory, sessionmaker):
    ids = await _setup(factory)
    h, _ = await _login(client, "root@platform.example.com")
    box = CapturingProvider()
    set_email_provider(box)
    try:
        r = await client.post(f"/admin/users/{ids['fac']}/access-link", headers=h)
    finally:
        set_email_provider(ConsoleProvider())
    assert r.status_code == 200
    assert r.json()["email_sent"] is True and "token" not in r.json()
    assert box.sent[0].to == "priya.n@abc.example.com"

    # Console provider: not sent, so the token comes back once and works.
    r = await client.post(f"/admin/users/{ids['stu']}/access-link", headers=h)
    token = r.json()["token"]
    r = await client.post("/auth/password/reset-confirm", json={"token": token, "new_password": "NewPassword456!"})
    assert r.status_code == 204, r.text

    await client.post(f"/admin/users/{ids['fac']}/disable", json={"reason": "Left"}, headers=h)
    r = await client.post(f"/admin/users/{ids['fac']}/access-link", headers=h)
    assert r.status_code == 409


async def test_change_college_roles(client, factory, sessionmaker):
    ids = await _setup(factory)
    h, _ = await _login(client, "root@platform.example.com")
    url = f"/admin/users/{ids['fac']}/roles"
    r = await client.put(url, json={"institution_id": ids["abc"], "roles": ["teacher", "institution_admin"],
                                    "reason": "New HoD office duties"}, headers=h)
    assert r.status_code == 200
    assert r.json()["colleges"][0]["roles"] == ["institution_admin", "teacher"]
    fac_h, _ = await _login(client, "priya.n@abc.example.com")
    assert "institution_admin" in (await client.get("/auth/me", headers=fac_h)).json()["roles"]

    # The other College Admin can now step down; the last one cannot.
    r = await client.put(f"/admin/users/{ids['admin']}/roles", json={
        "institution_id": ids["abc"], "roles": ["teacher"], "reason": "Stepping down"}, headers=h)
    assert r.status_code == 200
    r = await client.put(url, json={"institution_id": ids["abc"], "roles": ["teacher"], "reason": "Back"},
                         headers=h)
    assert r.status_code == 409 and "only active College Admin" in r.json()["detail"]

    r = await client.put(f"/admin/users/{ids['stu']}/roles", json={
        "institution_id": ids["abc"], "roles": ["teacher"], "reason": "x y z"}, headers=h)
    assert r.status_code == 409
    r = await client.put(url, json={"institution_id": ids["xyz"], "roles": ["teacher"], "reason": "x y z"},
                         headers=h)
    assert r.status_code == 404
    r = await client.put(url, json={"institution_id": ids["abc"], "roles": ["student"], "reason": "x y z"},
                         headers=h)
    assert r.status_code == 422
    async with sessionmaker() as s:
        ev = (await s.scalars(select(AuditEvent).where(AuditEvent.event_type == "user.roles_changed")
                              .order_by(AuditEvent.id))).all()
    assert ev[0].detail["previous"] == ["teacher"] and ev[0].detail["roles"] == ["institution_admin", "teacher"]
    assert ev[0].institution_id == ids["abc"]

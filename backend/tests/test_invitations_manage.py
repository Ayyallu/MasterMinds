"""US-22 (gap #9): list, revoke and re-send invitations."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.models import AuditEvent, Invitation, RoleName


async def _headers(client, email):
    r = await client.post("/auth/login", json={"email": email, "password": "Password123!"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def _setup(factory):
    a = await factory.institution("INVA")
    b = await factory.institution("INVB")
    await factory.user(email="inva_admin@example.com", full_name="Asha Admin", role=RoleName.institution_admin, institution=a)
    await factory.user(email="invb_admin@example.com", role=RoleName.institution_admin, institution=b)
    await factory.user(email="inva_fac@example.com", role=RoleName.teacher, institution=a)
    return a, b


async def _invite(client, inst, h, **body):
    r = await client.post(f"/institutions/{inst.id}/invitations", json={"role": "teacher", **body}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


async def _accept(client, token, name="New Person"):
    return await client.post("/invitations/accept", json={"token": token, "full_name": name, "password": "Password123!"})


async def test_list_shows_status_and_expiry(client, factory, sessionmaker):
    a, b = await _setup(factory)
    h = await _headers(client, "inva_admin@example.com")
    first = await _invite(client, a, h, email="one@example.com")
    second = await _invite(client, a, h, role="student", register_number="23CS001")
    async with sessionmaker() as s:
        inv = await s.get(Invitation, second["id"])
        inv.expires_at = datetime.now(timezone.utc) - timedelta(days=1)
        await s.commit()
    r = await client.get(f"/institutions/{a.id}/invitations", headers=h)
    assert r.status_code == 200
    rows = {x["id"]: x for x in r.json()}
    assert rows[first["id"]]["status"] == "pending" and rows[first["id"]]["email"] == "one@example.com"
    assert rows[first["id"]]["created_by_name"] == "Asha Admin" and rows[first["id"]]["expires_at"]
    assert rows[second["id"]]["status"] == "expired" and rows[second["id"]]["register_number"] == "23CS001"
    only = (await client.get(f"/institutions/{a.id}/invitations?status=expired", headers=h)).json()
    assert [x["id"] for x in only] == [second["id"]]

    # Other colleges and faculty cannot see them.
    hb = await _headers(client, "invb_admin@example.com")
    assert (await client.get(f"/institutions/{b.id}/invitations", headers=hb)).json() == []
    assert (await client.get(f"/institutions/{a.id}/invitations", headers=hb)).status_code == 403
    hf = await _headers(client, "inva_fac@example.com")
    assert (await client.get(f"/institutions/{a.id}/invitations", headers=hf)).status_code == 403


async def test_revoke_closes_the_link(client, factory, sessionmaker):
    a, b = await _setup(factory)
    h = await _headers(client, "inva_admin@example.com")
    inv = await _invite(client, a, h)
    r = await client.post(f"/institutions/{a.id}/invitations/{inv['id']}/revoke", headers=h)
    assert r.status_code == 200 and r.json()["status"] == "revoked" and r.json()["changed"] is True
    again = await client.post(f"/institutions/{a.id}/invitations/{inv['id']}/revoke", headers=h)
    assert again.json()["changed"] is False
    res = await _accept(client, inv["invitation_token"])
    assert res.status_code == 400 and res.json()["detail"] == "This invitation is no longer valid"
    # Revoked invitations cannot be re-sent; another college's admin gets 404.
    assert (await client.post(f"/institutions/{a.id}/invitations/{inv['id']}/resend", headers=h)).status_code == 409
    hb = await _headers(client, "invb_admin@example.com")
    assert (await client.post(f"/institutions/{b.id}/invitations/{inv['id']}/revoke", headers=hb)).status_code == 404
    async with sessionmaker() as s:
        actions = (await s.execute(select(AuditEvent.event_type).where(AuditEvent.institution_id == a.id))).scalars().all()
    assert actions.count("account.invitation_revoked") == 1


async def test_resend_replaces_the_token(client, factory, sessionmaker):
    a, _ = await _setup(factory)
    h = await _headers(client, "inva_admin@example.com")
    inv = await _invite(client, a, h)
    async with sessionmaker() as s:
        row = await s.get(Invitation, inv["id"])
        row.expires_at = datetime.now(timezone.utc) - timedelta(days=1)
        await s.commit()
    r = await client.post(f"/institutions/{a.id}/invitations/{inv['id']}/resend", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "pending" and body["email_sent"] is False and body["invitation_token"]
    expires = datetime.fromisoformat(body["expires_at"])
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    assert expires - datetime.now(timezone.utc) > timedelta(days=13)
    assert (await _accept(client, inv["invitation_token"])).status_code == 400
    assert (await _accept(client, body["invitation_token"], "Fresh Faculty")).status_code == 201
    # Accepted invitations cannot be revoked or re-sent.
    assert (await client.post(f"/institutions/{a.id}/invitations/{inv['id']}/revoke", headers=h)).status_code == 409
    assert (await client.post(f"/institutions/{a.id}/invitations/{inv['id']}/resend", headers=h)).status_code == 409
    async with sessionmaker() as s:
        actions = (await s.execute(select(AuditEvent.event_type).where(AuditEvent.institution_id == a.id))).scalars().all()
    assert actions.count("account.invitation_resent") == 1

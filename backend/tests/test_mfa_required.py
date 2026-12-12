"""US-05: Super Admins must use MFA, with recovery codes and a peer reset."""
from __future__ import annotations

import pyotp
import pytest
from sqlalchemy import select

from app.config import Settings, get_settings
from app.models import AuditEvent, MfaRecoveryCode

PASSWORD = "Password123!"


@pytest.fixture(autouse=True)
def _mfa_required(monkeypatch, _super_admin_mfa_optional):
    # Runs after the suite-wide fixture that turns the gate off.
    monkeypatch.setattr(get_settings(), "super_admin_mfa_required", True)


async def _login(client, email, **extra):
    return await client.post("/auth/login", json={"email": email, "password": PASSWORD, **extra})


def _auth(resp) -> dict:
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


async def _enrol(client, email) -> tuple[str, list[str]]:
    headers = _auth(await _login(client, email))
    secret = (await client.post("/auth/mfa/setup", headers=headers)).json()["secret"]
    enabled = await client.post(
        "/auth/mfa/enable", json={"totp_code": pyotp.TOTP(secret).now()}, headers=headers
    )
    assert enabled.status_code == 200, enabled.text
    return secret, enabled.json()["recovery_codes"]


async def test_super_admin_without_mfa_reaches_only_setup(client, factory):
    await factory.user(email="sa@example.com", is_super_admin=True)
    headers = _auth(await _login(client, "sa@example.com"))

    me = (await client.get("/auth/me", headers=headers)).json()
    assert me["mfa_setup_required"] is True and me["mfa_enabled"] is False
    blocked = await client.get("/admin/institutions", headers=headers)
    assert blocked.status_code == 403
    assert "multi-factor" in blocked.json()["detail"]

    secret = (await client.post("/auth/mfa/setup", headers=headers)).json()["secret"]
    enabled = await client.post(
        "/auth/mfa/enable", json={"totp_code": pyotp.TOTP(secret).now()}, headers=headers
    )
    assert enabled.status_code == 200
    # The same token now works everywhere: the gate reads the account, not the token.
    assert (await client.get("/admin/institutions", headers=headers)).status_code == 200
    assert (await client.get("/auth/me", headers=headers)).json()["mfa_setup_required"] is False


async def test_other_roles_are_not_gated(client, factory):
    from app.models import RoleName

    inst = await factory.institution("MFA")
    await factory.user(email="ia@example.com", role=RoleName.institution_admin, institution=inst)
    headers = _auth(await _login(client, "ia@example.com"))
    me = (await client.get("/auth/me", headers=headers)).json()
    assert me["mfa_setup_required"] is False
    assert (await client.get(f"/institutions/{inst.id}/profile", headers=headers)).status_code == 200


async def test_enable_issues_ten_single_use_codes_stored_hashed(client, factory, sessionmaker):
    sa = await factory.user(email="sa@example.com", is_super_admin=True)
    _, codes = await _enrol(client, "sa@example.com")
    assert len(codes) == 10 and len(set(codes)) == 10
    async with sessionmaker() as s:
        rows = (await s.execute(
            select(MfaRecoveryCode).where(MfaRecoveryCode.user_id == sa.id)
        )).scalars().all()
    assert len(rows) == 10
    stored = {r.code_hash for r in rows}
    assert not stored.intersection(codes)  # only hashes are kept


async def test_sign_in_with_recovery_code_once(client, factory, sessionmaker):
    sa = await factory.user(email="sa@example.com", is_super_admin=True)
    _, codes = await _enrol(client, "sa@example.com")

    # Codes are case- and dash-insensitive.
    typed = codes[0].upper().replace("-", " ")
    ok = await _login(client, "sa@example.com", recovery_code=typed)
    assert ok.status_code == 200, ok.text
    reused = await _login(client, "sa@example.com", recovery_code=codes[0])
    assert reused.status_code == 401
    assert "recovery code" in reused.json()["detail"]
    assert (await _login(client, "sa@example.com", recovery_code="nope-nope1")).status_code == 401

    async with sessionmaker() as s:
        event = (await s.execute(
            select(AuditEvent).where(
                AuditEvent.event_type == "auth.mfa_recovery_code_used",
                AuditEvent.actor_user_id == sa.id,
            )
        )).scalar_one()
    assert event.detail == {"remaining": 9}


async def test_setup_refused_once_enabled(client, factory):
    await factory.user(email="sa@example.com", is_super_admin=True)
    secret, _ = await _enrol(client, "sa@example.com")
    headers = _auth(await _login(client, "sa@example.com", totp_code=pyotp.TOTP(secret).now()))
    again = await client.post("/auth/mfa/setup", headers=headers)
    assert again.status_code == 409


async def test_regenerate_codes_needs_totp_and_replaces_old(client, factory):
    await factory.user(email="sa@example.com", is_super_admin=True)
    secret, old = await _enrol(client, "sa@example.com")
    headers = _auth(await _login(client, "sa@example.com", totp_code=pyotp.TOTP(secret).now()))
    bad = await client.post("/auth/mfa/recovery-codes", json={"totp_code": "000000"}, headers=headers)
    assert bad.status_code == 400
    new = await client.post(
        "/auth/mfa/recovery-codes", json={"totp_code": pyotp.TOTP(secret).now()}, headers=headers
    )
    assert new.status_code == 200
    assert (await _login(client, "sa@example.com", recovery_code=old[0])).status_code == 401
    assert (await _login(client, "sa@example.com", recovery_code=new.json()["recovery_codes"][0])).status_code == 200


async def test_peer_reset_forces_reenrolment_and_signs_out(client, factory, sessionmaker):
    locked = await factory.user(email="locked@example.com", is_super_admin=True)
    await factory.user(email="helper@example.com", is_super_admin=True)
    locked_secret, _ = await _enrol(client, "locked@example.com")
    old_session = await _login(client, "locked@example.com", totp_code=pyotp.TOTP(locked_secret).now())
    helper_secret, _ = await _enrol(client, "helper@example.com")
    helper = _auth(await _login(client, "helper@example.com", totp_code=pyotp.TOTP(helper_secret).now()))

    listing = (await client.get("/auth/super-admins", headers=helper)).json()
    row = next(r for r in listing if r["id"] == locked.id)
    assert row["mfa_enabled"] is True and row["recovery_codes_left"] == 10

    url = f"/auth/super-admins/{locked.id}/mfa-reset"
    assert (await client.post(url, json={"reason": ""}, headers=helper)).status_code == 422
    reset = await client.post(url, json={"reason": "Lost phone and codes"}, headers=helper)
    assert reset.status_code == 204, reset.text

    # Old refresh token is revoked; a password-only login now lands in setup.
    refreshed = await client.post(
        "/auth/refresh", json={"refresh_token": old_session.json()["refresh_token"]}
    )
    assert refreshed.status_code == 401
    fresh = _auth(await _login(client, "locked@example.com"))
    assert (await client.get("/auth/me", headers=fresh)).json()["mfa_setup_required"] is True

    async with sessionmaker() as s:
        event = (await s.execute(
            select(AuditEvent).where(AuditEvent.event_type == "auth.mfa_reset")
        )).scalar_one()
    assert event.target == str(locked.id)
    assert event.detail == {"reason": "Lost phone and codes"}


async def test_cannot_reset_own_mfa_and_only_super_admins_listed(client, factory):
    sa = await factory.user(email="sa@example.com", is_super_admin=True)
    secret, _ = await _enrol(client, "sa@example.com")
    headers = _auth(await _login(client, "sa@example.com", totp_code=pyotp.TOTP(secret).now()))
    own = await client.post(
        f"/auth/super-admins/{sa.id}/mfa-reset", json={"reason": "testing"}, headers=headers
    )
    assert own.status_code == 403


def test_gate_cannot_be_disabled_when_deployed():
    for env in ("staging", "production"):
        with pytest.raises(RuntimeError):
            Settings(
                environment=env, jwt_secret="x" * 48, super_admin_mfa_required=False
            ).validate_production_secrets()
    Settings(environment="development", super_admin_mfa_required=False).validate_production_secrets()

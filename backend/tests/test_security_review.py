"""Regression tests for the security review (sign-in, resets, request size)."""
from __future__ import annotations

import logging
import time

import pyotp
import pytest
from sqlalchemy import select

from app.config import Settings
from app.main import MAX_BODY_BYTES
from app.models import RoleName, User
from app.services import auth_service

PASSWORD = "Password123!"


async def _login(client, email: str, password: str = PASSWORD, **extra):
    return await client.post("/auth/login", json={"email": email, "password": password, **extra})


def _auth(r) -> dict:
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def _reset_link(sessionmaker, email: str) -> str:
    async with sessionmaker() as s:
        raw = await auth_service.create_password_reset(s, email)
        await s.commit()
        return raw


async def _confirm(client, token: str, password: str):
    return await client.post(
        "/auth/password/reset-confirm", json={"token": token, "new_password": password}
    )


# --- set-password links ------------------------------------------------------
async def test_using_one_reset_link_ends_the_others(client, factory, sessionmaker):
    await factory.user(email="links@example.com", role=RoleName.teacher,
                       institution=await factory.institution("SRA"))
    first = await _reset_link(sessionmaker, "links@example.com")
    second = await _reset_link(sessionmaker, "links@example.com")
    assert (await _confirm(client, first, "NewPassword1!")).status_code == 204
    assert (await _confirm(client, second, "Attacker123!")).status_code == 401
    assert (await _login(client, "links@example.com", "NewPassword1!")).status_code == 200


async def test_changing_the_password_ends_open_reset_links(client, factory, sessionmaker):
    await factory.user(email="change@example.com", role=RoleName.teacher,
                       institution=await factory.institution("SRB"))
    link = await _reset_link(sessionmaker, "change@example.com")
    headers = _auth(await _login(client, "change@example.com"))
    r = await client.post("/auth/password/change", headers=headers, json={
        "current_password": PASSWORD, "new_password": "NewPassword1!"})
    assert r.status_code == 204, r.text
    assert (await _confirm(client, link, "Attacker123!")).status_code == 401


# --- guessing the current password with a stolen access token -----------------
async def test_password_change_guesses_are_limited(client, factory):
    await factory.user(email="guess@example.com", role=RoleName.teacher,
                       institution=await factory.institution("SRC"))
    headers = _auth(await _login(client, "guess@example.com"))
    codes = [
        (await client.post("/auth/password/change", headers=headers, json={
            "current_password": f"wrong-{i}", "new_password": "NewPassword1!"})).status_code
        for i in range(11)
    ]
    assert codes == [400] * 10 + [429]


# --- MFA ----------------------------------------------------------------------
async def _super_admin_with_mfa(factory, sessionmaker, email: str) -> str:
    await factory.user(email=email, is_super_admin=True)
    secret = pyotp.random_base32()
    async with sessionmaker() as s:
        user = (await s.execute(select(User).where(User.email == email))).scalar_one()
        user.totp_secret = secret
        user.mfa_enabled = True
        await s.commit()
    return secret


async def test_a_totp_code_signs_in_only_once(client, factory, sessionmaker):
    secret = await _super_admin_with_mfa(factory, sessionmaker, "once@example.com")
    now = time.time()
    code = pyotp.TOTP(secret).at(now)
    assert (await _login(client, "once@example.com", totp_code=code)).status_code == 200
    again = await _login(client, "once@example.com", totp_code=code)
    assert again.status_code == 401
    assert "already been used" in again.json()["detail"]
    fresh = pyotp.TOTP(secret).at(now + 30)
    assert (await _login(client, "once@example.com", totp_code=fresh)).status_code == 200


async def test_mfa_guesses_are_limited_across_addresses(client, factory, sessionmaker, monkeypatch):
    from app.routers import auth as auth_router

    secret = await _super_admin_with_mfa(factory, sessionmaker, "mfa@example.com")
    addresses = iter(f"10.0.0.{i}" for i in range(1, 50))
    monkeypatch.setattr(auth_router, "_client_ip", lambda request: next(addresses))
    valid = {pyotp.TOTP(secret).at(time.time() + d) for d in (-60, -30, 0, 30, 60)}
    wrong = next(c for c in ("000000", "111111", "222222", "333333", "444444", "555555")
                 if c not in valid)
    codes = [
        (await _login(client, "mfa@example.com", totp_code=wrong)).status_code for _ in range(11)
    ]
    assert codes == [401] * 10 + [429]
    # A wrong password never touches the MFA counter, so only someone who
    # knows the password can use it up.


async def test_wrong_passwords_do_not_use_up_mfa_attempts(client, factory, sessionmaker, monkeypatch):
    from app.routers import auth as auth_router

    secret = await _super_admin_with_mfa(factory, sessionmaker, "calm@example.com")
    addresses = iter(f"10.0.1.{i}" for i in range(1, 50))
    monkeypatch.setattr(auth_router, "_client_ip", lambda request: next(addresses))
    for _ in range(12):
        r = await _login(client, "calm@example.com", "wrong-password", totp_code="000000")
        assert r.status_code == 401
    ok = await _login(client, "calm@example.com", totp_code=pyotp.TOTP(secret).now())
    assert ok.status_code == 200


# --- input sizes ----------------------------------------------------------------
async def test_very_long_passwords_are_refused_before_hashing(client, factory):
    await factory.user(email="long@example.com", role=RoleName.teacher,
                       institution=await factory.institution("SRD"))
    assert (await _login(client, "long@example.com", "x" * 1025)).status_code == 422
    headers = _auth(await _login(client, "long@example.com"))
    r = await client.post("/auth/password/change", headers=headers, json={
        "current_password": PASSWORD, "new_password": "x" * 129})
    assert r.status_code == 422


async def test_body_limit_applies_without_a_content_length(client):
    sent = 0

    async def chunks():
        nonlocal sent
        while sent <= MAX_BODY_BYTES * 2:
            sent += 1024 * 1024
            yield b"x" * (1024 * 1024)

    r = await client.post("/auth/login", content=chunks(),
                          headers={"content-type": "application/json"})
    assert r.status_code == 413
    assert sent <= MAX_BODY_BYTES + 2 * 1024 * 1024  # stopped reading at the limit


# --- student search -----------------------------------------------------------------
async def test_student_search_treats_wildcards_as_text(client, factory):
    inst = await factory.institution("SRE")
    await factory.user(email="sre_admin@example.com", role=RoleName.institution_admin, institution=inst)
    await factory.user(email="sre_student@example.com", role=RoleName.student, institution=inst,
                       register_number="SRE01")
    headers = _auth(await _login(client, "sre_admin@example.com"))
    url = f"/institutions/{inst.id}/students"
    assert (await client.get(url, params={"q": "sre01"}, headers=headers)).json()["total"] == 1
    assert (await client.get(url, params={"q": "%"}, headers=headers)).json()["total"] == 0


# --- configuration ----------------------------------------------------------------
_DEPLOYED = {"environment": "production", "jwt_secret": "j" * 40, "super_admin_mfa_required": True}


def test_insecure_refresh_cookie_is_refused_when_deployed():
    Settings(_env_file=None, **_DEPLOYED).validate_production_secrets()
    with pytest.raises(RuntimeError):
        Settings(_env_file=None, **_DEPLOYED, refresh_cookie_secure=False).validate_production_secrets()


def test_short_proxy_secret_is_warned_about_without_showing_it(monkeypatch):
    messages = []
    monkeypatch.setattr(logging.getLogger("masterminds"), "warning", lambda m, *a: messages.append(m))
    Settings(_env_file=None, **_DEPLOYED, proxy_shared_secret="shorty").validate_production_secrets()
    assert len(messages) == 1 and "PROXY_SHARED_SECRET" in messages[0] and "shorty" not in messages[0]

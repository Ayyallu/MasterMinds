"""US-53: signing in with the college's Google or Microsoft account. The
companies are faked at the HTTP level, with real signatures."""
from __future__ import annotations

import json
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pyotp
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import select

from app import sso
from app.config import get_settings
from app.models import AuditEvent, ExternalIdentity, RoleName, User

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
TENANT = "11111111-2222-3333-4444-555555555555"
OTHER_TENANT = "99999999-2222-3333-4444-555555555555"


class Company:
    """What the token address answers next, and what it was asked."""

    def __init__(self):
        self.claims: dict = {}
        self.key, self.status, self.asked = KEY, 200, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key()))
            return httpx.Response(200, json={"keys": [{**jwk, "kid": "k1", "alg": "RS256", "use": "sig"}]})
        self.asked.append({k: v[0] for k, v in parse_qs(request.content.decode()).items()})
        if self.status != 200:
            return httpx.Response(self.status, json={"error": "invalid_grant"})
        return httpx.Response(200, json={
            "id_token": jwt.encode(self.claims, self.key, algorithm="RS256", headers={"kid": "k1"})})


@pytest.fixture
def company(monkeypatch):
    s = get_settings()
    for name in ("google", "microsoft"):
        monkeypatch.setattr(s, f"{name}_client_id", f"{name}-id")
        monkeypatch.setattr(s, f"{name}_client_secret", f"{name}-secret")
    fake = Company()
    monkeypatch.setattr(sso, "_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(fake)))
    monkeypatch.setattr(sso, "_keys", {})
    return fake


def _claims(provider: str, email: str, nonce: str, /, **changes) -> dict:
    now = int(time.time())
    base = {"sub": "s-1", "aud": f"{provider}-id", "iat": now, "exp": now + 600, "nonce": nonce}
    if provider == "google":
        base |= {"iss": "https://accounts.google.com", "email": email, "email_verified": True,
                 "hd": email.split("@")[1]}
    else:
        base |= {"iss": f"https://login.microsoftonline.com/{TENANT}/v2.0", "tid": TENANT, "oid": "o-1",
                 "preferred_username": email}
    return base | changes


async def _login(client, company, address, /, provider="google", **changes):
    began = (await client.post("/auth/sso/start", json={"provider": provider})).json()
    asked = {k: v[0] for k, v in parse_qs(urlsplit(began["url"]).query).items()}
    company.claims = _claims(provider, address, asked["nonce"], **changes)
    return await client.post("/auth/sso/finish", json={
        "code": "c-1", "state": asked["state"], "ticket": began["ticket"]})


async def _college(client, factory, code="SS", domain="abc.example.com"):
    inst = await factory.institution(code)
    admin = f"admin@{domain}"
    await factory.user(email=admin, role=RoleName.institution_admin, institution=inst)
    r = await client.post("/auth/login", json={"email": admin, "password": "Password123!"})
    return inst, {"Authorization": f"Bearer {r.json()['access_token']}"}


async def _turn_on(client, inst, head, provider="google", domains=("abc.example.com",), tenant=TENANT):
    r = await client.put(f"/institutions/{inst.id}/sso/{provider}", headers=head,
                         json={"domains": list(domains), "tenant_id": tenant})
    assert r.status_code == 200, r.text
    return r.json()


async def test_google_signs_in_to_the_existing_account(client, factory, sessionmaker, company):
    inst, head = await _college(client, factory)
    stu = await factory.user(email="asha@abc.example.com", role=RoleName.student, institution=inst)
    assert (await client.get("/public/sso")).json() == {"providers": []}
    # Not turned on yet.
    r = await _login(client, company, "asha@abc.example.com")
    assert r.status_code == 403 and "not turned on" in r.json()["detail"]

    out = await _turn_on(client, inst, head, domains=["ABC.example.com "])
    assert out["google"] == {"available": True, "domains": ["abc.example.com"], "tenant_id": None}
    assert (await client.get("/public/sso?college=ss")).json() == {"providers": ["google"]}
    assert (await client.get("/public/sso?college=nope")).json() == {"providers": []}

    r = await _login(client, company, "Asha@ABC.example.com", hd="abc.example.com")
    assert r.status_code == 200, r.text
    me = await client.get("/auth/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"})
    assert me.json()["id"] == stu.id and r.json()["mfa_ticket"] is None and r.json()["refresh_token"]
    sent = company.asked[-1]
    assert sent["client_secret"] == "google-secret" and sent["redirect_uri"].endswith("/login/sso")
    assert len(sent["code_verifier"]) >= 43
    async with sessionmaker() as s:
        assert await s.scalar(select(AuditEvent.id).where(
            AuditEvent.event_type == "auth.login_success", AuditEvent.actor_user_id == stu.id))
        assert await s.scalar(select(AuditEvent.id).where(AuditEvent.event_type == "sso.settings_changed"))

    # In a browser the refresh token is only in the cookie.
    began = (await client.post("/auth/sso/start", json={"provider": "google"})).json()
    q = {k: v[0] for k, v in parse_qs(urlsplit(began["url"]).query).items()}
    assert q["code_challenge_method"] == "S256" and "google-secret" not in began["url"]
    company.claims = _claims("google", "asha@abc.example.com", q["nonce"])
    r = await client.post("/auth/sso/finish", headers={"X-Refresh-Cookie": "1"},
                          json={"code": "c", "state": q["state"], "ticket": began["ticket"]})
    assert r.json()["refresh_token"] is None and "mm_refresh=" in r.headers["set-cookie"]


async def test_unknown_people_are_refused_and_not_created(client, factory, sessionmaker, company):
    inst, head = await _college(client, factory)
    await _turn_on(client, inst, head)
    other = await factory.institution("OTH")
    await factory.user(email="ravi@abc.example.com", role=RoleName.student, institution=other)
    for email in ("nobody@abc.example.com", "ravi@abc.example.com"):  # the second is of another college
        r = await _login(client, company, email)
        assert (r.status_code, r.json()["detail"]) == (403, "No account for this email. Ask your college admin.")
    async with sessionmaker() as s:
        assert await s.scalar(select(User.id).where(User.email == "nobody@abc.example.com")) is None


async def test_answers_that_prove_nothing_are_refused(client, factory, company):
    inst, head = await _college(client, factory)
    await factory.user(email="asha@abc.example.com", role=RoleName.student, institution=inst)
    await _turn_on(client, inst, head)
    asha = "asha@abc.example.com"
    for bad in ({"aud": "someone-else"}, {"iss": "https://evil.example.com"}, {"nonce": "other"},
                {"email_verified": False}, {"exp": int(time.time()) - 600}):
        assert (await _login(client, company, asha, **bad)).status_code == 400, bad
    # A private Google account with that address, or another organisation's.
    for hd in (None, "evil.example.com"):
        assert (await _login(client, company, asha, hd=hd)).status_code == 403
    company.key = OTHER_KEY
    assert (await _login(client, company, asha)).status_code == 400
    company.key, company.status = KEY, 400
    assert (await _login(client, company, asha)).status_code == 400
    company.status = 200
    # Another browser's answer, a ticket of another kind and an access token.
    began = (await client.post("/auth/sso/start", json={"provider": "google"})).json()
    access = head["Authorization"].split()[1]
    for state, ticket in (("wrong", began["ticket"]), ("x", access), ("x", "rubbish")):
        r = await client.post("/auth/sso/finish", json={"code": "c", "state": state, "ticket": ticket})
        assert r.status_code == 400
    # The ticket is no way in either.
    r = await client.get("/auth/me", headers={"Authorization": f"Bearer {began['ticket']}"})
    assert r.status_code == 401
    assert (await _login(client, company, asha)).status_code == 200


async def test_microsoft_needs_the_colleges_own_directory(client, factory, company):
    inst, head = await _college(client, factory)
    await factory.user(email="asha@abc.example.com", role=RoleName.student, institution=inst)
    await _turn_on(client, inst, head, provider="microsoft")
    asha = "asha@abc.example.com"
    # Another directory can write any address into its tokens.
    r = await _login(client, company, asha, provider="microsoft", tid=OTHER_TENANT,
                     iss=f"https://login.microsoftonline.com/{OTHER_TENANT}/v2.0", email=asha)
    assert r.status_code == 403
    r = await _login(client, company, asha, provider="microsoft", tid=OTHER_TENANT)  # iss of the right one
    assert r.status_code == 400
    # A guest of the right directory, with somebody's address.
    r = await _login(client, company, asha, provider="microsoft", idp=f"https://sts.windows.net/{OTHER_TENANT}/")
    assert r.status_code == 400
    r = await _login(client, company, "guest@evil.example.com", provider="microsoft", email=asha)
    assert r.status_code == 403
    r = await _login(client, company, asha, provider="microsoft", idp=f"https://sts.windows.net/{TENANT}/")
    assert r.status_code == 200, r.text


async def test_an_address_given_to_somebody_else(client, factory, sessionmaker, company):
    inst, head = await _college(client, factory)
    stu = await factory.user(email="asha@abc.example.com", role=RoleName.student, institution=inst)
    await _turn_on(client, inst, head)
    assert (await _login(client, company, "asha@abc.example.com")).status_code == 200
    r = await _login(client, company, "asha@abc.example.com", sub="s-2")
    assert r.status_code == 403 and "different Google account" in r.json()["detail"]
    # A reset by the College Admin removes the connection, and needs a new password first.
    r = await client.post(f"/institutions/{inst.id}/students/{stu.id}/reset-password", headers=head,
                          json={"reason": "New owner of the address", "new_password": "quiet-river-42"})
    assert r.status_code in (200, 201), r.text
    async with sessionmaker() as s:
        assert await s.scalar(select(ExternalIdentity.id)) is None
    r = await _login(client, company, "asha@abc.example.com", sub="s-2")
    assert r.status_code == 403 and "Choose a new one first" in r.json()["detail"]
    token = (await client.post("/auth/login", json={
        "email": "asha@abc.example.com", "password": "quiet-river-42"})).json()["access_token"]
    await client.post("/auth/password/change", headers={"Authorization": f"Bearer {token}"},
                      json={"current_password": "quiet-river-42", "new_password": "calm-forest-77"})
    assert (await _login(client, company, "asha@abc.example.com", sub="s-2")).status_code == 200


async def test_super_admin_still_needs_the_code(client, factory, sessionmaker, company):
    inst, head = await _college(client, factory)
    await _turn_on(client, inst, head)
    boss = await factory.user(email="boss@abc.example.com", role=RoleName.super_admin)
    secret = pyotp.random_base32()
    async with sessionmaker() as s:
        user = await s.get(User, boss.id)
        user.is_super_admin, user.mfa_enabled, user.totp_secret = True, True, secret
        await s.commit()
    r = await _login(client, company, "boss@abc.example.com")
    body = r.json()
    assert r.status_code == 200 and body["access_token"] is None and body["mfa_ticket"]
    assert (await client.get("/auth/me", headers={
        "Authorization": f"Bearer {body['mfa_ticket']}"})).status_code == 401
    ask = lambda **k: client.post("/auth/sso/second-factor", json={"ticket": body["mfa_ticket"], **k})  # noqa: E731
    assert (await ask()).status_code == 401 and (await ask(totp_code="000000")).status_code == 401
    r = await ask(totp_code=pyotp.TOTP(secret).now())
    assert r.status_code == 200 and r.json()["access_token"]


async def test_settings_are_for_college_admins_and_checked(client, factory, company, monkeypatch):
    inst, head = await _college(client, factory)
    await factory.user(email="fac@abc.example.com", role=RoleName.teacher, institution=inst)
    r = await client.post("/auth/login", json={"email": "fac@abc.example.com", "password": "Password123!"})
    fac = {"Authorization": f"Bearer {r.json()['access_token']}"}
    base = f"/institutions/{inst.id}/sso"
    assert (await client.get(base, headers=fac)).status_code == 403
    other = await factory.institution("OTH")
    assert (await client.get(f"/institutions/{other.id}/sso", headers=head)).status_code == 403
    for domains, tenant in ((["gmail.com"], None), (["not a domain"], None), (["a.b"], None)):
        r = await client.put(f"{base}/google", headers=head, json={"domains": domains, "tenant_id": tenant})
        assert r.status_code == 422, domains
    for tenant in (None, "abc", "9188040d-6c67-4c5b-b112-36a304b66dad"):  # the last: private accounts
        r = await client.put(f"{base}/microsoft", headers=head,
                             json={"domains": ["abc.example.com"], "tenant_id": tenant})
        assert r.status_code == 422 and "tenant" in r.json()["detail"]
    await _turn_on(client, inst, head)
    out = await _turn_on(client, inst, head, domains=[])
    assert out["google"]["domains"] == [] and (await client.get("/public/sso")).json() == {"providers": []}
    monkeypatch.setattr(get_settings(), "google_client_secret", "")
    r = await client.put(f"{base}/google", headers=head, json={"domains": ["abc.example.com"]})
    assert r.status_code == 409
    assert (await client.post("/auth/sso/start", json={"provider": "google"})).status_code == 404

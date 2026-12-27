"""US-06: httpOnly refresh cookie, trusted client IP, security headers."""
from __future__ import annotations

import pytest

from app.config import get_settings

COOKIE = {"X-Refresh-Cookie": "1"}


@pytest.fixture
async def user(factory):
    return await factory.user(email="cookie@example.com")


async def _login(client, headers=None):
    return await client.post(
        "/auth/login", json={"email": "cookie@example.com", "password": "Password123!"}, headers=headers or {}
    )


def _present(client, token: str) -> None:
    """Browser sends only the cookie (the jar keeps /api/auth path, the test app has none)."""
    client.cookies.clear()
    client.cookies.set("mm_refresh", token)


def _set_cookie(resp) -> str:
    return resp.headers.get("set-cookie", "")


async def test_browser_login_sets_httponly_cookie_and_hides_token(client, user):
    r = await _login(client, COOKIE)
    assert r.status_code == 200
    assert r.json()["refresh_token"] is None and r.json()["access_token"]
    sc = _set_cookie(r).lower()
    assert sc.startswith("mm_refresh=")
    assert "httponly" in sc and "samesite=strict" in sc and "path=/api/auth" in sc
    assert r.headers["cache-control"] == "no-store"


async def test_api_clients_still_get_body_token(client, user):
    r = await _login(client)
    assert r.json()["refresh_token"] and "set-cookie" not in r.headers


async def test_refresh_with_cookie_rotates_cookie(client, user):
    r = await _login(client, COOKIE)
    old = r.cookies.get("mm_refresh")
    assert old
    _present(client, old)
    ref = await client.post("/auth/refresh", headers=COOKIE)
    assert ref.status_code == 200, ref.text
    assert ref.json()["refresh_token"] is None
    new = ref.cookies.get("mm_refresh")
    assert new and new != old
    _present(client, new)
    ref = await client.post("/auth/refresh", headers=COOKIE)
    assert ref.status_code == 200
    new = ref.cookies.get("mm_refresh")
    # The old cookie is now a replay: refused, the family is revoked, and the
    # response tells the browser to drop the cookie.
    _present(client, old)
    replay = await client.post("/auth/refresh", headers=COOKIE)
    assert replay.status_code == 401
    assert "mm_refresh=" in _set_cookie(replay) and "max-age=0" in _set_cookie(replay).lower()
    _present(client, new)
    after = await client.post("/auth/refresh", headers=COOKIE)
    assert after.status_code == 401


async def test_refresh_without_any_token_is_401(client, user):
    client.cookies.clear()
    r = await client.post("/auth/refresh", headers=COOKIE)
    assert r.status_code == 401


async def test_body_refresh_still_works(client, user):
    tok = (await _login(client)).json()["refresh_token"]
    r = await client.post("/auth/refresh", json={"refresh_token": tok})
    assert r.status_code == 200 and r.json()["refresh_token"]


async def test_logout_revokes_cookie_session_and_clears_cookie(client, user):
    r = await _login(client, COOKIE)
    tok = r.cookies.get("mm_refresh")
    _present(client, tok)
    out = await client.post("/auth/logout")
    assert out.status_code == 204
    assert "max-age=0" in _set_cookie(out).lower()
    _present(client, tok)
    again = await client.post("/auth/refresh", headers=COOKIE)
    assert again.status_code == 401


async def test_cookie_secure_outside_development(client, user, monkeypatch):
    monkeypatch.setattr(get_settings(), "environment", "staging")
    r = await _login(client, COOKIE)
    assert "secure" in _set_cookie(r).lower()
    assert r.headers["strict-transport-security"].startswith("max-age=")


async def test_security_headers_on_api_responses(client):
    r = await client.get("/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert "strict-transport-security" not in r.headers  # local http only


async def test_client_ip_header_trusted_only_with_secret(client, user, monkeypatch):
    from app.net import client_ip

    class Req:
        def __init__(self, headers):
            self.headers = headers
            self.client = type("C", (), {"host": "10.0.0.1"})()

    s = get_settings()
    monkeypatch.setattr(s, "proxy_shared_secret", "")
    assert client_ip(Req({"x-client-ip": "1.2.3.4"})) == "10.0.0.1"
    monkeypatch.setattr(s, "proxy_shared_secret", "s3cret-value")
    assert client_ip(Req({"x-client-ip": "1.2.3.4", "x-proxy-secret": "wrong"})) == "10.0.0.1"
    assert client_ip(Req({"x-client-ip": "1.2.3.4", "x-proxy-secret": "s3cret-value"})) == "1.2.3.4"


async def test_rate_limit_keys_on_forwarded_ip(client, user, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "proxy_shared_secret", "s3cret-value")
    bad = {"email": "cookie@example.com", "password": "nope-nope-nope"}
    for _ in range(s.login_max_attempts):
        await client.post("/auth/login", json=bad, headers={"x-proxy-secret": "s3cret-value", "x-client-ip": "1.1.1.1"})
    blocked = await client.post("/auth/login", json=bad, headers={"x-proxy-secret": "s3cret-value", "x-client-ip": "1.1.1.1"})
    assert blocked.status_code == 429
    other = await client.post(
        "/auth/login",
        json={"email": "cookie@example.com", "password": "Password123!"},
        headers={"x-proxy-secret": "s3cret-value", "x-client-ip": "2.2.2.2"},
    )
    assert other.status_code == 200

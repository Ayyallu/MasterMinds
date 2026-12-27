"""US-06: security headers, httpOnly refresh cookie, cookie-based refresh and sign-out.

The API is a test double behind the app's own /api path, exactly where the
real same-origin proxy lives.
"""
from __future__ import annotations

import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse

import pytest
from playwright.sync_api import BrowserContext, Page, expect

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
SECRET = "automation-refresh-cookie-value"
SET_COOKIE = f"mm_refresh={SECRET}; Path=/api/auth; HttpOnly; SameSite=Strict; Max-Age=604800"
ME = {
    "id": 9006, "full_name": "Automation Admin", "email": "admin@demo.example.com",
    "is_super_admin": False, "roles": ["institution_admin"], "institution_ids": [79],
}


class FakeApi:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str]] = []  # (method, path, cookie header)
        self.valid_access = "fresh-access-token"

    def handle(self, route) -> None:
        req = route.request
        path, method = urlparse(req.url).path.removeprefix("/api"), req.method
        cookie = req.all_headers().get("cookie", "")
        self.calls.append((method, path, cookie))
        auth = req.all_headers().get("authorization", "")
        if path == "/auth/login" and method == "POST":
            assert req.all_headers().get("x-refresh-cookie") == "1"
            return route.fulfill(
                status=200,
                json={"access_token": self.valid_access, "refresh_token": None, "mfa_required": False},
                headers={"set-cookie": SET_COOKIE},
            )
        if path == "/auth/refresh" and method == "POST":
            if f"mm_refresh={SECRET}" not in cookie:
                return route.fulfill(status=401, json={"detail": "Not signed in"})
            return route.fulfill(
                status=200, json={"access_token": self.valid_access, "refresh_token": None},
                headers={"set-cookie": SET_COOKIE},
            )
        if path == "/auth/logout" and method == "POST":
            return route.fulfill(
                status=204, body="",
                headers={"set-cookie": "mm_refresh=; Path=/api/auth; HttpOnly; SameSite=Strict; Max-Age=0"},
            )
        if auth != f"Bearer {self.valid_access}":
            return route.fulfill(status=401, json={"detail": "Token expired"})
        if path == "/auth/me":
            return route.fulfill(status=200, json=ME)
        route.fulfill(status=404, json={"detail": f"Unexpected {method} {path}"})


def _readable_by_scripts(page: Page) -> str:
    return page.evaluate(
        "() => JSON.stringify({ls: Object.entries(localStorage), cookie: document.cookie})"
    )


def test_pages_send_security_headers(page: Page) -> None:
    resp = page.goto(f"{BASE_URL}/admin")
    assert resp is not None
    h = resp.headers
    csp = h["content-security-policy"]
    assert "frame-ancestors 'none'" in csp and "default-src 'self'" in csp
    assert "connect-src 'self'" in csp and "object-src 'none'" in csp
    assert h["x-content-type-options"] == "nosniff"
    assert h["x-frame-options"] == "DENY"
    assert "x-powered-by" not in h


def test_refresh_token_lives_only_in_httponly_cookie(page: Page, context: BrowserContext) -> None:
    api = FakeApi()
    page.add_init_script("localStorage.setItem('mm_refresh_token', 'legacy-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}/admin")
    page.get_by_label("Email").fill("admin@demo.example.com")
    page.get_by_label("Password").fill("Password123!")
    page.get_by_role("button", name="Sign in").click()
    expect(page.get_by_role("button", name="Sign out")).to_be_visible()

    visible = _readable_by_scripts(page)
    assert SECRET not in visible and "mm_refresh" not in visible  # legacy key removed too
    [cookie] = [c for c in context.cookies() if c["name"] == "mm_refresh"]
    assert cookie["httpOnly"] is True and cookie["sameSite"] == "Strict" and cookie["path"] == "/api/auth"


def test_expired_access_token_is_renewed_from_cookie_then_sign_out_revokes(page: Page, context: BrowserContext) -> None:
    api = FakeApi()
    host = urlparse(BASE_URL).hostname
    context.add_cookies([{
        "name": "mm_refresh", "value": SECRET, "domain": host, "path": "/api/auth",
        "httpOnly": True, "sameSite": "Strict", "secure": False,
    }])
    page.add_init_script("localStorage.setItem('mm_access_token', 'stale-access-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}/admin")
    expect(page.get_by_role("button", name="Sign out")).to_be_visible()

    refreshes = [c for c in api.calls if c[1] == "/auth/refresh"]
    assert refreshes and f"mm_refresh={SECRET}" in refreshes[0][2]
    # Cookie is scoped to /api/auth: ordinary API calls never carry it.
    assert all("mm_refresh" not in c[2] for c in api.calls if not c[1].startswith("/auth/"))
    assert page.evaluate("() => localStorage.getItem('mm_access_token')") == "fresh-access-token"

    page.get_by_role("button", name="Sign out").click()
    expect(page.get_by_label("Email")).to_be_visible()
    logout = [c for c in api.calls if c[1] == "/auth/logout"]
    assert logout and f"mm_refresh={SECRET}" in logout[0][2]
    assert not [c for c in context.cookies() if c["name"] == "mm_refresh"]


def _expired_notice(page: Page) -> None:
    expect(page.get_by_text("Your session has expired. Sign in again to continue where you left off.")).to_be_visible()


def test_stale_session_goes_to_sign_in_with_a_notice(page: Page) -> None:
    api = FakeApi()  # no refresh cookie: the server refuses to renew the session
    page.add_init_script("localStorage.setItem('mm_access_token', 'stale-access-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}/admin/audit")
    page.wait_for_url("**/login?expired=1&next=%2Fadmin%2Faudit")
    _expired_notice(page)
    assert page.evaluate("() => localStorage.getItem('mm_access_token')") is None

    # Signing in again returns to the page the user was on.
    page.get_by_label("Email or roll number").fill("admin@demo.example.com")
    page.get_by_label("Password").fill("Password123!")
    page.get_by_role("button", name="Sign in").click()
    page.wait_for_url("**/admin/audit")


def test_session_expiring_on_an_open_page_redirects(page: Page) -> None:
    api = FakeApi()
    page.add_init_script("localStorage.setItem('mm_access_token', 'fresh-access-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}/admin")
    expect(page.get_by_role("button", name="Sign out")).to_be_visible()
    page.wait_for_load_state("networkidle")

    # Long idle: the access token and the refresh session both run out.
    api.valid_access = "token-issued-later"
    page.get_by_role("link", name="Audit log").first.click()
    page.wait_for_url("**/login?expired=1&next=%2Fadmin%2Faudit")
    _expired_notice(page)


def test_proxy_passes_on_the_device_name(page: Page) -> None:
    """The integrity timeline shows it (US-77, B6). Other unknown headers stay out."""
    seen: list[dict[str, str]] = []

    class Api(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            seen.append({k.lower(): v for k, v in self.headers.items()})
            self.send_response(200)
            self.send_header("content-length", "0")
            self.end_headers()

        def log_message(self, *_: object) -> None:
            pass

    try:  # where the website looks for the API when API_PROXY_TARGET is not set
        server = HTTPServer(("127.0.0.1", 8000), Api)
    except OSError:
        pytest.skip("port 8000 is in use")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        headers = {"User-Agent": "MasterMinds app/0.1.0 (android)", "X-Other": "no"}
        assert page.request.get(f"{BASE_URL}/api/health", headers=headers).ok
    finally:
        server.shutdown()
        server.server_close()
    assert seen[0]["user-agent"] == "MasterMinds app/0.1.0 (android)" and "x-other" not in seen[0]

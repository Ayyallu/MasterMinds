"""US-05: a Super Admin must enrol in MFA, saves recovery codes, and can sign in with one.

Runs against a deterministic API test double, so no demo data is touched.
"""
from __future__ import annotations

import os
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
CORS = {
    "access-control-allow-origin": BASE_URL,
    "access-control-allow-credentials": "true",
    "access-control-allow-headers": "authorization,content-type",
    "access-control-allow-methods": "GET,POST,PUT,OPTIONS",
}
CODES = [f"abcde-{n:05d}" for n in range(10)]


class FakeApi:
    def __init__(self, mfa_enabled: bool) -> None:
        self.mfa_enabled = mfa_enabled
        self.logins: list[dict] = []

    def handle(self, route) -> None:
        request = route.request
        path, method = urlparse(request.url).path.removeprefix("/api"), request.method
        if method == "OPTIONS":
            route.fulfill(status=204, headers=CORS)
        elif path == "/auth/login" and method == "POST":
            body = request.post_data_json or {}
            self.logins.append(body)
            if self.mfa_enabled and not (body.get("totp_code") or body.get("recovery_code")):
                self._json(route, 401, {"detail": "MFA code required"})
            else:
                self._json(route, 200, {
                    "access_token": "automation-root-token", "refresh_token": "automation-root-refresh",
                    "token_type": "bearer", "mfa_required": False,
                })
        elif path == "/auth/me":
            self._json(route, 200, {
                "id": 1, "full_name": "Automation Root", "email": "root@demo.example.com",
                "is_super_admin": True, "roles": ["super_admin"], "institution_ids": [],
                "mfa_enabled": self.mfa_enabled, "mfa_setup_required": not self.mfa_enabled,
            })
        elif path == "/auth/mfa/setup" and method == "POST":
            self._json(route, 200, {
                "secret": "JBSWY3DPEHPK3PXP",
                "otpauth_uri": "otpauth://totp/MasterMinds:root?secret=JBSWY3DPEHPK3PXP",
            })
        elif path == "/auth/mfa/enable" and method == "POST":
            self.mfa_enabled = True
            self._json(route, 200, {"recovery_codes": CODES})
        else:
            # Any other call before MFA is on would be refused by the real API.
            status = 403 if not self.mfa_enabled else 200
            self._json(route, status, [] if status == 200 else {"detail": "MFA setup required"})

    @staticmethod
    def _json(route, status: int, payload) -> None:
        route.fulfill(status=status, json=payload, headers=CORS)


def test_super_admin_is_forced_through_mfa_setup(page: Page) -> None:
    api = FakeApi(mfa_enabled=False)
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}/admin/institutions")
    page.get_by_label("Email").fill("root@demo.example.com")
    page.get_by_label("Password").fill("Automation-Only-Password")
    page.get_by_role("button", name="Sign in").click()

    expect(page.get_by_role("heading", name="Set up multi-factor authentication")).to_be_visible()
    expect(page.get_by_role("link", name="Institutions", exact=True)).to_have_count(0)  # no other screens

    page.get_by_role("button", name="Set up authenticator").click()
    page.get_by_label("Verification code").fill("123456")
    page.get_by_role("button", name="Enable MFA").click()

    codes = page.get_by_role("list", name="Recovery codes")
    expect(codes.get_by_role("listitem")).to_have_count(10)
    continue_btn = page.get_by_role("button", name="Continue to MasterMinds")
    expect(continue_btn).to_be_disabled()
    page.get_by_label("I have saved my recovery codes").check()
    continue_btn.click()

    expect(page.get_by_role("link", name="Institutions", exact=True)).to_be_visible()


def test_sign_in_with_recovery_code(page: Page) -> None:
    api = FakeApi(mfa_enabled=True)
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}/admin")
    page.get_by_label("Email").fill("root@demo.example.com")
    page.get_by_label("Password").fill("Automation-Only-Password")
    page.get_by_role("button", name="Sign in").click()
    expect(page.get_by_label("Authenticator code")).to_be_visible()

    page.get_by_role("button", name="Lost your authenticator? Use a recovery code").click()
    page.get_by_label("Recovery code").fill("abcde-00003")
    page.get_by_role("button", name="Sign in").click()

    expect(page.get_by_role("link", name="Institutions", exact=True)).to_be_visible()
    assert api.logins[-1].get("recovery_code") == "abcde-00003"
    assert "totp_code" not in api.logins[-1]

"""US-53: sign-in with Google and Microsoft. The API is a test double at /api, and
the company's page is skipped: the answer comes back at once."""
from __future__ import annotations

import os
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_dashboards import COLLEGE, _me

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")


class Api:
    def __init__(self, page: Page, *, finish=None, role: str = "institution_admin", back: str = "code=c-1&state=s-1"):
        self.finish = finish or (200, {"access_token": "tok", "mfa_ticket": None})
        self.role, self.back, self.signed_in, self.sent = role, back, False, []
        self.settings = {"google": {"available": True, "domains": [], "tenant_id": None},
                         "microsoft": {"available": False, "domains": [], "tenant_id": None}}
        page.route(f"{API_ORIGIN}/**", self.handle)

    def handle(self, route) -> None:
        req = route.request
        path = urlparse(req.url).path.removeprefix("/api")
        if req.method in ("POST", "PUT"):
            self.sent.append((path, req.post_data_json))
        if path == "/public/sso":
            return route.fulfill(json={"providers": ["google", "microsoft"]})
        if path == "/auth/sso/start":
            return route.fulfill(json={"url": f"{BASE_URL}/login/sso?{self.back}", "ticket": "t-1"})
        if path in ("/auth/sso/finish", "/auth/sso/second-factor"):
            status, body = self.finish if path.endswith("finish") else (200, {"access_token": "tok", "mfa_ticket": None})
            self.signed_in = bool(body.get("access_token"))
            return route.fulfill(status=status, json=body)
        if path == "/auth/me":
            signed = self.signed_in or req.headers.get("authorization")
            return route.fulfill(json=_me([self.role])) if signed else route.fulfill(status=401, json={"detail": "No"})
        if path == "/institutions/7/profile":
            return route.fulfill(json=COLLEGE)
        if path == "/institutions/7/sso":
            return route.fulfill(json=self.settings)
        if path == "/institutions/7/sso/google":
            self.settings["google"]["domains"] = req.post_data_json["domains"]
            return route.fulfill(json=self.settings)
        route.fulfill(json=[])


def test_signs_in_and_returns_to_the_page(page: Page) -> None:
    api = Api(page)
    page.goto(f"{BASE_URL}/login?next=/admin/languages")
    expect(page.get_by_role("button", name="Sign in with Microsoft")).to_be_visible()
    assert_accessible(page, "sign-in with companies")
    page.get_by_role("button", name="Sign in with Google").click()
    expect(page).to_have_url(f"{BASE_URL}/admin/languages")
    assert api.sent[:2] == [("/auth/sso/start", {"provider": "google"}),
                            ("/auth/sso/finish", {"code": "c-1", "state": "s-1", "ticket": "t-1"})]
    assert page.evaluate("sessionStorage.getItem('mm_sso')") is None


def test_the_reason_is_shown_with_a_way_back(page: Page) -> None:
    Api(page, finish=(403, {"detail": "No account for this email. Ask your college admin."}))
    page.goto(f"{BASE_URL}/login")
    page.get_by_role("button", name="Sign in with Google").click()
    expect(page.get_by_text("No account for this email. Ask your college admin.")).to_be_visible()
    # The code does not stay in the address.
    expect(page).to_have_url(f"{BASE_URL}/login/sso")
    assert_accessible(page, "refused sign-in")
    page.get_by_role("link", name="Back to sign in").click()
    expect(page.get_by_role("button", name="Sign in with Google")).to_be_visible()


def test_cancelled_or_opened_directly(page: Page) -> None:
    api = Api(page, back="error=access_denied&state=s-1")
    page.goto(f"{BASE_URL}/login")
    page.get_by_role("button", name="Sign in with Google").click()
    expect(page.get_by_text("Signing in was not finished.")).to_be_visible()
    # A link with somebody else's code is not used.
    page.goto(f"{BASE_URL}/login/sso?code=evil&state=evil")
    expect(page.get_by_text("Signing in was not finished.")).to_be_visible()
    assert [path for path, _ in api.sent] == ["/auth/sso/start"]


def test_super_admin_gives_the_code(page: Page) -> None:
    api = Api(page, finish=(200, {"access_token": None, "mfa_ticket": "m-1"}))
    page.goto(f"{BASE_URL}/login")
    page.get_by_role("button", name="Sign in with Google").click()
    page.get_by_label("Authenticator code").fill("123456")
    page.get_by_role("button", name="Sign in").click()
    expect(page).to_have_url(f"{BASE_URL}/admin")
    assert ("/auth/sso/second-factor", {"ticket": "m-1", "totp_code": "123456"}) in api.sent


def test_college_admin_turns_it_on(page: Page) -> None:
    api = Api(page)
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.goto(f"{BASE_URL}/admin")
    page.get_by_role("link", name="Google and Microsoft sign-in").click()
    google, microsoft = page.get_by_test_id("sso-google"), page.get_by_test_id("sso-microsoft")
    expect(microsoft).to_contain_text("not set up on this server yet")
    expect(microsoft.get_by_role("button", name="Turn on")).to_be_disabled()
    google.get_by_label("Your college's Google domains").fill("abc.edu.in, cse.abc.edu.in")
    google.get_by_role("button", name="Turn on").click()
    expect(page.get_by_text("Signing in with Google is on")).to_be_visible()
    assert api.sent[-1] == ("/institutions/7/sso/google", {"domains": ["abc.edu.in", "cse.abc.edu.in"]})
    assert_accessible(page, "sign-in settings")
    google.get_by_role("button", name="Turn off").click()
    expect(page.get_by_text("Signing in with Google is off")).to_be_visible()
    assert api.sent[-1][1] == {"domains": []}


def test_settings_are_not_for_faculty(page: Page) -> None:
    Api(page, role="teacher")
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.goto(f"{BASE_URL}/admin/sign-in")
    expect(page.get_by_test_id("sso-google")).to_have_count(0)
    expect(page.get_by_role("link", name="Google and Microsoft sign-in")).to_have_count(0)

"""US-138: a college's own mail server. The API is a test double at /api."""
from __future__ import annotations

import os
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_dashboards import COLLEGE, _me

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
URL = "/institutions/7/email-settings"


class Api:
    def __init__(self, page: Page, role: str = "institution_admin", works: bool = True) -> None:
        self.role, self.works, self.sent = role, works, []
        self.state = {"saved": None, "in_use": False, "platform_sends": False, "can_save": True, "problem": None,
                      "problem_at": None, "college_name": "Alpha College", "ports": [587, 465, 2525]}
        page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
        page.route(f"{API_ORIGIN}/**", self.handle)

    def handle(self, route) -> None:
        path, method = urlparse(route.request.url).path.removeprefix("/api"), route.request.method
        if path == URL and method == "PUT":
            self.sent.append(route.request.post_data_json)
            saved = {k: v for k, v in self.sent[-1].items() if k != "password"}
            self.state |= {"saved": {**saved, "updated_at": "2027-01-01T08:00:00Z"}, "in_use": False}
        if path == f"{URL}/test":
            self.state |= {"in_use": self.works, "problem": None if self.works else "The password was refused."}
            return route.fulfill(json={**self.state, "ok": self.works, "sent_to": "admin@alpha.edu"})
        if path == URL and method == "DELETE":
            self.state |= {"saved": None, "in_use": False, "problem": None}
            return route.fulfill(status=204)
        answers = {"/auth/me": _me([self.role]), "/institutions/7/profile": COLLEGE, URL: self.state}
        if path in answers:
            return route.fulfill(json=answers[path])
        route.fulfill(status=404, json={"detail": f"Unexpected {path}"})


def _fill(page: Page) -> None:
    page.get_by_label("Email address").fill("exams@alpha.edu")
    page.get_by_label("Mail server (SMTP)").fill("smtp.alpha.edu")
    page.get_by_label("Port").select_option("465")
    page.get_by_label("User name").fill("exams@alpha.edu")
    page.get_by_label("Password").fill("app-password")


def test_save_test_and_remove(page: Page) -> None:
    api = Api(page)
    page.goto(f"{BASE_URL}/admin/email")
    expect(page.get_by_text("No emails are sent for your college.")).to_be_visible()
    expect(page.get_by_label("Sender name")).to_have_value("Alpha College")
    _fill(page)
    assert_accessible(page, "college email")
    page.get_by_role("button", name="Save and send a test email").click()
    expect(page.get_by_text("Test email sent to admin@alpha.edu.")).to_be_visible()
    expect(page.get_by_text("Emails are sent from exams@alpha.edu through your mail server.")).to_be_visible()
    assert api.sent == [{"sender_name": "Alpha College", "sender_email": "exams@alpha.edu", "host": "smtp.alpha.edu",
                         "port": 465, "username": "exams@alpha.edu", "password": "app-password"}]
    expect(page.get_by_label("Password")).to_have_value("")

    page.get_by_role("button", name="Remove mail server").click()
    page.get_by_role("dialog").get_by_role("button", name="Remove mail server").click()
    expect(page.get_by_text("No emails are sent for your college.")).to_be_visible()
    expect(page.get_by_label("Mail server (SMTP)")).to_have_value("")


def test_a_failed_test_says_why(page: Page) -> None:
    Api(page, works=False)
    page.set_viewport_size({"width": 360, "height": 740})
    page.goto(f"{BASE_URL}/admin/email")
    _fill(page)
    page.get_by_role("button", name="Save and send a test email").click()
    expect(page.get_by_text("Your mail server is not in use. The password was refused.")).to_be_visible()
    expect(page.get_by_label("Mail server (SMTP)")).to_have_value("smtp.alpha.edu")
    assert page.evaluate("document.documentElement.scrollWidth") <= 360


def test_only_for_the_college_admin(page: Page) -> None:
    Api(page, role="teacher")
    page.goto(f"{BASE_URL}/admin/email")
    expect(page.get_by_role("link", name="College email")).to_have_count(0)
    expect(page.get_by_label("Password")).to_have_count(0)

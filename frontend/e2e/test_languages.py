"""Owner decision 2026-12-22: the College Admin turns languages on; each user picks
one of them; Urdu lays the page out right to left. Translations come later, so
text stays English. The API is a test double at /api."""
from __future__ import annotations

import os
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_dashboards import PROFILE, STUDENT_EXAMS, _me
from test_platform_users import COLLEGE

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
INST = 7


class FakeApi:
    def __init__(self, me: dict, enabled: list[str], default: str) -> None:
        self.me = me
        self.college = {**COLLEGE, "id": INST, "enabled_languages": enabled, "default_language": default}
        self.puts: list[tuple[str, dict]] = []

    def handle(self, route) -> None:
        req = route.request
        path = urlparse(req.url).path.removeprefix("/api")
        if path == "/auth/me":
            return route.fulfill(json=self.me)
        if path == f"/institutions/{INST}/profile":
            return route.fulfill(json=self.college)
        if path == f"/institutions/{INST}/languages" and req.method == "PUT":
            body = req.post_data_json
            self.puts.append((path, body))
            self.college = {**self.college, "enabled_languages": body["enabled_languages"],
                            "default_language": body["default_language"]}
            return route.fulfill(json=self.college)
        if path == "/auth/me/language" and req.method == "PUT":
            self.puts.append((path, req.post_data_json))
            self.me = {**self.me, "language": req.post_data_json["language"]}
            return route.fulfill(json=self.me)
        if path == "/student/exams":
            return route.fulfill(json=STUDENT_EXAMS)
        if path == "/student/profile":
            return route.fulfill(json=PROFILE)
        if req.method == "GET" and path.startswith(f"/institutions/{INST}/"):
            return route.fulfill(json={})
        route.fulfill(status=404, json={"detail": f"Unexpected {req.method} {path}"})


def _open(page: Page, api: FakeApi, path: str) -> None:
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}{path}")


def test_admin_turns_languages_on(page: Page) -> None:
    api = FakeApi({**_me(["institution_admin"]), "language": None}, ["en"], "en")
    _open(page, api, "/admin/languages")
    expect(page.get_by_role("heading", name="Languages")).to_be_visible()
    page.get_by_label("हिन्दी").check()
    page.get_by_label("اردو").check()
    page.get_by_label("Default language").select_option("hi")
    page.get_by_role("button", name="Save languages").click()
    expect(page.get_by_text("Languages saved.")).to_be_visible()
    assert api.puts == [(f"/institutions/{INST}/languages",
                         {"enabled_languages": ["en", "hi", "ur"], "default_language": "hi"})]
    # Hindi is now the default, so the page switches; text without a translation stays English.
    expect(page.locator("html")).to_have_attribute("lang", "hi")
    expect(page.get_by_role("heading", name="Languages")).to_be_visible()
    assert_accessible(page, "college languages")


def test_student_sees_own_language_and_switches(page: Page) -> None:
    api = FakeApi({**_me(["student"]), "language": "ur"}, ["en", "ur"], "en")
    _open(page, api, "/student")
    expect(page.get_by_role("heading", name="Live and upcoming exams")).to_be_visible()
    html = page.locator("html")
    expect(html).to_have_attribute("lang", "ur")
    expect(html).to_have_attribute("dir", "rtl")
    picker = page.get_by_label("Language")
    expect(picker).to_have_value("ur")
    picker.select_option("en")
    expect(html).to_have_attribute("dir", "ltr")
    expect(html).to_have_attribute("lang", "en")
    page.wait_for_timeout(200)
    assert ("/auth/me/language", {"language": "en"}) in api.puts


def test_language_not_turned_on_falls_back_to_college_default(page: Page) -> None:
    api = FakeApi({**_me(["student"]), "language": "es"}, ["en", "hi"], "hi")
    _open(page, api, "/student")
    expect(page.get_by_role("heading", name="Live and upcoming exams")).to_be_visible()
    expect(page.locator("html")).to_have_attribute("lang", "hi")
    expect(page.get_by_label("Language")).to_have_value("hi")


def test_staff_screens_follow_the_language(page: Page) -> None:
    api = FakeApi({**_me(["institution_admin"]), "language": "ur"}, ["en", "ur"], "en")
    _open(page, api, "/admin/languages")
    html = page.locator("html")
    expect(html).to_have_attribute("dir", "rtl")
    # No Urdu text yet, so the staff screens fall back to English.
    expect(page.get_by_role("link", name="Languages")).to_be_visible()
    expect(page.get_by_role("heading", name="Languages")).to_be_visible()
    page.get_by_label("Language", exact=True).select_option("en")
    expect(html).to_have_attribute("dir", "ltr")
    expect(page.get_by_role("button", name="Save languages")).to_be_visible()
    assert_accessible(page, "staff screen after a language switch")

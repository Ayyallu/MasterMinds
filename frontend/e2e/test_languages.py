"""Owner decision 2026-12-22: the College Admin turns languages on; each user picks
one of them; Urdu lays the page out right to left. Hindi, Urdu and Spanish text
comes from messages/{hi,ur,es}.ts. The API is a test double at /api."""
from __future__ import annotations

import os
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_dashboards import COLLEGE_DASH, PROFILE, STUDENT_EXAMS, _me
from test_platform_users import COLLEGE

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
INST = 7


class FakeApi:
    def __init__(self, me: dict, enabled: list[str], default: str) -> None:
        self.me = me
        self.college = {**COLLEGE, "id": INST, "enabled_languages": enabled, "default_language": default}
        self.puts: list[tuple[str, dict]] = []
        self.dashboard: dict | None = None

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
        if path == f"/institutions/{INST}/dashboard" and self.dashboard is not None:
            return route.fulfill(json=self.dashboard)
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
    # Hindi is the new default, so the confirmation already shows in Hindi.
    expect(page.get_by_text("भाषाएँ सहेजी गईं।")).to_be_visible()
    assert api.puts == [(f"/institutions/{INST}/languages",
                         {"enabled_languages": ["en", "hi", "ur"], "default_language": "hi"})]
    # Hindi is now the default, so the page switches to Hindi.
    expect(page.locator("html")).to_have_attribute("lang", "hi")
    expect(page.get_by_role("heading", name="भाषाएँ")).to_be_visible()
    assert_accessible(page, "college languages")


def test_student_sees_own_language_and_switches(page: Page) -> None:
    api = FakeApi({**_me(["student"]), "language": "ur"}, ["en", "ur"], "en")
    _open(page, api, "/student")
    expect(page.get_by_role("heading", name="جاری اور آنے والے امتحانات")).to_be_visible()
    html = page.locator("html")
    expect(html).to_have_attribute("lang", "ur")
    expect(html).to_have_attribute("dir", "rtl")
    picker = page.get_by_label("زبان")
    expect(picker).to_have_value("ur")
    picker.select_option("en")
    expect(html).to_have_attribute("dir", "ltr")
    expect(html).to_have_attribute("lang", "en")
    expect(page.get_by_role("heading", name="Live and upcoming exams")).to_be_visible()
    page.wait_for_timeout(200)
    assert ("/auth/me/language", {"language": "en"}) in api.puts


def test_language_not_turned_on_falls_back_to_college_default(page: Page) -> None:
    api = FakeApi({**_me(["student"]), "language": "es"}, ["en", "hi"], "hi")
    _open(page, api, "/student")
    expect(page.get_by_role("heading", name="चल रही और आगामी परीक्षाएँ")).to_be_visible()
    expect(page.locator("html")).to_have_attribute("lang", "hi")
    expect(page.get_by_label("भाषा")).to_have_value("hi")


def test_staff_screens_follow_the_language(page: Page) -> None:
    api = FakeApi({**_me(["institution_admin"]), "language": "ur"}, ["en", "ur"], "en")
    _open(page, api, "/admin/languages")
    html = page.locator("html")
    expect(html).to_have_attribute("dir", "rtl")
    expect(page.get_by_role("link", name="زبانیں")).to_be_visible()
    expect(page.get_by_role("heading", name="زبانیں")).to_be_visible()
    assert_accessible(page, "staff screen in Urdu")
    page.get_by_label("زبان", exact=True).select_option("en")
    expect(html).to_have_attribute("dir", "ltr")
    expect(page.get_by_role("button", name="Save languages")).to_be_visible()
    assert_accessible(page, "staff screen after a language switch")


def test_spanish_student_screen(page: Page) -> None:
    api = FakeApi({**_me(["student"]), "language": "es"}, ["en", "es"], "en")
    _open(page, api, "/student")
    expect(page.locator("html")).to_have_attribute("lang", "es")
    expect(page.get_by_role("heading", name="Exámenes en curso y próximos")).to_be_visible()
    expect(page.get_by_role("button", name="Cerrar sesión")).to_be_visible()
    assert_accessible(page, "student dashboard in Spanish")


def _faculty_dashboard(page: Page, language: str, jobs: int, questions: int) -> None:
    api = FakeApi({**_me(["teacher"]), "language": language}, ["en", language], "en")
    usage = {**COLLEGE_DASH["ai_usage"], "jobs": jobs, "questions": questions}
    api.dashboard = {**COLLEGE_DASH, "role": "faculty", "ai_usage": usage}
    _open(page, api, "/admin")


def test_plural_forms_follow_the_language(page: Page) -> None:
    _faculty_dashboard(page, "es", 1, 45)
    expect(page.get_by_text("1 trabajo, 45 preguntas generadas para tus cursos")).to_be_visible()
    page.get_by_label("Idioma", exact=True).select_option("en")
    expect(page.get_by_text("1 job, 45 questions generated for your courses")).to_be_visible()


def test_urdu_plural_forms(page: Page) -> None:
    _faculty_dashboard(page, "ur", 2, 1)
    expect(page.get_by_text("آپ کے کورسز کے لیے 2 کام، 1 سوال بنائے گئے")).to_be_visible()

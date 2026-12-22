"""US-49: a person in two colleges lands in the last one used, sees only its
data and their role there, and switches with the header college switcher.
The API is a test double at /api."""
from __future__ import annotations

import json
import os
import re
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_platform_users import COLLEGE

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
ABC, XYZ = 7, 8
NAMES = {ABC: ("ABC Engineering", "ABCE"), XYZ: ("XYZ Arts College", "XYZA")}


class FakeApi:
    def __init__(self, last: int | None, roles_by: dict[int, list[str]]) -> None:
        self.last = last
        self.roles_by = roles_by
        self.gets: list[str] = []
        self.puts: list[dict] = []

    def me(self) -> dict:
        all_roles = sorted({r for rs in self.roles_by.values() for r in rs})
        return {"id": 40, "full_name": "Meena Rao", "email": "meena@demo.example.com", "is_super_admin": False,
                "roles": all_roles, "institution_ids": sorted(self.roles_by), "hod_department_ids": [],
                "roles_by_institution": {str(k): v for k, v in self.roles_by.items()},
                "hod_by_institution": {}, "platform_roles": [], "last_institution_id": self.last,
                "mfa_enabled": False, "mfa_setup_required": False,
                "colleges": [{"id": i, "name": NAMES[i][0], "code": NAMES[i][1]} for i in sorted(self.roles_by)]}

    def handle(self, route) -> None:
        req = route.request
        path = urlparse(req.url).path.removeprefix("/api")
        if path == "/auth/me":
            return route.fulfill(json=self.me())
        if path == "/auth/me/college" and req.method == "PUT":
            body = json.loads(req.post_data)
            self.puts.append(body)
            self.last = body["institution_id"]
            return route.fulfill(json=self.me())
        m = re.fullmatch(r"/institutions/(\d+)/profile", path)
        if m:
            iid = int(m.group(1))
            return route.fulfill(json={**COLLEGE, "id": iid, "name": NAMES[iid][0], "code": NAMES[iid][1]})
        if req.method == "GET" and path.startswith("/institutions/"):
            self.gets.append(path)
            return route.fulfill(json=[])
        if path == "/student/exams":
            return route.fulfill(json=[
                {"id": 1, "title": "ABC Quiz", "institution_id": ABC, "institution_name": "ABC Engineering", "status": "live", "can_start": True,
                 "attempts": [], "duration_minutes": 30, "attempt_limit": 1, "start_at": None, "end_at": None,
                 "timezone": "UTC", "results_published": False},
                {"id": 2, "title": "XYZ Quiz", "institution_id": XYZ, "institution_name": "XYZ Arts College", "status": "live", "can_start": True,
                 "attempts": [], "duration_minutes": 30, "attempt_limit": 1, "start_at": None, "end_at": None,
                 "timezone": "UTC", "results_published": False},
            ])
        route.fulfill(status=404, json={"detail": f"Unexpected {req.method} {path}"})


def _open(page: Page, api: FakeApi, path: str) -> None:
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}{path}")


def test_lands_in_last_college_and_shows_only_its_data(page: Page) -> None:
    api = FakeApi(last=XYZ, roles_by={ABC: ["institution_admin"], XYZ: ["teacher"]})
    _open(page, api, "/admin/exams")
    switcher = page.get_by_role("combobox", name="Switch college")
    expect(switcher).to_have_value(str(XYZ))
    expect(switcher.locator("option")).to_have_text(["ABC Engineering (ABCE)", "XYZ Arts College (XYZA)"])
    expect(page.locator(".topbar-inst")).to_contain_text("XYZ Arts College")
    # Faculty in XYZ: no College Admin menu, even though they are admin in ABC.
    expect(page.get_by_role("link", name="Courses")).to_be_visible()
    expect(page.get_by_role("link", name="People", exact=True)).to_have_count(0)
    page.wait_for_load_state("networkidle")
    assert api.gets and all(p.startswith(f"/institutions/{XYZ}/") for p in api.gets), api.gets
    assert_accessible(page, "college switcher")


def test_switching_college_reopens_the_app_there(page: Page) -> None:
    api = FakeApi(last=XYZ, roles_by={ABC: ["institution_admin"], XYZ: ["teacher"]})
    _open(page, api, "/admin/exams")
    switcher = page.get_by_role("combobox", name="Switch college")
    expect(switcher).to_have_value(str(XYZ))
    # Let the first college's page finish loading before recording requests.
    page.wait_for_load_state("networkidle")
    api.gets.clear()
    switcher.select_option(str(ABC))
    page.wait_for_url(f"{BASE_URL}/admin")
    expect(page.get_by_role("combobox", name="Switch college")).to_have_value(str(ABC))
    expect(page.locator(".topbar-inst")).to_contain_text("ABC Engineering")
    expect(page.get_by_role("link", name="People", exact=True)).to_be_visible()
    assert api.puts == [{"institution_id": ABC}]
    page.wait_for_load_state("networkidle")
    assert all(p.startswith(f"/institutions/{ABC}/") for p in api.gets), api.gets


def test_single_college_has_no_switcher(page: Page) -> None:
    api = FakeApi(last=None, roles_by={ABC: ["institution_admin"]})
    _open(page, api, "/admin/exams")
    expect(page.locator(".topbar-inst")).to_contain_text("ABC Engineering")
    expect(page.get_by_role("combobox", name="Switch college")).to_have_count(0)


def test_student_in_two_colleges_sees_only_the_chosen_college_exams(page: Page) -> None:
    api = FakeApi(last=ABC, roles_by={ABC: ["student"], XYZ: ["student"]})
    _open(page, api, "/student")
    expect(page.get_by_text("ABC Quiz")).to_be_visible()
    expect(page.get_by_text("XYZ Quiz")).to_have_count(0)
    page.get_by_role("combobox", name="Switch college").select_option(str(XYZ))
    page.wait_for_url(f"{BASE_URL}/student")
    expect(page.get_by_text("XYZ Quiz")).to_be_visible()
    expect(page.get_by_text("ABC Quiz")).to_have_count(0)
    assert_accessible(page, "student college switcher")

"""US-28: College Admin creates programmes under a department. API is a test double at /api."""
from __future__ import annotations

import json
import os
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
INST = 91


class FakeApi:
    def __init__(self) -> None:
        self.programmes = [
            {"id": 1, "department_id": None, "department_name": None, "name": "Unassigned programme", "code": "_LEGACY",
             "level": "legacy", "semesters": 8, "semester_list": list(range(1, 9)), "regulation": None,
             "is_legacy": True, "batch_count": 2, "course_count": 0, "student_count": 40},
        ]
        self.posts: list[dict] = []

    def handle(self, route) -> None:
        req = route.request
        path = urlparse(req.url).path.removeprefix("/api")
        if path == "/auth/me":
            return route.fulfill(json={"id": 5, "full_name": "Asha Admin", "email": "asha@demo.example.com",
                                       "is_super_admin": False, "roles": ["institution_admin"], "institution_ids": [INST],
                                       "mfa_enabled": False, "mfa_setup_required": False})
        if path == f"/institutions/{INST}/departments":
            return route.fulfill(json=[{"id": 7, "name": "Computer Science", "code": "CSE"}])
        if path == f"/institutions/{INST}/programmes":
            if req.method == "POST":
                body = json.loads(req.post_data or "{}")
                self.posts.append(body)
                if body["code"].upper() == "BTCSE" and any(p["code"] == "BTCSE" for p in self.programmes):
                    return route.fulfill(status=409, json={"detail": "A programme with this code already exists"})
                row = {**body, "id": 2, "code": body["code"].upper(), "department_name": "Computer Science",
                       "semester_list": list(range(1, body["semesters"] + 1)), "is_legacy": False,
                       "batch_count": 0, "course_count": 0, "student_count": 0}
                self.programmes.insert(0, row)
                return route.fulfill(status=201, json=row)
            return route.fulfill(json=self.programmes)
        route.fulfill(status=404, json={"detail": f"Unexpected {path}"})


def test_admin_creates_programme_and_duplicate_is_refused(page: Page) -> None:
    api = FakeApi()
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}/admin/academic")
    page.get_by_role("tab", name="Programmes").click()

    # Migrated placeholder is listed but cannot be edited or deleted.
    legacy = page.get_by_role("row").filter(has_text="Unassigned programme")
    expect(legacy).to_contain_text("Holds migrated data")
    expect(page.get_by_role("button", name="Edit programme Unassigned programme")).to_have_count(0)

    form = page.locator("form").filter(has=page.get_by_label("Semesters (1-12)")).first
    form.get_by_label("Department").select_option("7")
    form.get_by_label("Name").fill("B.Tech Computer Science")
    form.get_by_label("Code").fill("btcse")
    form.get_by_label("Level").select_option("ug")
    form.get_by_label("Semesters (1-12)").fill("8")
    form.get_by_label("Regulation (optional)").fill("R2023")
    form.get_by_role("button", name="Create").click()

    row = page.get_by_role("row").filter(has_text="B.Tech Computer Science")
    expect(row).to_contain_text("BTCSE")
    expect(row).to_contain_text("Computer Science")
    expect(row).to_contain_text("1–8")
    assert api.posts[0] == {"department_id": 7, "name": "B.Tech Computer Science", "code": "btcse",
                            "level": "ug", "semesters": 8, "regulation": "R2023"}

    form.get_by_label("Department").select_option("7")
    form.get_by_label("Name").fill("Another")
    form.get_by_label("Code").fill("BTCSE")
    form.get_by_role("button", name="Create").click()
    expect(page.get_by_text("A programme with this code already exists")).to_be_visible()

"""US-31: admin offers courses to sections; faculty see only their own offerings. API is a test double at /api."""
from __future__ import annotations

import json
import os
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
INST = 94


def _me(roles):
    return {"id": 5 if "institution_admin" in roles else 7, "full_name": "User", "email": "u@demo.example.com",
            "is_super_admin": False, "roles": roles, "institution_ids": [INST], "mfa_enabled": False,
            "mfa_setup_required": False}


BATCHES = [{"id": 1, "programme_id": 1, "programme_name": "B.Tech CSE", "programme_code": "BTCSE", "programme_semesters": 8,
            "is_legacy": False, "name": "2023-27", "start_year": 2023, "end_year": 2027, "current_semester": 5,
            "student_count": 6, "sections": [{"id": 11, "name": "A", "student_count": 3}, {"id": 12, "name": "B", "student_count": 3},
                                             {"id": 13, "name": "C", "student_count": 0}]}]


class FakeApi:
    def __init__(self, roles) -> None:
        self.roles = roles
        self.offerings: list[dict] = []
        self.posts: list[tuple[str, dict]] = []
        self.registered: list[dict] = []

    def _off(self, body):
        labels = {11: "BTCSE 2023-27 A", 12: "BTCSE 2023-27 B"}
        return {"id": 50, "name": "CS301 Operating Systems (Odd 2026)", "course_id": 1, "course_code": "CS301",
                "course_name": "Operating Systems", "course_type": "theory", "term_id": 3, "term_name": "Odd 2026 2026-27",
                "registration_mode": body["registration_mode"], "is_legacy": False,
                "sections": [{"id": s, "name": labels[s][-1], "batch": "2023-27", "label": labels[s]} for s in body["section_ids"]],
                "faculty": [{"id": 7, "full_name": "Dr. Rao"}] if 7 in body["faculty_user_ids"] else [],
                "registered_count": 6 if body["registration_mode"] == "section" else 0, "exam_count": 0}

    def handle(self, route) -> None:
        req = route.request
        path = urlparse(req.url).path.removeprefix("/api")
        b = f"/institutions/{INST}"
        body = json.loads(req.post_data or "{}") if req.method in ("POST", "PUT") else {}
        if req.method == "POST":
            self.posts.append((path, body))
        if path == "/auth/me":
            return route.fulfill(json=_me(self.roles))
        if path == f"{b}/courses":
            return route.fulfill(json=[{"id": 1, "code": "CS301", "name": "Operating Systems"}, {"id": 2, "code": "CS351", "name": "Machine Learning"}])
        if path == f"{b}/terms":
            return route.fulfill(json=[{"id": 3, "name": "Odd 2026"}])
        if path == f"{b}/batches":
            return route.fulfill(json=BATCHES)
        if path == f"{b}/members":
            return route.fulfill(json=[{"user_id": 7, "full_name": "Dr. Rao", "roles": ["teacher"], "status": "active"},
                                       {"user_id": 8, "full_name": "Dr. Iyer", "roles": ["teacher"], "status": "active"},
                                       {"user_id": 20, "full_name": "Student", "roles": ["student"], "status": "active"}])
        if path == f"{b}/offerings" and req.method == "POST":
            off = self._off(body)
            self.offerings.append(off)
            self.registered = [{"student_user_id": 100 + i, "roll_number": f"23CS00{i}", "full_name": f"Student {i}",
                                "section": "A" if i < 4 else "B"} for i in range(1, 7)]
            return route.fulfill(status=201, json=off)
        if path == f"{b}/offerings":
            return route.fulfill(json=self.offerings)
        if path == f"{b}/offerings/50":
            return route.fulfill(json={**self.offerings[0], "students": self.registered})
        route.fulfill(status=404, json={"detail": f"Unexpected {path}"})


def _open(page: Page, api: FakeApi) -> None:
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}/admin/courses")


def test_admin_offers_core_course_to_two_sections(page: Page) -> None:
    api = FakeApi(["institution_admin"])
    _open(page, api)
    expect(page.get_by_role("link", name="Courses")).to_be_visible()
    page.get_by_label("Offering course").select_option("1")
    page.get_by_label("Offering term").select_option("3")
    page.get_by_label("BTCSE 2023-27 A").check()
    page.get_by_label("BTCSE 2023-27 B").check()
    page.get_by_label("Dr. Rao").check()
    expect(page.get_by_label("Student", exact=True)).to_have_count(0)  # students are not offered as faculty
    page.get_by_role("button", name="Create offering").click()
    expect(page.get_by_text("CS301 offered; 6 student(s) registered.")).to_be_visible()
    assert api.posts[-1][1] == {"course_id": 1, "term_id": 3, "name": None, "registration_mode": "section",
                                "section_ids": [11, 12], "faculty_user_ids": [7]}
    row = page.get_by_role("row").filter(has_text="CS301 Operating Systems").first
    expect(row).to_contain_text("Dr. Rao")
    expect(row).to_contain_text("BTCSE 2023-27 A, BTCSE 2023-27 B")
    expect(page.get_by_text("Registered students (6)")).to_be_visible()


def test_faculty_see_their_offerings_without_admin_controls(page: Page) -> None:
    api = FakeApi(["teacher"])
    api.offerings = [api._off({"registration_mode": "section", "section_ids": [11], "faculty_user_ids": [7]})]
    api.registered = [{"student_user_id": 101, "roll_number": "23CS001", "full_name": "Student 1", "section": "A"}]
    _open(page, api)
    expect(page.get_by_role("button", name="Create offering")).to_have_count(0)
    page.get_by_role("button", name="Open CS301").click()
    expect(page.get_by_text("Registered students (1)")).to_be_visible()
    expect(page.get_by_role("button", name="Drop 23CS001")).to_have_count(0)
    expect(page.get_by_role("button", name="Delete offering")).to_have_count(0)

"""US-30: batches with sections, student CSV import and promotion. API is a test double at /api."""
from __future__ import annotations

import json
import os
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
INST = 93
ME = {"id": 5, "full_name": "Asha Admin", "email": "asha@demo.example.com", "is_super_admin": False,
      "roles": ["institution_admin"], "institution_ids": [INST], "mfa_enabled": False, "mfa_setup_required": False}
PROG = {"id": 1, "name": "B.Tech CSE", "code": "BTCSE", "semesters": 8, "is_legacy": False}


class FakeApi:
    def __init__(self) -> None:
        self.batches: list[dict] = []
        self.posts: list[tuple[str, dict]] = []
        self.puts: list[dict] = []

    def handle(self, route) -> None:
        req = route.request
        path = urlparse(req.url).path.removeprefix("/api")
        b = f"/institutions/{INST}"
        body = json.loads(req.post_data or "{}") if req.method in ("POST", "PUT") else {}
        if req.method == "POST":
            self.posts.append((path, body))
        if path == "/auth/me":
            return route.fulfill(json=ME)
        if path == f"{b}/programmes":
            return route.fulfill(json=[PROG])
        if path == f"{b}/batches" and req.method == "POST":
            row = {"id": 10, "programme_id": 1, "programme_name": "B.Tech CSE", "programme_code": "BTCSE",
                   "programme_semesters": 8, "is_legacy": False, "name": body["name"], "start_year": body["start_year"],
                   "end_year": body["end_year"], "current_semester": body["current_semester"], "student_count": 0,
                   "sections": [{"id": 20 + i, "name": n, "student_count": 0} for i, n in enumerate(body["sections"])]}
            self.batches.append(row)
            return route.fulfill(status=201, json=row)
        if path == f"{b}/batches":
            return route.fulfill(json=self.batches)
        if path == f"{b}/batches/10/promote":
            assert body == {"from_semester": self.batches[0]["current_semester"]}
            frm = self.batches[0]["current_semester"]
            self.batches[0]["current_semester"] = frm + 1
            return route.fulfill(json={"batch_id": 10, "from_semester": frm, "to_semester": frm + 1, "promoted": 2, "not_moved": 0})
        if path == f"{b}/students/options":
            return route.fulfill(json={"programmes": [{"id": 1, "code": "BTCSE", "name": "B.Tech CSE", "semesters": 8,
                "batches": [{"id": 10, "name": "2023-27", "current_semester": 4,
                             "sections": [{"id": 20, "name": "A"}, {"id": 21, "name": "B"}]}]}]})
        if path == f"{b}/students" and req.method == "POST":
            return route.fulfill(status=201, json={"user_id": 2, "full_name": body["full_name"], "roll_number": body["roll_number"],
                                                   "institution_code": "DEMO", "email_sent": False, "token": "tok123",
                                                   "expires_at": "2027-01-01T00:00:00Z"})
        if path == f"{b}/students/1" and req.method == "PUT":
            self.puts.append(body)
            return route.fulfill(json={"user_id": 1, "stale_registrations": 1, "offerings_not_registered": 0})
        if path == f"{b}/students":
            items = [{"user_id": 1, "roll_number": "23CS001", "full_name": "Asha Rao", "email": None, "status": "active", "programme_id": 1,
                      "programme_code": "BTCSE", "programme_name": "B.Tech CSE", "batch_id": 10, "batch": "2023-27",
                      "section_id": 20, "section": "A", "current_semester": 4}]
            return route.fulfill(json={"items": items, "total": 1, "page": 1, "page_size": 50})
        if path == f"{b}/students/import":
            res = {"import_id": 3, "status": "committed" if body["commit"] else "validated", "committed": body["commit"],
                   "total_rows": 2, "valid_rows": 1, "error_rows": 1, "created": 1, "updated": 0,
                   "errors": [{"row": 2, "message": "Section D not found in batch 2023-27"}]}
            return route.fulfill(json=res)
        route.fulfill(status=404, json={"detail": f"Unexpected {path}"})


def _open(page: Page, api: FakeApi, url: str) -> None:
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(url)


def test_create_batch_with_sections_and_promote(page: Page) -> None:
    api = FakeApi()
    _open(page, api, f"{BASE_URL}/admin/academic")
    page.get_by_role("tab", name="Batches & sections").click()
    expect(page.get_by_text("No batches yet")).to_be_visible()
    page.get_by_label("Batch programme").select_option("1")
    page.get_by_label("Batch name").fill("2023-27")
    page.get_by_label("Start year").fill("2023")
    page.get_by_label("End year").fill("2027")
    page.get_by_label("Current semester").select_option("4")
    page.get_by_label("Sections", exact=True).fill("A, B, C")
    page.get_by_role("button", name="Create batch").click()
    row = page.get_by_role("row").filter(has_text="2023-27")
    for s in ("A · 0", "B · 0", "C · 0"):
        expect(row).to_contain_text(s)
    expect(row).to_contain_text("4 of 8")
    assert api.posts[-1][1] == {"programme_id": 1, "name": "2023-27", "start_year": 2023, "end_year": 2027,
                                "current_semester": 4, "sections": ["A", "B", "C"]}

    page.get_by_role("button", name="Promote 2023-27").click()
    expect(page.get_by_text("from semester 4 to semester 5")).to_be_visible()
    page.get_by_role("button", name="Promote", exact=True).click()
    expect(page.get_by_text("2023-27 is now in semester 5. 2 student(s) moved.")).to_be_visible()
    expect(row).to_contain_text("5 of 8")


def test_student_import_reports_errors_and_imports_valid_rows(page: Page) -> None:
    api = FakeApi()
    _open(page, api, f"{BASE_URL}/admin/people")
    page.get_by_role("tab", name="Student records").click()
    expect(page.get_by_role("row").filter(has_text="23CS001")).to_contain_text("2023-27")
    page.get_by_label("Student CSV").fill(
        "roll_number,full_name,programme_code,batch,section\n23CS002,Bala,BTCSE,2023-27,A\n23CS003,Dev,BTCSE,2023-27,D\n")
    page.get_by_role("button", name="Check file").click()
    expect(page.get_by_text("Section D not found in batch 2023-27")).to_be_visible()
    page.get_by_role("button", name="Import 1 valid row(s)").click()
    expect(page.get_by_text("Import #3 saved.")).to_be_visible()
    assert [b["commit"] for p, b in api.posts if p.endswith("/students/import")] == [False, True]


def test_add_and_edit_one_student(page: Page) -> None:
    api = FakeApi()
    _open(page, api, f"{BASE_URL}/admin/people")
    page.get_by_role("tab", name="Student records").click()
    page.get_by_role("button", name="Add student").click()
    page.get_by_label("Full name").fill("Bala K")
    page.get_by_label("Roll number").fill("23CS002")
    page.get_by_label("Programme").select_option("1")
    page.get_by_label("Batch", exact=True).select_option("10")
    page.get_by_label("Section", exact=True).select_option("21")
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_role("dialog")).to_contain_text("Student added")
    expect(page.get_by_label("One-time link")).to_have_value(f"{BASE_URL}/reset-password?token=tok123")
    assert api.posts[-1][1] == {"full_name": "Bala K", "roll_number": "23CS002", "email": None, "programme_id": 1,
                                "batch_id": 10, "section_id": 21, "current_semester": None}
    page.get_by_role("button", name="Done").click()

    page.get_by_role("button", name="Edit Asha Rao").click()
    expect(page.get_by_label("Section", exact=True)).to_have_value("20")
    page.get_by_label("Section", exact=True).select_option("21")
    page.get_by_label("Semester", exact=True).select_option("5")
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_text("Still registered in 1 course offering(s) of their old section.")).to_be_visible()
    assert api.puts[-1]["section_id"] == 21 and api.puts[-1]["current_semester"] == 5

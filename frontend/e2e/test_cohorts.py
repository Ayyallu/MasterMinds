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


class ExtraTimeApi(FakeApi):
    """US-17 (gap #7): accommodations for student 1 plus the exam list."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[dict] = []
        self.deleted: list[int] = []

    def handle(self, route) -> None:
        req = route.request
        url = urlparse(req.url)
        path = url.path.removeprefix("/api")
        b = f"/institutions/{INST}"
        if path == f"{b}/exams":
            return route.fulfill(json=[{"id": 7, "title": "OS CIA-1", "status": "scheduled"},
                                       {"id": 8, "title": "Old quiz", "status": "cancelled"}])
        if path == f"{b}/accommodations" and req.method == "PUT":
            body = json.loads(req.post_data or "{}")
            if body["extra_percent"] > 200:
                return route.fulfill(status=422, json={"detail": "Enter extra time between 1 and 200 percent"})
            self.puts.append(body)
            self.rows = [r for r in self.rows if r["exam_id"] != body["exam_id"]]
            row = {"id": len(self.puts), "student_user_id": 1, "exam_id": body["exam_id"],
                   "exam_title": "OS CIA-1" if body["exam_id"] == 7 else None,
                   "duration_minutes": 60 if body["exam_id"] == 7 else None, "extra_percent": body["extra_percent"]}
            self.rows.append(row)
            return route.fulfill(json=row)
        if path == f"{b}/accommodations":
            return route.fulfill(json=self.rows)
        if path.startswith(f"{b}/accommodations/") and req.method == "DELETE":
            rid = int(path.rsplit("/", 1)[1])
            self.deleted.append(rid)
            self.rows = [r for r in self.rows if r["id"] != rid]
            return route.fulfill(status=204, body="")
        return super().handle(route)


def test_admin_gives_a_student_extra_time(page: Page) -> None:
    api = ExtraTimeApi()
    _open(page, api, f"{BASE_URL}/admin/people")
    page.get_by_role("tab", name="Student records").click()
    page.get_by_role("button", name="Extra time for Asha Rao").click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("No extra time.")
    # Cancelled exams are not offered.
    expect(dialog.get_by_label("Exam", exact=True).locator("option")).to_have_text(["All exams", "OS CIA-1"])

    dialog.get_by_label("Extra time (%)").fill("0")
    dialog.get_by_role("button", name="Save extra time").click()
    expect(dialog.get_by_text("Enter extra time between 1 and 200 percent")).to_be_visible()
    assert api.puts == []

    dialog.get_by_label("Extra time (%)").fill("25")
    dialog.get_by_role("button", name="Save extra time").click()
    expect(dialog.get_by_role("row").filter(has_text="All exams")).to_contain_text("+25%")
    dialog.get_by_label("Exam", exact=True).select_option("7")
    dialog.get_by_label("Extra time (%)").fill("50")
    dialog.get_by_role("button", name="Save extra time").click()
    expect(dialog.get_by_role("row").filter(has_text="OS CIA-1")).to_contain_text("+50% (30 min)")
    assert api.puts == [{"student_user_id": 1, "exam_id": None, "extra_percent": 25},
                        {"student_user_id": 1, "exam_id": 7, "extra_percent": 50}]

    dialog.get_by_role("button", name="Remove extra time for All exams").click()
    expect(dialog.get_by_role("row").filter(has_text="All exams")).to_have_count(0)
    assert api.deleted == [1]


def test_college_admin_resets_a_student_password(page: Page) -> None:
    class ResetApi(FakeApi):
        def handle(self, route) -> None:
            path = urlparse(route.request.url).path.removeprefix("/api")
            if path == f"/institutions/{INST}/students/1/reset-password":
                body = json.loads(route.request.post_data or "{}")
                self.posts.append((path, body))
                if len(self.posts) == 1:
                    return route.fulfill(status=409, json={"detail": "This student is writing an exam. Try again after it ends."})
                return route.fulfill(json={"user_id": 1, "method": "link", "email_sent": False, "token": "rst-1",
                                           "expires_at": "2026-12-31T10:00:00+00:00"})
            return super().handle(route)

    api = ResetApi()
    _open(page, api, f"{BASE_URL}/admin/people")
    page.get_by_role("tab", name="Student records").click()
    page.get_by_role("button", name="Reset password of").first.click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Reason").fill("Forgot password")
    dialog.get_by_role("button", name="Reset password", exact=True).click()
    expect(dialog.get_by_text("writing an exam")).to_be_visible()
    dialog.get_by_role("button", name="Reset password", exact=True).click()
    expect(dialog.get_by_label("One-time link")).to_have_value(f"{BASE_URL}/reset-password?token=rst-1")
    assert api.posts == [(f"/institutions/{INST}/students/1/reset-password", {"reason": "Forgot password"})] * 2


def test_add_student_dialog_covers_the_screen(page: Page) -> None:
    """The dialog is placed on the screen, not inside the page section, so its buttons are never cut off."""
    page.set_viewport_size({"width": 1280, "height": 800})
    _open(page, FakeApi(), f"{BASE_URL}/admin/people")
    page.get_by_role("tab", name="Student records").click()
    page.get_by_role("button", name="Add student").first.click()
    dialog = page.get_by_role("dialog", name="Add student")
    expect(dialog.get_by_role("button", name="Save")).to_be_in_viewport(ratio=1)
    page.evaluate("() => Promise.all(document.getAnimations().filter((a) => a.effect.getComputedTiming().iterations !== Infinity).map((a) => a.finished.catch(() => null)))")
    overlay = page.locator(".dialog-overlay").bounding_box()
    assert (overlay["x"], overlay["y"], overlay["width"], overlay["height"]) == (0, 0, 1280, 800)
    # A field with its own class keeps the shared input style.
    heights = {dialog.get_by_label(n).bounding_box()["height"] for n in ("Full name", "Roll number")}
    assert len(heights) == 1

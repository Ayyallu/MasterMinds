"""Gap #8: absent students on the results screen and the printable mark sheet.
API is a test double at /api."""
from __future__ import annotations

import os
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
INST = 94
EXAM = 15
REPORT = {
    "exam_id": EXAM, "exam_title": "OS CIA-1", "exam_status": "closed", "results_published": False,
    "participants": 2, "completed": 2, "score_distribution": [7], "held": True, "expected": 3,
    "rows": [
        {"student_user_id": 2, "student_name": "Bala", "register_number": "23CS002", "attempt_id": 1,
         "attempt_no": 1, "status": "submitted", "awarded_marks": 7, "total_marks": 10, "corrected": False},
        {"student_user_id": 3, "student_name": "Chitra", "register_number": "23CS003", "attempt_id": 2,
         "attempt_no": 1, "status": "submitted", "awarded_marks": None, "total_marks": None, "corrected": False},
    ],
    "absentees": [{"student_user_id": 1, "student_name": "Asha", "register_number": "23CS001"}],
    "marksheet": {
        "college_name": "Demo College", "course_code": "CS301", "course_name": "Operating Systems",
        "offering_name": "CS301 2026 Odd A", "exam_type": "CIA-1", "start_at": "2026-12-20T04:30:00+00:00",
        "time_zone": "Asia/Kolkata", "total_marks": 10,
        "rows": [
            {"student_user_id": 1, "student_name": "Asha", "register_number": "23CS001", "awarded_marks": None, "status": "absent"},
            {"student_user_id": 2, "student_name": "Bala", "register_number": "23CS002", "awarded_marks": 7, "status": "present"},
            {"student_user_id": 3, "student_name": "Chitra", "register_number": "23CS003", "awarded_marks": None, "status": "not_scored"},
        ],
    },
}


def _handle(route) -> None:
    path = urlparse(route.request.url).path.removeprefix("/api")
    if path == "/auth/me":
        return route.fulfill(json={
            "id": 5, "full_name": "Asha Admin", "email": "staff@demo.example.com", "is_super_admin": False,
            "roles": ["institution_admin"], "institution_ids": [INST], "mfa_enabled": False, "mfa_setup_required": False})
    if path == f"/institutions/{INST}/exams":
        return route.fulfill(json=[{"id": EXAM, "title": "OS CIA-1", "status": "closed",
                                    "class_group_name": None, "results_published": False}])
    if path == f"/institutions/{INST}/exams/{EXAM}/report":
        return route.fulfill(json=REPORT)
    if path == f"/institutions/{INST}/exams/{EXAM}/analysis":
        return route.fulfill(status=409, json={"detail": "not needed"})
    route.fulfill(status=404, json={"detail": f"Unexpected {path}"})


def _open(page: Page, url: str) -> None:
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", _handle)
    page.goto(url)


def test_results_list_absent_students(page: Page) -> None:
    _open(page, f"{BASE_URL}/admin/results?exam={EXAM}")
    card = page.locator(".card").filter(has_text="Absent students")
    expect(card.get_by_role("row").filter(has_text="Asha")).to_contain_text("23CS001")
    expect(page.get_by_text("of 3 students")).to_be_visible()
    expect(page.get_by_role("link", name="Mark sheet")).to_have_attribute("href", f"/admin/results/marksheet?exam={EXAM}")


def test_marksheet_prints_one_line_per_student(page: Page) -> None:
    _open(page, f"{BASE_URL}/admin/results/marksheet?exam={EXAM}")
    sheet = page.locator(".marksheet-sheet")
    expect(sheet).to_contain_text("Demo College")
    expect(sheet).to_contain_text("CS301 Operating Systems")
    expect(sheet).to_contain_text("20 Dec 2026")
    rows = sheet.locator("tbody tr")
    expect(rows).to_have_count(3)
    expect(rows.nth(0)).to_contain_text("23CS001AshaABAbsent")
    expect(rows.nth(1)).to_contain_text("23CS002Bala7")
    expect(rows.nth(2)).to_contain_text("Not scored")
    expect(sheet).to_contain_text("Students: 3 · Present: 2 · Absent: 1")
    expect(page.get_by_text("Results are not published yet")).to_be_visible()
    # Printing hides the app shell and the buttons.
    page.emulate_media(media="print")
    expect(page.locator(".sidebar")).to_be_hidden()
    expect(page.get_by_role("button", name="Print")).to_be_hidden()
    expect(sheet).to_be_visible()

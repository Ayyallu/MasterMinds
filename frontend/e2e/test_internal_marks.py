"""US-35: faculty see a course offering's internal marks and export them as CSV.
The API is a test double at /api."""
from __future__ import annotations

import os
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_platform_users import COLLEGE

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
INST = 94

OFFERING = {"id": 50, "name": "CS301 Operating Systems (Odd 2026)", "course_id": 1, "course_code": "CS301",
            "course_name": "Operating Systems", "course_type": "theory", "term_id": 3, "term_name": "Odd 2026",
            "registration_mode": "section", "is_legacy": False,
            "sections": [{"id": 11, "name": "A", "batch": "2023-27", "label": "BTCSE 2023-27 A"}],
            "faculty": [{"id": 7, "full_name": "Dr. Rao"}], "registered_count": 2, "exam_count": 2}
SHEET = {
    "offering_id": 50, "offering_name": OFFERING["name"], "course_code": "CS301", "course_name": "Operating Systems",
    "internal_max": "40.00",
    "exams": [{"exam_id": 1, "title": "Unit 1", "exam_type": "CIA-1", "weightage": "20.00", "out_of": 50, "status": "published"},
              {"exam_id": 2, "title": "Unit 2", "exam_type": "CIA-2", "weightage": "20.00", "out_of": 50, "status": "published"}],
    "not_counted": [{"exam_id": 3, "title": "Quiz 1", "exam_type": "Quiz", "status": "scheduled", "reason": "Not held yet"}],
    "rows": [
        {"student_user_id": 101, "roll_number": "23CS001", "full_name": "Asha Rao", "complete": True, "internal_total": "28.00",
         "exams": [{"exam_id": 1, "state": "scored", "marks": 40, "weighted": "16.00"},
                   {"exam_id": 2, "state": "scored", "marks": 30, "weighted": "12.00"}]},
        {"student_user_id": 102, "roll_number": "23CS002", "full_name": "Bala K", "complete": False, "internal_total": "18.00",
         "exams": [{"exam_id": 1, "state": "scored", "marks": 45, "weighted": "18.00"},
                   {"exam_id": 2, "state": "absent", "marks": None, "weighted": "0.00"}]},
    ],
}
CSV = "roll_number,full_name,internal_total (out of 40.00)\n23CS001,Asha Rao,28.00\n"


def handle(route) -> None:
    req = route.request
    path = urlparse(req.url).path.removeprefix("/api")
    b = f"/institutions/{INST}"
    if path == "/auth/me":
        return route.fulfill(json={"id": 7, "full_name": "Dr. Rao", "email": "rao@demo.example.com", "is_super_admin": False,
                                   "roles": ["teacher"], "institution_ids": [INST], "hod_department_ids": [],
                                   "mfa_enabled": False, "mfa_setup_required": False})
    if path == f"{b}/profile":
        return route.fulfill(json={**COLLEGE, "id": INST})
    if path == f"{b}/offerings":
        return route.fulfill(json=[OFFERING])
    if path == f"{b}/offerings/50":
        return route.fulfill(json={**OFFERING, "students": [
            {"student_user_id": 101, "roll_number": "23CS001", "full_name": "Asha Rao", "section": "A"},
            {"student_user_id": 102, "roll_number": "23CS002", "full_name": "Bala K", "section": "A"}]})
    if path == f"{b}/offerings/50/internal-marks":
        return route.fulfill(json=SHEET)
    if path == f"{b}/offerings/50/internal-marks.csv":
        return route.fulfill(body=CSV, headers={"content-type": "text/csv"})
    route.fulfill(status=404, json={"detail": f"Unexpected {req.method} {path}"})


def test_faculty_views_and_exports_internal_marks(page: Page) -> None:
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", handle)
    page.goto(f"{BASE_URL}/admin/courses")
    page.get_by_role("button", name="Open CS301").click()
    expect(page.get_by_text("Internal marks", exact=True)).to_be_visible()
    expect(page.get_by_text("Not counted yet: Quiz Quiz 1 (not held yet).")).to_be_visible()
    asha = page.get_by_role("row").filter(has_text="23CS001").filter(has_text="28.00")
    expect(asha).to_contain_text("40")
    expect(asha).to_contain_text("16.00")
    expect(asha).to_contain_text("28.00")
    expect(asha).not_to_contain_text("Incomplete")
    bala = page.get_by_role("row").filter(has_text="23CS002").filter(has_text="18.00")
    expect(bala).to_contain_text("Absent")
    expect(bala).to_contain_text("Incomplete")
    expect(page.get_by_role("columnheader", name="Internal (/40.00)")).to_be_visible()
    assert_accessible(page, "internal marks sheet")

    with page.expect_download() as info:
        page.get_by_role("button", name="Export CSV").click()
    download = info.value
    assert download.suggested_filename == "internal-marks-CS301-50.csv"
    assert open(download.path()).read() == CSV

"""US-52: dashboards for students, faculty, College Admins and the Super Admin.
The API is a test double at /api."""
from __future__ import annotations

import os
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_platform_users import COLLEGE

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
INST = 7


def _me(roles: list[str], super_admin: bool = False) -> dict:
    return {"id": 9, "full_name": "Meena Rao", "email": "meena@demo.example.com", "is_super_admin": super_admin,
            "roles": roles, "institution_ids": [] if super_admin else [INST], "hod_department_ids": [],
            "roles_by_institution": {} if super_admin else {str(INST): roles}, "hod_by_institution": {},
            "platform_roles": ["super_admin"] if super_admin else [], "last_institution_id": None,
            "mfa_enabled": True, "mfa_setup_required": False,
            "colleges": [] if super_admin else [{"id": INST, "code": "ABCE", "name": "ABC Engineering"}]}


def _exam(i, title, status, **kw):
    return {"id": i, "title": title, "status": status, "offering_name": "CS301 Odd 2026 (A)", "exam_type": "CIA-1",
            "start_at": "2026-12-20T04:30:00Z", "end_at": "2026-12-20T06:00:00Z", **kw}


COLLEGE_DASH = {
    "is_hod": False,
    "exams_by_status": {"draft": 2, "awaiting_approval": 1, "approved": 0, "scheduled": 1, "live": 1, "closed": 0,
                        "results_pending": 0, "published": 0, "archived": 0, "cancelled": 0},
    "live_exams": [_exam(31, "OS CIA-1", "live")],
    "upcoming_exams": [_exam(32, "OS CIA-2", "scheduled")],
    "awaiting_approval": [_exam(33, "ML Quiz", "awaiting_approval")],
    "to_decide": [_exam(33, "ML Quiz", "awaiting_approval")],
    "draft_exams": [],
    "questions_in_review": 4,
    "offerings": [{"id": 3, "name": "CS301 Odd 2026 (A)", "course_id": 1, "course_code": "CS301",
                   "course_name": "Operating Systems", "term_name": "Odd 2026", "students": 58}],
    "ai_usage": {"month": "2026-12-01", "jobs": 3, "questions": 45, "spent_inr": "12.50", "unpriced_jobs": 0,
                 "by_course": []},
}
BUDGET = {"month": "2026-12-01", "budget_inr": "1000.00", "topup_inr": "0.00", "effective_budget_inr": "1000.00",
          "spent_inr": "850.00", "reserved_inr": "0.00", "percent_used": 85, "warning": True, "used_up": False}
PLATFORM = {
    "colleges_by_status": {"active": 12, "pending": 0, "disabled": 1},
    "pending_registrations": 2,
    "pending_requests": [{"id": 1, "institution_name": "Sunrise Institute of Technology", "requested_code": "SIT",
                          "created_at": "2026-12-19T10:00:00Z"}],
    "above_80": [{"institution_id": 7, "name": "ABC Engineering", "code": "ABCE", "percent_used": 92}],
    "recent_events": [{"id": 5, "event_type": "institution.created", "institution_code": None,
                       "actor_name": "Root Admin", "created_at": "2026-12-20T08:00:00Z"}],
}
STUDENT_EXAMS = [
    {"id": 1, "institution_id": INST, "institution_name": "ABC Engineering", "title": "OS CIA-1", "course_code": "CS301",
     "course_name": "Operating Systems", "offering_name": "CS301 Odd 2026 (A)", "exam_type": "CIA-1", "status": "live",
     "start_at": "2026-12-20T04:30:00Z", "end_at": "2026-12-20T06:00:00Z", "duration_minutes": 60, "attempt_limit": 1,
     "results_published": False, "can_start": True, "attempts": []},
    {"id": 2, "institution_id": INST, "institution_name": "ABC Engineering", "title": "ML Quiz 1", "course_code": "CS351",
     "course_name": "Machine Learning", "offering_name": "CS351 Odd 2026", "exam_type": "Quiz", "status": "scheduled",
     "start_at": "2026-12-28T04:30:00Z", "end_at": "2026-12-28T05:00:00Z", "duration_minutes": 30, "attempt_limit": 1,
     "results_published": False, "can_start": False, "attempts": []},
    {"id": 3, "institution_id": INST, "institution_name": "ABC Engineering", "title": "OS Quiz 1", "course_code": "CS301",
     "course_name": "Operating Systems", "offering_name": "CS301 Odd 2026 (A)", "exam_type": "Quiz", "status": "published",
     "start_at": "2026-12-01T04:30:00Z", "end_at": "2026-12-01T05:00:00Z", "duration_minutes": 30, "attempt_limit": 1,
     "results_published": True, "can_start": False,
     "attempts": [{"id": 77, "attempt_no": 1, "status": "submitted", "started_at": "2026-12-01T04:31:00Z",
                   "submitted_at": "2026-12-01T04:55:00Z", "awarded_marks": 17, "total_marks": 20}]},
    {"id": 4, "institution_id": INST, "institution_name": "ABC Engineering", "title": "DBMS CIA-1", "course_code": "CS302",
     "course_name": "Databases", "offering_name": "CS302 Odd 2026 (A)", "exam_type": "CIA-1", "status": "live",
     "start_at": "2026-12-20T04:30:00Z", "end_at": "2026-12-20T06:00:00Z", "duration_minutes": 60, "attempt_limit": 1,
     "results_published": False, "can_start": False,
     "attempts": [{"id": 78, "attempt_no": 1, "status": "submitted", "started_at": "2026-12-20T04:31:00Z",
                   "submitted_at": "2026-12-20T05:00:00Z"}]},
    {"id": 5, "institution_id": INST, "institution_name": "ABC Engineering", "title": "DBMS Quiz", "course_code": "CS302",
     "course_name": "Databases", "offering_name": "CS302 Odd 2026 (A)", "exam_type": "Quiz", "status": "closed",
     "start_at": "2026-12-10T04:30:00Z", "end_at": "2026-12-10T06:00:00Z", "duration_minutes": 60, "attempt_limit": 1,
     "results_published": False, "can_start": False,
     "attempts": [{"id": 79, "attempt_no": 1, "status": "expired", "started_at": "2026-12-10T04:31:00Z",
                   "submitted_at": "2026-12-10T05:31:00Z"}]},
]
PROFILE = {"full_name": "Meena Rao", "email": None, "roll_number": "23CS042", "college_name": "ABC Engineering",
           "college_code": "ABCE", "programme_code": "BTCSE", "programme_name": "B.Tech CSE", "batch": "2023-27",
           "section": "A", "current_semester": 5}


class FakeApi:
    def __init__(self, me: dict, dashboard: dict | None = None) -> None:
        self.me = me
        self.dashboard = dashboard
        self.password_changes: list[dict] = []

    def handle(self, route) -> None:
        req = route.request
        path = urlparse(req.url).path.removeprefix("/api")
        if path == "/auth/me":
            return route.fulfill(json=self.me)
        if path == f"/institutions/{INST}/profile":
            return route.fulfill(json=COLLEGE)
        if path in (f"/institutions/{INST}/dashboard", "/admin/dashboard"):
            return route.fulfill(json=self.dashboard)
        if path == "/student/exams":
            return route.fulfill(json=STUDENT_EXAMS)
        if path == "/student/profile":
            return route.fulfill(json=PROFILE)
        if path == "/auth/password/change" and req.method == "POST":
            self.password_changes.append(req.post_data_json)
            return route.fulfill(status=204, body="")
        route.fulfill(status=404, json={"detail": f"Unexpected {req.method} {path}"})


def _open(page: Page, api: FakeApi, path: str) -> None:
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}{path}")


def test_student_dashboard(page: Page) -> None:
    api = FakeApi(_me(["student"]))
    _open(page, api, "/student")
    expect(page.get_by_role("heading", name="Live and upcoming exams")).to_be_visible()
    os_card = page.locator(".dash-course").filter(has_text="CS301 Operating Systems")
    expect(os_card).to_contain_text("OS CIA-1")
    expect(page.locator(".dash-course").filter(has_text="CS351 Machine Learning")).to_contain_text("ML Quiz 1")
    expect(os_card.get_by_role("button", name="Start OS CIA-1")).to_be_visible()
    expect(page.get_by_text("Not open yet")).to_be_visible()
    # A submitted exam says so, while its window is open and until results are out.
    open_one = page.locator(".dash-row").filter(has_text="DBMS CIA-1")
    expect(open_one).to_contain_text("Submitted")
    expect(open_one).not_to_contain_text("Not open yet")
    closed = page.locator(".dash-row").filter(has_text="DBMS Quiz")
    expect(closed).to_contain_text("Waiting for results")
    expect(closed).to_contain_text("Submitted")
    # US-18: students are told that leaving the exam tab is recorded.
    expect(page.get_by_test_id("integrity-notice")).to_contain_text("leaving the exam tab for more than 3 seconds is recorded")
    results = page.locator("section", has=page.get_by_role("heading", name="Released results"))
    expect(results).to_contain_text("OS Quiz 1")
    expect(results).to_contain_text("17/20")
    expect(results.get_by_role("link", name="View result of OS Quiz 1")).to_have_attribute("href", "/student/results/77")
    expect(page.get_by_text("23CS042")).to_be_visible()
    expect(page.get_by_text("BTCSE B.Tech CSE")).to_be_visible()
    assert_accessible(page, "student dashboard")
    # A live exam says until when it is open, a coming one when it opens.
    expect(os_card).to_contain_text("Open until")
    expect(page.locator(".dash-course").filter(has_text="CS351 Machine Learning")).to_contain_text("Opens")
    # The password form stays closed until it is wanted.
    expect(page.get_by_label("Current password")).to_be_hidden()
    page.get_by_text("Change password", exact=True).click()
    page.get_by_label("Current password").fill("Old-Password-1")
    page.get_by_label("New password", exact=True).fill("New-Password-22")
    page.get_by_label("Confirm new password").fill("New-Password-22")
    page.get_by_role("button", name="Update password").click()
    expect(page.get_by_text("Password updated.")).to_be_visible()
    assert api.password_changes == [{"current_password": "Old-Password-1", "new_password": "New-Password-22"}]


def test_faculty_dashboard(page: Page) -> None:
    _open(page, FakeApi(_me(["teacher"]), {**COLLEGE_DASH, "role": "faculty"}), "/admin")
    expect(page.get_by_text("My course offerings")).to_be_visible()
    expect(page.get_by_text("CS301 Operating Systems")).to_be_visible()
    expect(page.get_by_text("58 students")).to_be_visible()
    tiles = page.locator(".dash-tiles")
    expect(tiles.get_by_role("link", name="2 Drafts")).to_be_visible()
    expect(tiles.get_by_role("link", name="1 Awaiting approval")).to_be_visible()
    expect(tiles.get_by_role("link", name="4 My questions in review")).to_have_attribute("href", "/admin/questions")
    expect(page.get_by_text("₹12.50")).to_be_visible()
    expect(page.get_by_text("3 jobs, 45 questions generated for your courses")).to_be_visible()
    expect(page.get_by_role("link", name="OS CIA-1")).to_have_attribute("href", "/admin/exams/31")
    expect(page.get_by_text("Pending registrations")).to_have_count(0)
    assert_accessible(page, "faculty dashboard")


def test_hod_sees_questions_to_review(page: Page) -> None:
    me = {**_me(["teacher"]), "hod_department_ids": [1], "hod_by_institution": {str(INST): [1]}}
    _open(page, FakeApi(me, {**COLLEGE_DASH, "role": "faculty", "is_hod": True, "questions_to_review": 12}), "/admin")
    tile = page.locator(".dash-tiles").get_by_role("link", name="12 Questions to review")
    expect(tile).to_have_attribute("href", "/admin/questions?status=in_review")


def test_reviewer_without_a_college_gets_the_library(page: Page) -> None:
    me = {**_me([]), "roles": ["central_academic_reviewer"], "platform_roles": ["central_academic_reviewer"],
          "institution_ids": [], "roles_by_institution": {}, "colleges": []}
    api = FakeApi(me)
    searches: list[dict] = []

    def library(route) -> None:
        searches.append(route.request.post_data_json)
        route.fulfill(json=[])

    _open(page, api, "/login")
    page.route(f"{API_ORIGIN}/global/library/search", library)
    page.goto(f"{BASE_URL}/admin")
    expect(page.get_by_text("No college is linked")).to_have_count(0)
    expect(page.get_by_role("link", name="Open the global library")).to_be_visible()
    page.get_by_role("link", name="0 Questions to review").click()
    expect(page).to_have_url(f"{BASE_URL}/admin/global?status=in_review")
    expect(page.locator("select").filter(has=page.locator("option[value=in_review]"))).to_have_value("in_review")
    assert searches and all(s == {"status": "in_review"} for s in searches)


def test_college_admin_dashboard(page: Page) -> None:
    dash = {**COLLEGE_DASH, "role": "admin", "pending_registrations": 3, "ai_budget": BUDGET, "offerings": []}
    _open(page, FakeApi(_me(["institution_admin"]), dash), "/admin")
    tiles = page.locator(".dash-tiles")
    expect(tiles.get_by_role("link", name="1 Awaiting approval")).to_be_visible()
    expect(tiles.get_by_role("link", name="1 Live now")).to_be_visible()
    expect(tiles.get_by_role("link", name="3 Pending registrations")).to_have_attribute("href", "/admin/people")
    expect(tiles.get_by_role("link", name="85% AI budget used")).to_be_visible()
    expect(page.get_by_text("Exams awaiting approval")).to_be_visible()
    expect(page.get_by_role("link", name="ML Quiz")).to_have_attribute("href", "/admin/exams/33")
    expect(page.get_by_text("₹850.00 of ₹1000.00")).to_be_visible()
    expect(page.get_by_text("Above 80%")).to_be_visible()
    expect(page.get_by_role("meter", name="AI budget used")).to_have_attribute("aria-valuenow", "85")
    assert_accessible(page, "college admin dashboard")


def test_super_admin_dashboard(page: Page) -> None:
    _open(page, FakeApi(_me([], super_admin=True), PLATFORM), "/admin")
    tiles = page.locator(".dash-tiles")
    expect(tiles.get_by_role("link", name="12 Active colleges")).to_be_visible()
    expect(tiles.get_by_role("link", name="2 Pending registrations")).to_have_attribute("href", "/admin/registrations")
    expect(tiles.get_by_role("link", name="1 Above 80% AI budget")).to_be_visible()
    expect(page.get_by_text("Sunrise Institute of Technology")).to_be_visible()
    expect(page.get_by_role("meter", name="ABC Engineering AI budget used")).to_have_attribute("aria-valuenow", "92")
    expect(page.get_by_text("institution.created")).to_be_visible()
    expect(page.get_by_text("Root Admin")).to_be_visible()
    assert_accessible(page, "platform dashboard")


def test_staff_dashboard_fits_a_phone(page: Page) -> None:
    page.set_viewport_size({"width": 360, "height": 740})
    dash = {**COLLEGE_DASH, "role": "admin", "pending_registrations": 3, "ai_budget": BUDGET}
    _open(page, FakeApi(_me(["institution_admin"]), dash), "/admin")
    expect(page.get_by_text("Exams awaiting approval")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth") <= 360
    expect(page.get_by_role("button", name="Sign out")).to_be_in_viewport(ratio=1)
    page.get_by_role("button", name="Toggle navigation").click()
    page.get_by_role("link", name="Security").click()  # the last link can be scrolled to
    expect(page).to_have_url(f"{BASE_URL}/admin/settings")

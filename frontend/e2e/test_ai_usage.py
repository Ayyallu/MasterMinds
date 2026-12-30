"""US-39/US-40: AI usage by month, faculty member and course; platform view;
course and instructions on the generate form.
The API is a test double at /api."""
from __future__ import annotations

import json
import os
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_platform_users import COLLEGE

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")

ADMIN = {"id": 3, "full_name": "Asha Admin", "email": "asha@demo.example.com", "is_super_admin": False,
         "roles": ["institution_admin"], "institution_ids": [7], "mfa_enabled": False, "mfa_setup_required": False}
ROOT = {"id": 1, "full_name": "Root Admin", "email": "root@demo.example.com", "is_super_admin": True,
        "roles": ["super_admin"], "institution_ids": [], "mfa_enabled": True, "mfa_setup_required": False}

HISTORY = [{"month": m, "spent_inr": s, "topup_inr": t, "job_count": j} for m, s, t, j in [
    ("2026-07-01", "0.00", "0.00", 0), ("2026-08-01", "120.00", "0.00", 4), ("2026-09-01", "310.50", "0.00", 9),
    ("2026-10-01", "42.50", "100.00", 2), ("2026-11-01", "0.00", "0.00", 0), ("2026-12-01", "850.00", "0.00", 12)]]

CURRENT = {"month": "2026-12-01", "budget_inr": "1000.00", "topup_inr": "0.00", "effective_budget_inr": "1000.00",
           "spent_inr": "850.00", "reserved_inr": "0.00", "percent_used": 85, "warning": True, "used_up": False}


CHATBOT: dict | None = None  # US-63: null while the server has no chatbot

# The request once the queue has worked on it.
JOB = {
    "id": 1, "status": "completed", "provider": "mock", "model": "mock-1", "is_global": False,
    "requested_count": 5, "stored_count": 5, "rejected_count": 0, "duplicate_count": 0,
    "done_count": 0, "error": None, "usage": None, "breakdown": None}


def usage(month: str) -> dict:
    if month == "2026-10-01":
        faculty = [{"user_id": 12, "name": "Ravi Kumar", "job_count": 2, "questions": 6, "spent_inr": "42.50",
                    "unpriced_jobs": 0}]
        courses = [{"course_id": 5, "code": "EC301", "name": "Digital Signal Processing", "job_count": 2,
                    "questions": 6, "spent_inr": "42.50", "unpriced_jobs": 0}]
    else:
        faculty = [
            {"user_id": 11, "name": "Fatima Faculty", "job_count": 8, "questions": 40, "spent_inr": "600.00",
             "unpriced_jobs": 1},
            {"user_id": 12, "name": "Ravi Kumar", "job_count": 4, "questions": 20, "spent_inr": "250.00",
             "unpriced_jobs": 0}]
        courses = [
            {"course_id": 5, "code": "EC301", "name": "Digital Signal Processing", "job_count": 9, "questions": 45,
             "spent_inr": "700.00", "unpriced_jobs": 1},
            {"course_id": None, "code": None, "name": "No course chosen", "job_count": 3, "questions": 15,
             "spent_inr": "150.00", "unpriced_jobs": 0}]
    return {"institution_id": 7, "name": "ABC Engineering", "current": CURRENT, "history": HISTORY,
            "month": month, "by_faculty": faculty, "by_course": courses,
            "unpriced_jobs": sum(f["unpriced_jobs"] for f in faculty), "chatbot": CHATBOT}


class FakeApi:
    def __init__(self, me: dict) -> None:
        self.me = me
        self.calls: list[tuple[str, str, dict | None]] = []
        self.global_budget: str | None = None

    def handle(self, route) -> None:
        req = route.request
        url = urlparse(req.url)
        path = url.path.removeprefix("/api")
        body = json.loads(req.post_data) if req.post_data else None
        self.calls.append((req.method, path + (f"?{url.query}" if url.query else ""), body))
        if path == "/auth/me":
            return route.fulfill(json=self.me)
        if path == "/institutions/7/profile":
            return route.fulfill(json=COLLEGE)
        if path == "/institutions/7/ai/usage":
            month = parse_qs(url.query).get("month", ["2026-12"])[0] + "-01"
            return route.fulfill(json=usage(month))
        if path == "/admin/ai/usage":
            pct = None if self.global_budget is None else round(120 / float(self.global_budget) * 100)
            return route.fulfill(json={
                "colleges": [
                    {"institution_id": 7, "name": "ABC Engineering", "code": "ABCE", "status": "active",
                     "month": "2026-12-01", "effective_budget_inr": "1000.00", "spent_inr": "850.00",
                     "reserved_inr": "0.00", "job_count": 12, "percent_used": 85, "above_80": True},
                    {"institution_id": 8, "name": "XYZ Arts College", "code": "XYZA", "status": "active",
                     "month": "2026-12-01", "effective_budget_inr": "1000.00", "spent_inr": "100.00",
                     "reserved_inr": "0.00", "job_count": 2, "percent_used": 10, "above_80": False}],
                "above_80": [7], "colleges_spent_inr": "950.00",
                "global_library": {"month": "2026-12-01", "budget_inr": self.global_budget, "spent_inr": "120.00",
                                   "job_count": 3, "unpriced_jobs": 0, "percent_used": pct}})
        if path == "/admin/ai/global-budget" and req.method == "PUT":
            value = body["global_monthly_budget_inr"]
            self.global_budget = None if value is None else f"{float(value):.2f}"
            return route.fulfill(json={"global_monthly_budget_inr": self.global_budget})
        route.fulfill(status=404, json={"detail": f"Unexpected {req.method} {path}"})


def _open(page: Page, api: FakeApi) -> None:
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}/admin/ai-usage")


def test_college_admin_sees_usage_by_month_faculty_and_course(page: Page) -> None:
    api = FakeApi(ADMIN)
    _open(page, api)
    expect(page.get_by_role("heading", name="AI usage")).to_be_visible()
    expect(page.get_by_role("link", name="AI usage")).to_be_visible()
    expect(page.get_by_text("80% of this month's AI budget is used.")).to_be_visible()
    expect(page.get_by_text("85% of budget")).to_be_visible()
    history = page.get_by_role("row").filter(has_text="October 2026")
    expect(history).to_contain_text("₹42.50")
    expect(history).to_contain_text("₹100.00")
    expect(page.get_by_role("row").filter(has_text="Fatima Faculty")).to_contain_text("₹600.00")
    expect(page.get_by_role("row").filter(has_text="EC301")).to_contain_text("₹700.00")
    expect(page.get_by_role("row").filter(has_text="No course chosen")).to_contain_text("₹150.00")
    expect(page.get_by_text("1 job ran on a model with no price")).to_be_visible()
    assert_accessible(page, "college AI usage")

    page.get_by_label("Month").select_option("2026-10")
    expect(page.get_by_text("Breakdown for October 2026")).to_be_visible()
    expect(page.get_by_role("row").filter(has_text="Fatima Faculty")).to_have_count(0)
    expect(page.get_by_role("row").filter(has_text="Ravi Kumar")).to_contain_text("₹42.50")
    assert ("GET", "/institutions/7/ai/usage?month=2026-10", None) in api.calls


def test_super_admin_platform_view_and_drill_down(page: Page) -> None:
    api = FakeApi(ROOT)
    _open(page, api)
    expect(page.get_by_text("Colleges at or above 80%")).to_be_visible()
    expect(page.get_by_text("No platform budget set")).to_be_visible()
    rows = page.get_by_role("row")
    expect(rows.nth(1)).to_contain_text("ABC Engineering")
    expect(rows.nth(1)).to_contain_text("85%")
    assert_accessible(page, "platform AI usage")

    page.get_by_role("button", name="Set platform budget").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Monthly budget (₹)").fill("abc")
    dialog.get_by_role("button", name="Save").click()
    expect(dialog.get_by_text("Enter a budget between 0 and 10000000 rupees, or leave it empty")).to_be_visible()
    dialog.get_by_label("Monthly budget (₹)").fill("500")
    dialog.get_by_role("button", name="Save").click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    expect(page.get_by_text("24% of ₹500.00")).to_be_visible()
    assert ("PUT", "/admin/ai/global-budget", {"global_monthly_budget_inr": "500"}) in api.calls

    page.get_by_role("button", name="View usage for ABC Engineering").click()
    expect(page.get_by_role("heading", name="AI usage: ABC Engineering")).to_be_visible()
    expect(page.get_by_role("row").filter(has_text="Fatima Faculty")).to_be_visible()
    page.get_by_role("button", name="All colleges").click()
    expect(page.get_by_role("heading", name="AI usage", exact=True)).to_be_visible()


def test_faculty_generates_for_a_course_with_instructions(page: Page) -> None:
    posts: list[dict] = []

    def handle(route) -> None:
        req = route.request
        path = urlparse(req.url).path.removeprefix("/api")
        if path == "/auth/me":
            return route.fulfill(json={
                "id": 9, "full_name": "Fatima Faculty", "email": "fatima@demo.example.com", "is_super_admin": False,
                "roles": ["teacher"], "institution_ids": [7], "mfa_enabled": False, "mfa_setup_required": False})
        if path == "/institutions/7/profile":
            return route.fulfill(json=COLLEGE)
        if path == "/ai/status":
            return route.fulfill(json={"provider": "mock", "model": "mock-1", "configured": True})
        if path == "/institutions/7/offerings":
            return route.fulfill(json=[
                {"id": 1, "course_id": 5, "course_code": "EC301", "course_name": "Digital Signal Processing"},
                {"id": 2, "course_id": 5, "course_code": "EC301", "course_name": "Digital Signal Processing"}])
        if path == "/institutions/7/library/matches":
            return route.fulfill(json={"matches": [], "available": 0})
        if path == "/institutions/7/ai/jobs":
            return route.fulfill(json=[JOB])
        if path == "/institutions/7/ai/generate":
            posts.append(json.loads(req.post_data))
            return route.fulfill(status=202, json={**JOB, "status": "pending", "stored_count": 0, "breakdown": None, "ahead": 0, "can_cancel": True})
        if path == "/institutions/7/library/stats":
            return route.fulfill(json={"reused_from_library": 0, "ai_generated": 0, "shared_to_library": 0})
        route.fulfill(status=404, json={"detail": "Not found"})

    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", handle)
    page.goto(f"{BASE_URL}/admin/ai")
    course = page.get_by_label("Course")
    expect(course.locator("option")).to_have_count(2)  # "No course" + one de-duplicated course
    course.select_option(label="EC301 - Digital Signal Processing")
    box = page.get_by_label("Instructions (optional)")
    box.fill("z" * 600)  # the box stops at 500
    expect(page.get_by_text("500/500 characters")).to_be_visible()
    box.fill("  application-based, with short scenarios ")
    expect(page.get_by_text("42/500 characters")).to_be_visible()
    assert_accessible(page, "AI generate form with course and instructions")
    page.get_by_role("button", name="Generate", exact=True).click()
    for _ in range(50):
        if posts:
            break
        page.wait_for_timeout(100)
    assert len(posts) == 1 and posts[0]["course_id"] == 5
    assert posts[0]["instructions"] == "application-based, with short scenarios"


def test_chatbot_use_is_shown_apart(page: Page, monkeypatch) -> None:
    monkeypatch.setitem(globals(), "CHATBOT", {"questions": 57, "spent_inr": "91.20", "by_course": [
        {"course_id": 5, "code": "EC301", "name": "Digital Signal Processing", "questions": 57, "spent_inr": "91.20"}]})
    api = FakeApi(ADMIN)
    _open(page, api)
    expect(page.get_by_role("columnheader", name="Of which chatbot")).to_be_visible()
    expect(page.get_by_role("row", name="EC301 Digital Signal Processing ₹91.20 57")).to_be_visible()
    expect(page.get_by_role("row", name="All courses ₹91.20 57")).to_be_visible()
    assert_accessible(page, "chatbot usage")

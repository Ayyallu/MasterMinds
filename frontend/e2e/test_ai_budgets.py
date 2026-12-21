"""US-36/US-38: Super Admin sets college AI budgets, top-ups, the default and model prices.
The API is a test double at /api."""
from __future__ import annotations

import json
import os
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

from a11y import assert_accessible

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")


class FakeApi:
    def __init__(self) -> None:
        self.default = "1000.00"
        self.colleges = [
            {"institution_id": 7, "name": "ABC Engineering", "code": "ABCE", "status": "active",
             "time_zone": "Asia/Kolkata", "monthly_budget_inr": "1000.00", "uses_default": False,
             "month": "2026-12-01", "spent_inr": "850.50", "reserved_inr": "0.00", "job_count": 12,
             "topup_inr": "0.00", "effective_budget_inr": "1000.00"},
        ]
        self.prices: list[dict] = []
        self.calls: list[tuple[str, str, dict | None]] = []

    def handle(self, route) -> None:
        req = route.request
        path = urlparse(req.url).path.removeprefix("/api")
        body = json.loads(req.post_data) if req.post_data else None
        if req.method != "GET":
            self.calls.append((req.method, path, body))
        if path == "/auth/me":
            return route.fulfill(json={
                "id": 1, "full_name": "Root Admin", "email": "root@demo.example.com", "is_super_admin": True,
                "roles": ["super_admin"], "institution_ids": [], "mfa_enabled": True, "mfa_setup_required": False})
        if path == "/admin/ai/budgets":
            for c in self.colleges:
                c["effective_budget_inr"] = f"{float(c['monthly_budget_inr']) + float(c['topup_inr']):.2f}"
            priced = any(p["provider"] == "nvidia" and p["model"] == "nemo-1" for p in self.prices)
            return route.fulfill(json={
                "default_college_budget_inr": self.default, "active_provider": "nvidia", "active_model": "nemo-1",
                "active_model_priced": priced, "colleges": self.colleges})
        if path == "/admin/ai/default-budget" and req.method == "PUT":
            self.default = f"{float(body['default_college_budget_inr']):.2f}"
            return route.fulfill(json={"default_college_budget_inr": self.default})
        if path == "/admin/ai/budgets/7" and req.method == "PUT":
            self.colleges[0]["monthly_budget_inr"] = f"{float(body['monthly_budget_inr']):.2f}"
            return route.fulfill(json={"institution_id": 7, "monthly_budget_inr": self.colleges[0]["monthly_budget_inr"]})
        if path == "/admin/ai/budgets/7/topups" and req.method == "POST":
            c = self.colleges[0]
            c["topup_inr"] = f"{float(c['topup_inr']) + float(body['amount_inr']):.2f}"
            return route.fulfill(json={"topup_inr": c["topup_inr"]})
        if path == "/admin/ai/prices" and req.method == "GET":
            return route.fulfill(json=self.prices)
        if path == "/admin/ai/prices" and req.method == "POST":
            row = {"id": len(self.prices) + 1, **body}
            self.prices.append(row)
            return route.fulfill(status=201, json=row)
        route.fulfill(status=404, json={"detail": f"Unexpected {req.method} {path}"})


def _open(page: Page, api: FakeApi) -> None:
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}/admin/ai-budgets")


def test_super_admin_sets_budgets_and_prices(page: Page) -> None:
    api = FakeApi()
    _open(page, api)
    expect(page.get_by_role("heading", name="AI budgets")).to_be_visible()
    expect(page.get_by_role("link", name="AI budgets")).to_be_visible()  # in the nav
    expect(page.get_by_text("has no price", exact=False)).to_be_visible()
    row = page.get_by_role("row").filter(has_text="ABC Engineering")
    expect(row).to_contain_text("₹1,000.00")
    expect(row).to_contain_text("₹850.50")
    expect(row).to_contain_text("85%")
    expect(row).to_contain_text("December 2026")
    assert_accessible(page, "AI budgets page")

    # Set the college budget to 2,000; bad input is caught first.
    page.get_by_role("button", name="Edit budget for ABC Engineering").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Monthly budget (₹)").fill("-5")
    dialog.get_by_role("button", name="Save").click()
    expect(dialog.get_by_text("Enter a budget between 0 and 10000000 rupees")).to_be_visible()
    dialog.get_by_label("Monthly budget (₹)").fill("2,000")
    dialog.get_by_role("button", name="Save").click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    expect(row).to_contain_text("₹2,000.00")
    expect(row).to_contain_text("43%")
    assert ("PUT", "/admin/ai/budgets/7", {"monthly_budget_inr": "2000"}) in api.calls

    # Change the default for new colleges.
    page.get_by_role("button", name="Change default").click()
    page.get_by_role("dialog").get_by_label("Monthly budget (₹)").fill("1500")
    page.get_by_role("dialog").get_by_role("button", name="Save").click()
    expect(page.get_by_test_id("default-budget")).to_have_text("₹1,500.00 a month")

    # Price the active model; the warning goes away.
    page.get_by_role("button", name="Add price").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_label("Provider")).to_have_value("nvidia")
    expect(dialog.get_by_label("Model")).to_have_value("nemo-1")
    dialog.get_by_label("Input price (₹ per million tokens)").fill("150")
    dialog.get_by_label("Output price (₹ per million tokens)").fill("600.5")
    dialog.get_by_role("button", name="Save").click()
    expect(page.get_by_role("row").filter(has_text="nemo-1")).to_contain_text("₹600.50")
    expect(page.get_by_text("has no price", exact=False)).to_have_count(0)
    assert api.calls[-1][2] == {"provider": "nvidia", "model": "nemo-1",
                                "input_inr_per_million": "150", "output_inr_per_million": "600.5"}


USED_UP = "Your college's AI budget for this month is used up. Ask your College Admin."


def test_faculty_sees_budget_used_up(page: Page) -> None:
    """US-37: the refusal message reaches the faculty member as written."""
    posts: list[str] = []

    def handle(route) -> None:
        req = route.request
        path = urlparse(req.url).path.removeprefix("/api")
        if path == "/auth/me":
            return route.fulfill(json={
                "id": 9, "full_name": "Fatima Faculty", "email": "fatima@demo.example.com", "is_super_admin": False,
                "roles": ["teacher"], "institution_ids": [7], "mfa_enabled": False, "mfa_setup_required": False})
        if path == "/ai/status":
            return route.fulfill(json={"provider": "nvidia", "model": "nemo-1", "configured": True})
        if path == "/institutions/7/ai/generate":
            posts.append(req.method)
            return route.fulfill(status=403, json={"detail": USED_UP})
        if path == "/institutions/7/library/stats":
            return route.fulfill(json={"reused_from_library": 0, "ai_generated": 0, "shared_to_library": 0})
        route.fulfill(status=404, json={"detail": "Not found"})

    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", handle)
    page.goto(f"{BASE_URL}/admin/ai")
    page.get_by_role("button", name="Generate", exact=True).click()
    expect(page.get_by_role("alert").filter(has_text=USED_UP)).to_be_visible()
    assert posts == ["POST"]


def test_super_admin_adds_a_topup(page: Page) -> None:
    """US-38: a one-off top-up for this month, with a reason."""
    api = FakeApi()
    api.colleges[0].update({"monthly_budget_inr": "2000.00", "spent_inr": "2000.00"})
    _open(page, api)
    row = page.get_by_role("row").filter(has_text="ABC Engineering")
    expect(row).to_contain_text("100%")
    row.get_by_role("button", name="Add top-up for ABC Engineering").click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("December 2026")
    dialog.get_by_role("button", name="Add top-up").click()
    expect(dialog.get_by_text("Enter a top-up between 0.01 and 10000000 rupees")).to_be_visible()
    expect(dialog.get_by_text("A reason is required")).to_be_visible()
    assert api.calls == []
    dialog.get_by_label("Top-up amount (₹)").fill("500")
    dialog.get_by_label("Reason").fill("Extra end-semester question bank")
    assert_accessible(page, "top-up dialog")
    dialog.get_by_role("button", name="Add top-up").click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    expect(row).to_contain_text("₹500.00 top-up this month")
    expect(row).to_contain_text("80%")
    assert api.calls == [("POST", "/admin/ai/budgets/7/topups",
                          {"amount_inr": "500", "reason": "Extra end-semester question bank"})]


def _ai_page(page: Page, budget: dict) -> None:
    def handle(route) -> None:
        path = urlparse(route.request.url).path.removeprefix("/api")
        if path == "/auth/me":
            return route.fulfill(json={
                "id": 3, "full_name": "Asha Admin", "email": "asha@demo.example.com", "is_super_admin": False,
                "roles": ["institution_admin"], "institution_ids": [7], "mfa_enabled": False,
                "mfa_setup_required": False})
        if path == "/ai/status":
            return route.fulfill(json={"provider": "nvidia", "model": "nemo-1", "configured": True})
        if path == "/institutions/7/ai/budget":
            return route.fulfill(json=budget)
        if path == "/institutions/7/library/stats":
            return route.fulfill(json={"reused_from_library": 0, "ai_generated": 0, "shared_to_library": 0})
        route.fulfill(status=404, json={"detail": "Not found"})

    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", handle)
    page.goto(f"{BASE_URL}/admin/ai")


BUDGET = {"month": "2026-12-01", "budget_inr": "2000.00", "topup_inr": "0.00", "effective_budget_inr": "2000.00",
          "spent_inr": "1700.00", "reserved_inr": "0.00", "percent_used": 85, "warning": True, "used_up": False}


def test_ai_page_shows_the_80_percent_warning(page: Page) -> None:
    _ai_page(page, BUDGET)
    banner = page.get_by_role("status").filter(has_text="80% of this month's AI budget is used")
    expect(banner).to_be_visible()
    expect(banner).to_contain_text("₹1,700.00 of ₹2,000.00 spent (85%")
    assert_accessible(page, "AI page with budget warning")


def test_ai_page_shows_used_up(page: Page) -> None:
    _ai_page(page, {**BUDGET, "spent_inr": "2000.00", "percent_used": 100, "used_up": True})
    expect(page.get_by_role("alert").filter(has_text="This month's AI budget is used up")).to_be_visible()


def test_ai_page_has_no_banner_below_80(page: Page) -> None:
    _ai_page(page, {**BUDGET, "spent_inr": "1000.00", "percent_used": 50, "warning": False})
    expect(page.get_by_role("heading", name="AI generation")).to_be_visible()
    expect(page.get_by_text("Library reuse")).to_be_visible()
    expect(page.get_by_text("of this month's AI budget")).to_have_count(0)
    expect(page.get_by_text("AI budget is used up")).to_have_count(0)

"""US-116 to US-118 and US-121: suggestions of colleges, answers, sharing and
votes. The API is a test double at /api."""
from __future__ import annotations

import json
import os
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_platform_users import COLLEGE

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
OURS = "/institutions/7/suggestions"
LONG = "Export the marks to Excel for the whole department"


def mine(i: int, status: str = "new", **kw) -> dict:
    return {"id": i, "kind": "feature", "area": "results", "title": LONG, "text": "We copy the marks by hand every week.",
            "status": status, "answer": None, "created_at": "2026-12-30T05:00:00Z", "author_name": "Fatima Faculty",
            "mine": True, "can_withdraw": status == "new", **kw}


def row(i: int, **kw) -> dict:
    return {**mine(i), "note": None, "institution_id": 7, "institution_name": "ABC Engineering",
            "institution_code": "ABCE", "votes": 0, "colleges": 0, "shared": None, **kw}


class FakeApi:
    def __init__(self, super_admin: bool = False) -> None:
        self.super_admin = super_admin
        self.ours = [mine(1), mine(2, "not_planned", answer="Use the CSV export.", mine=False, author_name="Hari HoD")]
        self.shared = {"id": 5, "kind": "improvement", "area": None, "title": "Bigger exam timer", "text": "Hard to read.",
                       "status": "planned", "answer": "Coming soon.", "votes": 3, "voted": False, "open": True}
        self.all = [row(1), row(2, votes=4, colleges=2, note="Ask support", shared={"title": LONG, "text": "Shared text", "answer": None})]
        self.calls: list[tuple[str, str, dict | None]] = []
        self.queries: list[dict] = []

    def handle(self, route) -> None:
        req = route.request
        url = urlparse(req.url)
        path = url.path.removeprefix("/api")
        body = json.loads(req.post_data) if req.post_data else None
        if req.method != "GET":
            self.calls.append((req.method, path, body))
        if path == "/auth/me":
            return route.fulfill(json={
                "id": 9, "full_name": "Meena Rao", "email": "meena@demo.example.com", "is_super_admin": self.super_admin,
                "roles": ["super_admin"] if self.super_admin else ["institution_admin"],
                "institution_ids": [] if self.super_admin else [7], "mfa_enabled": True, "mfa_setup_required": False})
        if path == "/institutions/7/profile":
            return route.fulfill(json=COLLEGE)
        if path == OURS and req.method == "GET":
            return route.fulfill(json=self.ours)
        if path == OURS:
            self.ours.insert(0, mine(9, title=body["title"], text=body["text"]))
            return route.fulfill(status=201, json=self.ours[0])
        if path == f"{OURS}/shared":
            return route.fulfill(json=[self.shared])
        if path == f"{OURS}/shared/5/vote":
            self.shared.update(voted=body["voted"], votes=4 if body["voted"] else 3)
            return route.fulfill(json=self.shared)
        if path == f"{OURS}/1" and req.method == "DELETE":
            self.ours = [r for r in self.ours if r["id"] != 1]
            return route.fulfill(status=204)
        if path == "/admin/suggestions":
            self.queries.append({k: v[0] for k, v in parse_qs(url.query).items()})
            return route.fulfill(json={"items": self.all, "total": len(self.all), "page": 1, "pages": 1, "new": 1})
        if path.startswith("/admin/suggestions/"):
            if req.method == "DELETE" and not path.endswith("/share"):
                self.all = [r for r in self.all if str(r["id"]) != path.split("/")[3]]
                return route.fulfill(status=204)
            return route.fulfill(json=self.all[0])
        route.fulfill(status=404, json={"detail": "Not found"})


def _open(page: Page, api: FakeApi) -> None:
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}/admin/suggestions")


def _fits(page: Page) -> None:
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def test_a_college_sends_and_withdraws(page: Page) -> None:
    api = FakeApi()
    page.set_viewport_size({"width": 375, "height": 800})
    _open(page, api)
    expect(page.get_by_text("Use the CSV export.")).to_be_visible()
    _fits(page)
    assert_accessible(page, "suggestions of the college")
    page.get_by_role("button", name="New suggestion").click()
    expect(page.get_by_text("Do not write student names, marks or passwords here.")).to_be_visible()
    page.get_by_role("button", name="Send", exact=True).click()
    expect(page.get_by_text("Enter a title of 3 to 120 characters")).to_be_visible()
    assert api.calls == []
    page.get_by_label("Kind").select_option("problem")
    page.get_by_label("Title").fill("Timer is small")
    page.get_by_label("Description").fill("Students cannot read the timer on old screens.")
    assert_accessible(page, "suggestion form")
    _fits(page)
    page.get_by_role("button", name="Send", exact=True).click()
    expect(page.get_by_role("heading", name="Timer is small")).to_be_visible()
    sent = api.calls[0][2]
    assert sent["kind"] == "problem" and sent["area"] is None and len(sent["client_id"]) >= 8

    page.get_by_role("button", name="Withdraw").last.click()
    page.get_by_role("dialog").get_by_role("button", name="Withdraw").click()
    expect(page.get_by_text("The suggestion was withdrawn.")).to_be_visible()
    assert api.calls[-1][:2] == ("DELETE", f"{OURS}/1")


def test_voting_for_a_shared_idea(page: Page) -> None:
    api = FakeApi()
    _open(page, api)
    page.get_by_role("tab", name="Ideas from all colleges").click()
    expect(page.get_by_text("3 votes")).to_be_visible()
    page.get_by_role("button", name="Vote for this").click()
    expect(page.get_by_text("4 votes")).to_be_visible()
    expect(page.get_by_role("button", name="You voted")).to_have_attribute("aria-pressed", "true")
    assert_accessible(page, "shared ideas")
    page.get_by_role("button", name="You voted").click()
    expect(page.get_by_text("3 votes")).to_be_visible()
    assert [c[2] for c in api.calls] == [{"voted": True}, {"voted": False}]


def test_the_super_admin_decides_shares_and_deletes(page: Page) -> None:
    api = FakeApi(super_admin=True)
    page.set_viewport_size({"width": 375, "height": 800})
    _open(page, api)
    expect(page.get_by_text("4 votes · 2 colleges")).to_be_visible()
    _fits(page)
    assert_accessible(page, "suggestions of all colleges")
    page.get_by_label("Order").select_option("votes")
    page.get_by_label("Status").select_option("new")
    page.get_by_label("Word in the text").fill("excel")
    page.get_by_role("button", name="Search").click()
    page.wait_for_timeout(300)
    assert api.queries[-1] == {"status": "new", "sort": "votes", "q": "excel", "page": "1"}

    page.get_by_role("button", name="Decide and answer").first.click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Status").select_option("not_planned")
    dialog.get_by_role("button", name="Save").click()
    expect(dialog.get_by_text("Write a short reason for the college")).to_be_visible()
    assert api.calls == []
    dialog.get_by_label("Answer").fill("The CSV export does this.")
    assert_accessible(page, "answer a suggestion")
    dialog.get_by_role("button", name="Save").click()
    expect(dialog).to_have_count(0)
    assert api.calls[-1] == ("PUT", "/admin/suggestions/1",
                             {"status": "not_planned", "answer": "The CSV export does this.", "note": ""})

    page.get_by_role("button", name="Share with all colleges").click()
    expect(dialog.get_by_text("Remove names of people and colleges")).to_be_visible()
    dialog.get_by_label("Title").fill("Export marks to Excel")
    dialog.get_by_role("button", name="Share with all colleges").click()
    expect(dialog).to_have_count(0)
    assert api.calls[-1][1] == "/admin/suggestions/1/share" and api.calls[-1][2]["title"] == "Export marks to Excel"

    page.get_by_role("button", name="Delete").first.click()
    expect(dialog).to_contain_text("This cannot be undone.")
    dialog.get_by_role("button", name="Delete").click()
    expect(page.get_by_text("The suggestion was deleted.")).to_be_visible()
    assert api.calls[-1][:2] == ("DELETE", "/admin/suggestions/1")

"""US-119 and US-120: the list of AI requests, cancelling and trying again.
The API is a test double at /api."""
from __future__ import annotations

import json
import os
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_platform_users import COLLEGE

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
BASE = "/institutions/7/ai"


def job(i: int, status: str, **kw) -> dict:
    return {"id": i, "status": status, "provider": "mock", "model": "mock-1", "is_global": False,
            "requested_count": 10, "stored_count": 0, "rejected_count": 0, "duplicate_count": 0, "error": None,
            "usage": None, "breakdown": None, "done_count": 0, "ahead": None, "partial": False, "cancelling": False,
            "can_cancel": status in ("pending", "running"), "can_retry": status in ("failed", "cancelled"),
            "subject": "Operating Systems", "mine": True, "requested_by_name": "Fatima Faculty",
            "created_at": "2026-12-30T05:00:00Z", "finished_at": None, **kw}


class FakeApi:
    def __init__(self, jobs: list[dict]) -> None:
        self.jobs = jobs
        self.sent: list[tuple[str, dict | None]] = []
        self.lose_first = False

    def handle(self, route) -> None:
        req = route.request
        path = urlparse(req.url).path.removeprefix("/api")
        body = json.loads(req.post_data) if req.post_data else None
        if req.method == "POST":
            self.sent.append((path, body))
        if path == "/auth/me":
            return route.fulfill(json={
                "id": 9, "full_name": "Fatima Faculty", "email": "fatima@demo.example.com", "is_super_admin": False,
                "roles": ["teacher"], "institution_ids": [7], "mfa_enabled": False, "mfa_setup_required": False})
        if path == "/institutions/7/profile":
            return route.fulfill(json=COLLEGE)
        if path == "/ai/status":
            return route.fulfill(json={"provider": "mock", "model": "mock-1", "configured": True})
        if path == f"{BASE}/jobs":
            return route.fulfill(json=self.jobs)
        if path == f"{BASE}/generate":
            if self.lose_first:
                self.lose_first = False
                return route.abort()
            self.jobs.insert(0, job(50, "pending", ahead=2))
            return route.fulfill(status=202, json=self.jobs[0])
        if path.endswith("/cancel"):
            i = int(path.split("/")[-2])
            self.jobs = [job(i, "cancelled") if j["id"] == i else j for j in self.jobs]
            return route.fulfill(json=job(i, "cancelled"))
        if path.endswith("/retry"):
            self.jobs.insert(0, job(60, "pending", ahead=0))
            return route.fulfill(status=202, json=self.jobs[0])
        if path == "/institutions/7/questions/search":
            return route.fulfill(json=[])
        if req.method == "GET" and path.startswith("/institutions/7/"):
            return route.fulfill(json=[])
        route.fulfill(status=404, json={"detail": "Not found"})


def _open(page: Page, api: FakeApi, path: str = "/admin/ai") -> None:
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}{path}")


def test_every_state_is_shown(page: Page) -> None:
    api = FakeApi([
        job(1, "pending", ahead=3), job(2, "running", done_count=5), job(3, "completed", stored_count=10),
        job(4, "completed", stored_count=5, partial=True, error="Some parts could not be generated: 5 numerical"),
        job(5, "failed", error="The AI did not answer."), job(6, "cancelled"),
        job(7, "running", cancelling=True, can_cancel=False), job(8, "pending", ahead=0)])
    page.set_viewport_size({"width": 375, "height": 800})
    _open(page, api)
    row = lambda i: page.get_by_test_id(f"job-{i}")  # noqa: E731
    expect(row(1)).to_contain_text("Waiting")
    expect(row(1)).to_contain_text("3 requests ahead of yours")
    expect(row(8)).to_contain_text("next in line")
    expect(row(2)).to_contain_text("5 of 10")
    expect(row(2).get_by_role("progressbar")).to_have_attribute("aria-valuenow", "5")
    expect(row(3).get_by_role("link", name="Review new candidates")).to_have_attribute("href", "/admin/questions?job=3")
    expect(row(4)).to_contain_text("Partly ready")
    expect(row(4)).to_contain_text("Some parts could not be generated")
    expect(row(5)).to_contain_text("The AI did not answer.")
    expect(row(7)).to_contain_text("Cancelling")
    expect(row(7).get_by_role("button", name="Cancel request")).to_have_count(0)
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert_accessible(page, "AI requests")


def test_the_list_follows_the_work(page: Page) -> None:
    api = FakeApi([])
    page.clock.install()
    _open(page, api)
    expect(page.get_by_text("No requests yet")).to_be_visible()
    page.get_by_role("button", name="Generate", exact=True).click()
    expect(page.get_by_text("Your request is in the queue. You can leave this page.")).to_be_visible()
    expect(page.get_by_test_id("job-50")).to_contain_text("2 requests ahead of yours")
    api.jobs = [job(50, "running", done_count=5)]
    page.clock.run_for(5100)
    expect(page.get_by_test_id("job-50")).to_contain_text("5 of 10")
    api.jobs = [job(50, "completed", stored_count=10)]
    page.clock.run_for(5100)
    expect(page.get_by_test_id("job-50")).to_contain_text("Ready")


def test_a_lost_request_is_sent_again_with_the_same_key(page: Page) -> None:
    api = FakeApi([])
    api.lose_first = True
    _open(page, api)
    page.get_by_role("button", name="Generate", exact=True).click()
    expect(page.get_by_role("alert").first).to_be_visible()
    page.get_by_role("button", name="Generate", exact=True).click()
    expect(page.get_by_test_id("job-50")).to_be_visible()
    keys = [b["idempotency_key"] for p, b in api.sent if p.endswith("/generate")]
    assert len(keys) == 2 and keys[0] == keys[1]


def test_cancel_and_try_again(page: Page) -> None:
    api = FakeApi([job(2, "running", done_count=5)])
    _open(page, api)
    page.get_by_role("button", name="Cancel request").click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("What the AI has already used is still charged.")
    assert_accessible(page, "cancel request")
    dialog.get_by_role("button", name="Yes, cancel it").click()
    expect(page.get_by_test_id("job-2")).to_contain_text("Cancelled")
    page.get_by_role("button", name="Try again").click()
    expect(page.get_by_test_id("job-60")).to_contain_text("Waiting")
    assert [p for p, _ in api.sent] == [f"{BASE}/jobs/2/cancel", f"{BASE}/jobs/2/retry"]


def test_parts_of_a_chapter(page: Page) -> None:
    """US-136: finished parts are kept, and only the rest is made again."""
    parts = {"requested_count": 100, "parts_total": 5}
    api = FakeApi([
        job(1, "running", stored_count=40, done_count=45, parts_done=2, **parts),
        job(2, "completed", stored_count=60, partial=True, can_retry=True, parts_done=3,
            error="Part 4 of 5 (Chapter 2, Page 3) could not be made", **parts)])
    _open(page, api)
    row = page.get_by_test_id("job-1")
    expect(row).to_contain_text("45 of 100")
    expect(row).to_contain_text("2 of 5 parts done")
    row.get_by_role("button", name="Cancel request").click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("Questions of finished parts are kept.")
    dialog.get_by_role("button", name="Cancel", exact=True).click()
    row = page.get_by_test_id("job-2")
    expect(row).to_contain_text("60 of 100 stored")
    expect(row).to_contain_text("Part 4 of 5")
    row.get_by_role("button", name="Make the rest").click()
    expect(page.get_by_test_id("job-60")).to_contain_text("Waiting")
    assert [p for p, _ in api.sent] == [f"{BASE}/jobs/2/retry"]


def test_question_bank_shows_one_request(page: Page) -> None:
    api = FakeApi([])
    _open(page, api, "/admin/questions?job=3")
    expect(page.get_by_text("Only the questions of AI request #3 are shown.")).to_be_visible()
    page.get_by_role("button", name="Show all questions").click()
    expect(page.get_by_text("Only the questions of AI request")).to_have_count(0)
    searches = [b for p, b in api.sent if p.endswith("/search")]
    assert searches[0]["job_id"] == 3 and "job_id" not in searches[-1]


def test_questions_for_practice_are_never_hard(page: Page) -> None:
    """US-133"""
    api = FakeApi([])
    _open(page, api)
    level = page.get_by_label("Difficulty", exact=True)
    level.select_option("hard")
    page.get_by_label("Subject").fill("Operating Systems")
    page.get_by_label("For practice only").check()
    expect(level).to_have_value("medium")
    expect(level.locator("option")).to_have_text(["Easy", "Medium"])
    expect(page.get_by_text("Marked exams never use them.")).to_be_visible()
    page.get_by_label("Split by difficulty").check()
    expect(page.get_by_label("Hard %")).to_have_count(0)
    expect(page.get_by_text("Total: 100")).to_be_visible()
    assert_accessible(page, "AI questions for practice")
    # The shared library is not asked first: its questions are not for practice.
    page.get_by_role("button", name="Generate", exact=True).click()
    expect(page.get_by_test_id("job-50")).to_be_visible()
    body = next(b for p, b in api.sent if p.endswith("/generate"))
    assert body["for_practice"] is True
    assert body["difficulty_split"] == {"easy": 50, "medium": 50, "hard": 0}

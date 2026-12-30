"""US-41: a mix of question types and a difficulty split in one request.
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

# The request once the queue has worked on it.
JOB = {
    "id": 4, "status": "completed", "provider": "mock", "model": "mock-1", "is_global": False,
    "requested_count": 15, "stored_count": 15, "rejected_count": 0, "duplicate_count": 0,
    "done_count": 0, "error": None, "usage": None,
    "breakdown": {"by_type": {"single_mcq": 10, "numerical": 5},
                  "by_difficulty": {"easy": 6, "medium": 6, "hard": 3}}}


def _open(page: Page, posts: list[dict]) -> None:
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
            return route.fulfill(json=[])
        if path == "/institutions/7/library/stats":
            return route.fulfill(json={"reused_from_library": 0, "ai_generated": 0, "shared_to_library": 0})
        if path == "/institutions/7/library/matches":
            raise AssertionError("mixed requests skip the library check")
        if path == "/institutions/7/ai/jobs":
            return route.fulfill(json=[JOB])
        if path == "/institutions/7/ai/generate":
            posts.append(json.loads(req.post_data))
            return route.fulfill(status=202, json={**JOB, "status": "pending", "stored_count": 0, "breakdown": None, "ahead": 0, "can_cancel": True})
        route.fulfill(status=404, json={"detail": "Not found"})

    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", handle)
    page.goto(f"{BASE_URL}/admin/ai")


def test_mixed_request_with_difficulty_split(page: Page) -> None:
    posts: list[dict] = []
    _open(page, posts)
    page.get_by_label("Mix several question types").check()
    page.get_by_label("Split by difficulty").check()
    expect(page.get_by_test_id("mix-total")).to_have_text("Total: 15 of up to 50 questions")
    expect(page.get_by_label("Question type", exact=True)).to_have_count(0)
    page.get_by_label("Subject").fill("Thermodynamics")

    page.get_by_label("Hard %").fill("30")
    page.get_by_role("button", name="Generate", exact=True).click()
    expect(page.get_by_text("The difficulty split must add up to 100%").first).to_be_visible()
    assert posts == []
    page.get_by_label("Hard %").fill("20")
    assert_accessible(page, "mixed generate form")

    page.get_by_role("button", name="Generate", exact=True).click()
    expect(page.get_by_test_id("job-breakdown")).to_have_text(
        "By type: 10 single choice, 5 numerical · By difficulty: 6 easy, 6 medium, 3 hard")
    body = posts[0]
    assert body["mix"] == [{"question_type": "single_mcq", "count": 10}, {"question_type": "numerical", "count": 5}]
    assert body["difficulty_split"] == {"easy": 40, "medium": 40, "hard": 20}
    assert "question_type" not in body and "count" not in body


def test_mix_total_is_capped(page: Page) -> None:
    posts: list[dict] = []
    _open(page, posts)
    page.get_by_label("Mix several question types").check()
    page.get_by_label("Numerical").fill("45")
    expect(page.get_by_test_id("mix-total")).to_have_text("Total: 55 of up to 50 questions")
    page.get_by_role("button", name="Generate", exact=True).click()
    expect(page.get_by_text("A request can have up to 50 questions").first).to_be_visible()
    assert posts == []

"""Owner decision 2026-12-22: after release a student sees each question and
their own answer, never the correct answer. The API is a test double at /api."""
from __future__ import annotations

import os
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_dashboards import COLLEGE, PROFILE, _me

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")

RESULT = {
    "attempt_id": 77, "exam_id": 5, "exam_title": "OS Quiz 1", "attempt_no": 1,
    "total_marks": 4, "awarded_marks": 2,
    "questions": [
        {"version_id": 1, "type": "single_mcq", "text": "Which scheduler is preemptive?",
         "options": [{"id": 11, "text": "Round robin", "selected": True},
                     {"id": 12, "text": "FCFS", "selected": False}],
         "your_answer": None, "answered": True, "marks": 2, "awarded": 2, "correct": True},
        {"version_id": 2, "type": "numerical", "text": "Page size in KB for a 12-bit offset?",
         "options": [], "your_answer": "2", "answered": True, "marks": 2, "awarded": 0, "correct": False},
    ],
}


def test_result_shows_question_and_own_answer(page: Page) -> None:
    def handle(route) -> None:
        path = urlparse(route.request.url).path.removeprefix("/api")
        if path == "/auth/me":
            return route.fulfill(json=_me(["student"]))
        if path == "/institutions/7/profile":
            return route.fulfill(json=COLLEGE)
        if path == "/student/profile":
            return route.fulfill(json=PROFILE)
        if path == "/attempts/77/result":
            return route.fulfill(json=RESULT)
        route.fulfill(status=404, json={"detail": f"Unexpected {path}"})

    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", handle)
    page.goto(f"{BASE_URL}/student/results/77")

    answers = page.get_by_role("region", name="Your answers")
    expect(answers).to_contain_text("Which scheduler is preemptive?")
    expect(answers.locator("li").filter(has_text="Round robin")).to_contain_text("Your answer")
    expect(answers.locator("li").filter(has_text="FCFS")).not_to_contain_text("Your answer")
    expect(answers).to_contain_text("Your answer: 2")
    expect(answers).to_contain_text("Incorrect")
    expect(page.get_by_text("Correct answers and explanations are not shown.")).to_be_visible()
    assert_accessible(page, "student result")

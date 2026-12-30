"""US-106: practice tests have their own section on the student dashboard, can be
taken again, and their result shows the correct answers and explanations
(owner decision 2026-12-29). The API is a test double at /api."""
from __future__ import annotations

import os
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_dashboards import COLLEGE, INST, PROFILE, STUDENT_EXAMS, _me

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")

PRACTICE = {
    "id": 9, "institution_id": INST, "institution_name": "ABC Engineering", "title": "OS Unit 1 practice",
    "course_code": "CS301", "course_name": "Operating Systems", "offering_name": "CS301 Odd 2026 (A)",
    "exam_type": "Practice", "status": "live", "start_at": "2026-12-01T04:30:00Z", "end_at": "2027-01-30T04:30:00Z",
    "duration_minutes": 20, "attempt_limit": 1, "results_published": False, "practice": True, "can_start": True,
    "attempts": [{"id": 91, "attempt_no": 1, "status": "submitted", "started_at": "2026-12-20T04:31:00Z",
                  "submitted_at": "2026-12-20T04:45:00Z", "awarded_marks": 3, "total_marks": 4}],
}
RESULT = {
    "attempt_id": 91, "exam_id": 9, "exam_title": "OS Unit 1 practice", "practice": True, "attempt_no": 1,
    "total_marks": 4, "awarded_marks": 2,
    "questions": [
        {"version_id": 1, "type": "single_mcq", "text": "Which scheduler is preemptive?",
         "options": [{"id": 11, "text": "Round robin", "selected": False, "is_correct": True},
                     {"id": 12, "text": "FCFS", "selected": True, "is_correct": False}],
         "your_answer": None, "answered": True, "marks": 2, "awarded": 0, "correct": False,
         "correct_answer": None, "tolerance": None, "explanation": "Round robin interrupts on each time slice."},
        {"version_id": 2, "type": "numerical", "text": "Page size in KB for a 12-bit offset?",
         "options": [], "your_answer": "4", "answered": True, "marks": 2, "awarded": 2, "correct": True,
         "correct_answer": "4", "tolerance": "0", "explanation": None},
    ],
}


def _open(page: Page, path: str) -> list[str]:
    started: list[str] = []

    def handle(route) -> None:
        req = route.request
        path = urlparse(req.url).path.removeprefix("/api")
        if path == "/auth/me":
            return route.fulfill(json=_me(["student"]))
        if path == f"/institutions/{INST}/profile":
            return route.fulfill(json=COLLEGE)
        if path == "/student/profile":
            return route.fulfill(json=PROFILE)
        if path == "/student/exams":
            return route.fulfill(json=[*STUDENT_EXAMS, PRACTICE])
        if path == "/exams/9/attempts/start" and req.method == "POST":
            started.append(path)
            return route.fulfill(json={"id": 92})
        if path == "/attempts/91/result":
            return route.fulfill(json=RESULT)
        route.fulfill(status=404, json={"detail": f"Unexpected {req.method} {path}"})

    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", handle)
    page.goto(f"{BASE_URL}{path}")
    return started


def test_dashboard_lists_practice_separately(page: Page) -> None:
    started = _open(page, "/student")
    section = page.get_by_test_id("practice-section")
    expect(section.get_by_role("heading", name="Practice")).to_be_visible()
    expect(section).to_contain_text("OS Unit 1 practice")
    expect(section).to_contain_text("1 try")
    expect(section).to_contain_text("3/4")
    expect(section.get_by_role("link", name="View result of OS Unit 1 practice")).to_have_attribute(
        "href", "/student/results/91")
    expect(section.get_by_role("button", name="Practice again, OS Unit 1 practice")).to_have_text("Practice again")
    # Not among the marked exams.
    expect(page.locator(".dash-course").filter(has_text="OS Unit 1 practice")).to_have_count(0)
    assert_accessible(page, "student dashboard with practice tests")
    section.get_by_role("button", name="Practice again, OS Unit 1 practice").click()
    page.wait_for_url("**/student/attempts/92")
    assert started == ["/exams/9/attempts/start"]


def test_practice_result_shows_correct_answers_and_explanation(page: Page) -> None:
    _open(page, "/student/results/91")
    answers = page.get_by_role("region", name="Your answers")
    expect(answers.locator("li").filter(has_text="Round robin")).to_contain_text("Correct answer")
    expect(answers.locator("li").filter(has_text="FCFS")).to_contain_text("Your answer")
    expect(answers.locator("li").filter(has_text="FCFS")).not_to_contain_text("Correct answer")
    expect(answers).to_contain_text("Round robin interrupts on each time slice.")
    expect(answers).to_contain_text("Correct answer: 4")
    expect(page.get_by_text("This is a practice test, so the correct answers")).to_be_visible()
    assert_accessible(page, "practice result")

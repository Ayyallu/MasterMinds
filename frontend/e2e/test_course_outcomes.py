"""US-42: Course Outcomes, Bloom's levels on questions and AI requests, and CO /
Bloom coverage on an approved exam. The API is a test double at /api."""
from __future__ import annotations

import json
import os
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_platform_users import COLLEGE

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
INST = 7
COURSE = 31

FACULTY = {"id": 9, "full_name": "Fatima Faculty", "email": "fatima@demo.example.com", "is_super_admin": False,
           "roles": ["teacher"], "institution_ids": [INST], "hod_department_ids": [],
           "mfa_enabled": False, "mfa_setup_required": False}

OFFERING = {"id": 4, "name": "CS301 Odd 2026", "course_id": COURSE, "course_code": "CS301",
            "course_name": "Operating Systems", "course_type": "theory", "term_id": 1, "term_name": "Odd 2026",
            "registration_mode": "section", "is_legacy": False, "sections": [], "faculty": [{"id": 9, "full_name": "Fatima Faculty"}],
            "registered_count": 0, "exam_count": 0}

EXAM = {"id": 501, "title": "CIA-1 Operating Systems", "status": "approved", "department_id": None,
        "num_questions": 3, "duration_minutes": 30, "attempt_limit": 1, "randomize": True,
        "result_release_rule": "manual", "frozen": True, "start_at": None, "end_at": None, "timezone": "UTC",
        "course_offering_id": 4, "offering_name": "CS301 Odd 2026", "exam_type": "CIA-1", "weightage": 20,
        "class_group_id": None, "class_group_name": None, "results_published": False,
        "negative_marking": False, "distribution": [{"count": 3, "co_id": 1}]}

COVERAGE = {"exam_id": 501, "total_marks": 5, "questions": 3,
            "by_co": [{"co_id": 1, "code": "CO1", "description": "Explain processes", "questions": 2, "marks": 3, "percent": 60.0},
                      {"co_id": 2, "code": "CO2", "description": "Apply scheduling", "questions": 1, "marks": 2, "percent": 40.0}],
            "by_bloom": [{"level": b, "label": b.capitalize(), "questions": q, "marks": m, "percent": p}
                         for b, q, m, p in [("remember", 2, 3, 60.0), ("understand", 0, 0, 0.0), ("apply", 1, 2, 40.0),
                                            ("analyze", 0, 0, 0.0), ("evaluate", 0, 0, 0.0), ("create", 0, 0, 0.0)]]}

# The request once the queue has worked on it.
JOB = {
    "id": 4, "status": "completed", "provider": "mock", "model": "mock-1", "is_global": False,
    "requested_count": 6, "stored_count": 6, "rejected_count": 0, "duplicate_count": 0,
    "done_count": 0, "error": None, "usage": None,
    "breakdown": {"by_type": {"single_mcq": 6}, "by_difficulty": {"medium": 6},
                  "by_bloom": {"remember": 3, "apply": 3}, "by_co": {"CO1": 6}}}


def _question(vid: int, co_id: int, co_code: str, bloom: str) -> dict:
    return {"question_id": vid, "version_id": vid, "version_no": 1, "type": "single_mcq", "text": f"Question {vid}",
            "explanation": None, "difficulty": "easy", "marks": 1, "status": "draft",
            "options": [{"id": vid * 10, "text": "Yes", "order_index": 0, "is_correct": True},
                        {"id": vid * 10 + 1, "text": "No", "order_index": 1, "is_correct": False}],
            "numerical_answer": None, "numerical_tolerance": None, "topics": [], "ai_generated": False,
            "bloom_level": bloom, "co_id": co_id, "co_code": co_code, "course_id": COURSE}


class FakeApi:
    def __init__(self) -> None:
        self.outcomes = [
            {"id": 1, "course_id": COURSE, "code": "CO1", "description": "Explain processes", "question_count": 2},
            {"id": 2, "course_id": COURSE, "code": "CO2", "description": "Apply scheduling", "question_count": 1},
        ]
        self.calls: list[tuple[str, str, dict | None]] = []

    def handle(self, route) -> None:
        req = route.request
        path = urlparse(req.url).path.removeprefix("/api")
        body = json.loads(req.post_data) if req.post_data else None
        if req.method != "GET":
            self.calls.append((req.method, path, body))
        base = f"/institutions/{INST}"
        if path == "/auth/me":
            return route.fulfill(json=FACULTY)
        if path == f"{base}/profile":
            return route.fulfill(json=COLLEGE)
        if path == "/ai/status":
            return route.fulfill(json={"provider": "mock", "model": "mock-1", "configured": True})
        if path == f"{base}/offerings":
            return route.fulfill(json=[OFFERING])
        if path == f"{base}/offerings/4":
            return route.fulfill(json={**OFFERING, "students": []})
        if path == f"{base}/offerings/4/practice":
            return route.fulfill(json={"available": 3, "students": 2, "answered": 10, "right": 7, "most_wrong": [
                {"question_id": 8, "text": "What is a page fault?", "answered": 4, "wrong": 3}]})
        if path == f"{base}/offerings/4/internal-marks":
            return route.fulfill(json={"offering_id": 4, "course_code": "CS301", "internal_max": "0",
                                       "exams": [], "not_counted": [], "rows": []})
        if path == f"{base}/courses/{COURSE}/outcomes":
            if req.method == "POST":
                new = {"id": 3, "course_id": COURSE, "code": body["code"].upper(), "description": body["description"],
                       "question_count": 0}
                self.outcomes.append(new)
                return route.fulfill(status=201, json=new)
            return route.fulfill(json={"course_id": COURSE, "course_code": "CS301", "course_name": "Operating Systems",
                                       "can_manage": True, "outcomes": self.outcomes})
        if path == f"{base}/questions" and req.method == "POST":
            return route.fulfill(status=201, json={"question_id": 70, "version_id": 70, "status": "draft"})
        if path == f"{base}/questions/search":
            return route.fulfill(json=[_question(70, 2, "CO2", "apply")])
        if path == f"{base}/versions/70/tags" and req.method == "PUT":
            return route.fulfill(json=_question(70, body["co_id"], "CO1", body["bloom_level"]))
        if path == f"{base}/library/stats":
            return route.fulfill(json={"reused_from_library": 0, "ai_generated": 0, "shared_to_library": 0})
        if path == f"{base}/ai/jobs":
            return route.fulfill(json=[JOB])
        if path == f"{base}/ai/generate":
            return route.fulfill(status=202, json={**JOB, "status": "pending", "stored_count": 0, "breakdown": None, "ahead": 0, "can_cancel": True})
        if path == f"{base}/exams/501":
            return route.fulfill(json=EXAM)
        if path == f"{base}/exams/501/preview":
            return route.fulfill(json=[_question(80, 1, "CO1", None)])
        if path == f"{base}/exams/501/coverage":
            return route.fulfill(json=COVERAGE)
        if req.method == "GET" and path.startswith(f"{base}/"):
            return route.fulfill(json=[])
        route.fulfill(status=404, json={"detail": f"Unexpected {req.method} {path}"})


def _open(page: Page, api: FakeApi, path: str) -> None:
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}{path}")


def test_faculty_define_course_outcomes(page: Page) -> None:
    api = FakeApi()
    _open(page, api, "/admin/courses")
    page.get_by_role("button", name="Open CS301").click()
    expect(page.get_by_text("Course outcomes: CS301")).to_be_visible()
    expect(page.get_by_role("cell", name="Explain processes")).to_be_visible()
    # US-124: how much the students practise, never who.
    expect(page.get_by_text("70%")).to_be_visible()
    expect(page.get_by_text("3 of 4 wrong")).to_be_visible()
    page.get_by_role("button", name="Add outcome").click()
    page.get_by_label("Code").fill("co3")
    page.get_by_label("Description").fill("Analyse deadlock conditions")
    assert_accessible(page, "add course outcome dialog")
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_text("CO3 saved.")).to_be_visible()
    expect(page.get_by_role("cell", name="Analyse deadlock conditions")).to_be_visible()
    assert ("POST", f"/institutions/{INST}/courses/{COURSE}/outcomes",
            {"code": "co3", "description": "Analyse deadlock conditions"}) in api.calls


def test_manual_question_with_course_co_and_bloom(page: Page) -> None:
    api = FakeApi()
    _open(page, api, "/admin/questions")
    page.get_by_role("button", name="New question").click()
    page.get_by_label("Course", exact=True).select_option(label="CS301 - Operating Systems")
    page.get_by_label("Course outcome", exact=True).select_option(label="CO2: Apply scheduling")
    page.get_by_label("Bloom's level", exact=True).select_option(label="Apply")
    page.get_by_label("Topic").fill("CPU scheduling, Round robin")
    page.get_by_label("Question text").fill("Which policy is pre-emptive?")
    page.get_by_label("Option 1 text").fill("Round robin")
    page.get_by_label("Option 2 text").fill("FCFS")
    assert_accessible(page, "question form with course outcome")
    page.get_by_role("button", name="Create question").click()
    expect(page.get_by_text("Question created as draft.")).to_be_visible()
    post = next(b for m, p, b in api.calls if p == f"/institutions/{INST}/questions")
    assert (post["course_id"], post["co_id"], post["bloom_level"]) == (COURSE, 2, "apply")
    assert post["topics"] == ["CPU scheduling", "Round robin"]

    # The search result shows the tags; the author retags the draft.
    expect(page.get_by_text("Bloom: Apply")).to_be_visible()
    page.get_by_role("button", name="Tags").click()
    page.get_by_label("Tag Bloom's level").select_option(label="Remember")
    page.get_by_label("Tag course outcome").select_option(label="CO1: Explain processes")
    page.get_by_role("button", name="Save tags").click()
    expect(page.get_by_text("Tags saved.")).to_be_visible()
    expect(page.get_by_text("Bloom: Remember")).to_be_visible()
    assert ("PUT", f"/institutions/{INST}/versions/70/tags", {"bloom_level": "remember", "co_id": 1}) in api.calls


def test_ai_request_limited_to_some_outcomes(page: Page) -> None:
    api = FakeApi()
    _open(page, api, "/admin/ai")
    page.get_by_label("Course", exact=True).select_option(label="CS301 - Operating Systems")
    expect(page.get_by_label("CO1: Explain processes")).to_be_checked()
    page.get_by_label("CO2: Apply scheduling").uncheck()
    page.get_by_role("button", name="Generate", exact=True).click()
    expect(page.get_by_test_id("job-tags")).to_have_text("By outcome: 6 CO1 · By Bloom's level: 3 Remember, 3 Apply")
    post = next(b for m, p, b in api.calls if p.endswith("/ai/generate"))
    assert post["course_id"] == COURSE and post["co_ids"] == [1]


def test_exam_preview_shows_co_and_bloom_coverage(page: Page) -> None:
    api = FakeApi()
    _open(page, api, "/admin/exams/501")
    page.get_by_role("button", name="Load preview").click()
    coverage = page.get_by_test_id("exam-coverage")
    expect(coverage.get_by_role("heading", name="Coverage (5 marks)")).to_be_visible()
    expect(coverage.get_by_role("row", name="CO1 2 3 60%")).to_be_visible()
    expect(coverage.get_by_role("row", name="Apply 1 2 40%")).to_be_visible()
    assert_accessible(page, "exam coverage")

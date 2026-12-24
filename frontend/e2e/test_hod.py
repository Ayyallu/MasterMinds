"""US-33: College Admin makes a faculty member Head of a Department; the HoD sees
Approve only on exams of their department. The API is a test double at /api."""
from __future__ import annotations

import json
import os
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_platform_users import COLLEGE

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
INST = 91
CSE, ECE = 7, 8


def _exam(exam_id: int, dept: int) -> dict:
    return {"id": exam_id, "title": f"Exam {exam_id}", "status": "awaiting_approval", "department_id": dept,
            "num_questions": 0, "duration_minutes": 30, "attempt_limit": 1, "randomize": True,
            "result_release_rule": "manual", "frozen": False, "start_at": None, "end_at": None, "timezone": "UTC",
            "course_offering_id": 3, "offering_name": "CS401 Odd 2026", "exam_type": "CIA-1", "weightage": 20,
            "class_group_id": None, "class_group_name": None, "results_published": False,
            "negative_marking": False, "distribution": [{"type": "single_mcq", "count": 2}]}


def _question(vid: int, text: str, can_review: bool) -> dict:
    return {"question_id": vid, "version_id": vid, "version_no": 1, "type": "single_mcq", "text": text,
            "explanation": None, "difficulty": "medium", "marks": 1, "status": "in_review",
            "options": [{"id": vid * 10, "text": "A", "is_correct": True}], "numerical_answer": None,
            "numerical_tolerance": None, "can_review": can_review}


class FakeApi:
    def __init__(self, me: dict) -> None:
        self.me = me
        self.depts = [{"id": CSE, "name": "CSE", "code": "CSE", "hod_user_id": None},
                      {"id": ECE, "name": "ECE", "code": "ECE", "hod_user_id": None}]
        self.puts: list[tuple[str, dict]] = []
        self.posts: list[str] = []
        self.bodies: list[dict] = []

    def handle(self, route) -> None:
        req = route.request
        path = urlparse(req.url).path.removeprefix("/api")
        if path == "/auth/me":
            return route.fulfill(json=self.me)
        if path == f"/institutions/{INST}/profile":
            return route.fulfill(json={**COLLEGE, "id": INST})
        if path == f"/institutions/{INST}/departments":
            return route.fulfill(json=self.depts)
        if path == f"/institutions/{INST}/members":
            return route.fulfill(json=[{"user_id": 30, "full_name": "Dr. Iyer", "email": "iyer@demo.example.com",
                                        "roles": ["teacher"], "status": "active"}])
        if path.startswith(f"/institutions/{INST}/departments/") and path.endswith("/hod") and req.method == "PUT":
            did = int(path.split("/")[-2])
            body = json.loads(req.post_data)
            self.puts.append((path, body))
            for d in self.depts:
                if d["id"] == did:
                    d["hod_user_id"] = body["user_id"]
                    return route.fulfill(json=d)
        if path == f"/institutions/{INST}/exams/501":
            return route.fulfill(json=_exam(501, CSE))
        if path == f"/institutions/{INST}/exams/502":
            return route.fulfill(json=_exam(502, ECE))
        if path == f"/institutions/{INST}/questions/search" and req.method == "POST":
            return route.fulfill(json=[_question(901, "Paging question", True), _question(902, "Antenna question", False)])
        if path == f"/institutions/{INST}/versions/901/review" and req.method == "POST":
            self.posts.append(path + "?" + urlparse(req.url).query)
            self.bodies.append(json.loads(req.post_data) if req.post_data else {})
            approved = "approve=true" in req.url
            return route.fulfill(json={"version_id": 901, "status": "approved" if approved else "rejected"})
        if path == f"/institutions/{INST}/exams/501/reject" and req.method == "POST":
            self.posts.append(path)
            self.bodies.append(json.loads(req.post_data))
            return route.fulfill(json={**_exam(501, CSE), "status": "draft",
                                       "rejection_reason": self.bodies[-1]["reason"],
                                       "rejected_at": "2026-12-22T10:00:00Z"})
        if path == f"/institutions/{INST}/exams/501/approve" and req.method == "POST":
            self.posts.append(path)
            return route.fulfill(json={**_exam(501, CSE), "status": "approved"})
        if req.method == "GET" and path.startswith(f"/institutions/{INST}/"):
            return route.fulfill(json=[])
        route.fulfill(status=404, json={"detail": f"Unexpected {req.method} {path}"})


ADMIN = {"id": 5, "full_name": "Asha Admin", "email": "asha@demo.example.com", "is_super_admin": False,
         "roles": ["institution_admin"], "institution_ids": [INST], "hod_department_ids": [],
         "mfa_enabled": False, "mfa_setup_required": False}
HOD = {"id": 30, "full_name": "Dr. Iyer", "email": "iyer@demo.example.com", "is_super_admin": False,
       "roles": ["teacher"], "institution_ids": [INST], "hod_department_ids": [CSE],
       "mfa_enabled": False, "mfa_setup_required": False}


def _open(page: Page, api: FakeApi, path: str) -> None:
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}{path}")


def test_admin_assigns_head_of_department(page: Page) -> None:
    api = FakeApi(ADMIN)
    _open(page, api, "/admin/academic")
    page.get_by_role("tab", name="Study years, departments & courses").click()
    select = page.get_by_label("Head of CSE")
    expect(select).to_have_value("")
    select.select_option(label="Dr. Iyer (iyer@demo.example.com)")
    expect(page.get_by_text("Head of CSE updated.")).to_be_visible()
    assert api.puts == [(f"/institutions/{INST}/departments/{CSE}/hod", {"user_id": 30})]
    expect(page.get_by_label("Head of CSE")).to_have_value("30")
    expect(page.get_by_label("Head of ECE")).to_have_value("")
    assert_accessible(page, "heads of department panel")


def test_hod_sees_approve_only_for_own_department(page: Page) -> None:
    api = FakeApi(HOD)
    _open(page, api, "/admin/exams/502")
    expect(page.get_by_role("heading", name="Exam 502")).to_be_visible()
    expect(page.get_by_role("button", name="Approve")).to_have_count(0)
    page.goto(f"{BASE_URL}/admin/exams/501")
    expect(page.get_by_role("heading", name="Exam 501")).to_be_visible()
    page.get_by_role("button", name="Approve").click()
    expect(page.get_by_text("Exam approved.")).to_be_visible()
    assert api.posts == [f"/institutions/{INST}/exams/501/approve"]
    # Scheduling stays with the College Admin.
    expect(page.get_by_role("button", name="Schedule")).to_have_count(0)


def test_hod_reviews_questions_of_own_department(page: Page) -> None:
    """Owner decision 2026-12-22: the server marks which questions an HoD may review."""
    api = FakeApi(HOD)
    _open(page, api, "/admin/questions")
    page.get_by_role("button", name="Search", exact=True).click()
    expect(page.get_by_text("Paging question")).to_be_visible()
    expect(page.get_by_text("Antenna question")).to_be_visible()
    # Only the question of the HoD's own department offers Approve.
    expect(page.get_by_role("button", name="Approve")).to_have_count(1)
    with page.expect_response(lambda r: "/versions/901/review" in r.url):
        page.get_by_role("button", name="Approve").click()
    assert api.posts == [f"/institutions/{INST}/versions/901/review?approve=true"]


def test_send_back_asks_for_a_reason(page: Page) -> None:
    """Gap #3: exams and questions are sent back with a reason the author sees."""
    api = FakeApi(HOD)
    _open(page, api, "/admin/exams/501")
    page.get_by_role("button", name="Reject").click()
    dialog = page.get_by_role("dialog")
    send = dialog.get_by_role("button", name="Send back")
    expect(send).to_be_disabled()
    dialog.get_by_label("Reason").fill("Add questions on CO2")
    send.click()
    expect(page.get_by_text("Sent back: Add questions on CO2")).to_be_visible()
    assert api.bodies == [{"reason": "Add questions on CO2"}]

    page.goto(f"{BASE_URL}/admin/questions")
    page.get_by_role("button", name="Search", exact=True).click()
    page.get_by_role("button", name="Reject").click()
    page.get_by_role("dialog").get_by_label("Reason").fill("Two options are correct")
    with page.expect_response(lambda r: "/versions/901/review" in r.url):
        page.get_by_role("dialog").get_by_role("button", name="Send back").click()
    assert api.posts[-1].endswith("review?approve=false") and api.bodies[-1] == {"reason": "Two options are correct"}


def test_author_sees_why_a_question_was_sent_back(page: Page) -> None:
    api = FakeApi(HOD)
    rejected = {**_question(903, "Clock question", False), "status": "rejected", "review_note": "Fix the units"}
    orig = api.handle

    def handle(route) -> None:
        if urlparse(route.request.url).path.endswith("/questions/search"):
            return route.fulfill(json=[rejected])
        orig(route)

    api.handle = handle  # type: ignore[method-assign]
    _open(page, api, "/admin/questions")
    page.get_by_role("button", name="Search", exact=True).click()
    expect(page.get_by_text("Sent back: Fix the units")).to_be_visible()
    assert_accessible(page, "question sent back note")

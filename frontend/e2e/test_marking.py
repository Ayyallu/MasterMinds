"""US-11: "Needs marking" on the results screen and the marking screen.
API is a test double at /api."""
from __future__ import annotations

import os
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
INST = 95
EXAM = 16
REPORT = {
    "exam_id": EXAM, "exam_title": "OS CIA-2", "exam_status": "closed", "results_published": False,
    "participants": 1, "completed": 1, "score_distribution": [2], "held": True, "expected": 1,
    "needs_marking": 2, "has_descriptive": True, "absentees": [],
    "rows": [
        {"student_user_id": 2, "student_name": "Bala", "register_number": "23CS002", "attempt_id": 1,
         "attempt_no": 1, "status": "submitted", "awarded_marks": 2, "total_marks": 17, "corrected": False,
         "needs_marking": 2},
    ],
}


def _queue(marked: bool) -> dict:
    return {
        "exam_id": EXAM, "exam_title": "OS CIA-2", "exam_status": "closed", "results_published": False,
        "needs_marking": 1 if marked else 2,
        "questions": [
            {"no": 2, "version_id": 21, "type": "short_answer", "text": "Define a process.", "marks": 5,
             "model_answer": "A program in execution.", "needs_marking": 0 if marked else 1,
             "answers": [{"attempt_id": 1, "attempt_no": 1, "student_user_id": 2, "student_name": "Bala",
                          "register_number": "23CS002", "answer": "A running program",
                          "marks_awarded": 4 if marked else None, "comment": "Good" if marked else None,
                          "marked_by_name": "Asha Admin" if marked else None, "marked_at": None,
                          "corrected": False}]},
            {"no": 3, "version_id": 22, "type": "essay", "text": "Discuss scheduling.", "marks": 10,
             "model_answer": None, "needs_marking": 1,
             "answers": [{"attempt_id": 1, "attempt_no": 1, "student_user_id": 2, "student_name": "Bala",
                          "register_number": "23CS002", "answer": "Round robin and more",
                          "marks_awarded": None, "comment": None, "marked_by_name": None, "marked_at": None,
                          "corrected": False}]},
        ],
    }


def _handler(saved: list):
    def handle(route) -> None:
        path = urlparse(route.request.url).path.removeprefix("/api")
        if path == "/auth/me":
            return route.fulfill(json={
                "id": 5, "full_name": "Asha Admin", "email": "staff@demo.example.com", "is_super_admin": False,
                "roles": ["institution_admin"], "institution_ids": [INST], "mfa_enabled": False,
                "mfa_setup_required": False})
        if path == f"/institutions/{INST}/exams":
            return route.fulfill(json=[{"id": EXAM, "title": "OS CIA-2", "status": "closed",
                                        "class_group_name": None, "results_published": False}])
        if path == f"/institutions/{INST}/exams/{EXAM}/report":
            return route.fulfill(json=REPORT)
        if path == f"/institutions/{INST}/exams/{EXAM}/analysis":
            return route.fulfill(status=409, json={"detail": "not needed"})
        if path == f"/institutions/{INST}/exams/{EXAM}/marking":
            return route.fulfill(json=_queue(bool(saved)))
        if path == f"/institutions/{INST}/attempts/1/marks/21" and route.request.method == "PUT":
            saved.append(route.request.post_data_json)
            return route.fulfill(json={"attempt_id": 1, "version_id": 21, "marks_awarded": 4, "comment": "Good",
                                       "changed": True, "awarded_marks": 6, "total_marks": 17,
                                       "score_version": 2, "needs_marking": 1})
        route.fulfill(status=404, json={"detail": f"Unexpected {path}"})
    return handle


def _open(page: Page, url: str, saved: list) -> None:
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", _handler(saved))
    page.goto(url)


def test_results_show_needs_marking(page: Page) -> None:
    _open(page, f"{BASE_URL}/admin/results?exam={EXAM}", [])
    expect(page.get_by_text("2 answers still need marking")).to_be_visible()
    expect(page.get_by_role("row").filter(has_text="Bala")).to_contain_text("2 to mark")
    expect(page.get_by_role("link", name="Mark answers")).to_have_attribute(
        "href", f"/admin/results/marking?exam={EXAM}")


def test_mark_an_answer_then_go_to_the_next(page: Page) -> None:
    saved: list = []
    _open(page, f"{BASE_URL}/admin/results/marking?exam={EXAM}", saved)
    expect(page.get_by_text("Define a process.")).to_be_visible()
    expect(page.get_by_text("A running program")).to_be_visible()
    page.get_by_text("Model answer (staff only)").click()
    expect(page.get_by_text("A program in execution.")).to_be_visible()
    page.get_by_label("Marks (0 to 5)").fill("6")
    expect(page.get_by_text("Enter a whole number from 0 to 5")).to_be_visible()
    expect(page.get_by_role("button", name="Save and next")).to_be_disabled()
    page.get_by_label("Marks (0 to 5)").fill("4")
    page.get_by_label("Comment for the student (optional)").fill("Good")
    page.get_by_role("button", name="Save and next").click()
    expect(page.get_by_text("Discuss scheduling.")).to_be_visible()
    assert saved == [{"marks": 4, "comment": "Good"}]
    expect(page.get_by_text("1 answer still needs marking.")).to_be_visible()

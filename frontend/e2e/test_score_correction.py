"""US-09: Institution Admin corrects one student's score from the results
screen with a required reason; teachers get no Correct score action.
API is a test double at /api."""
from __future__ import annotations

import json
import os
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
INST = 91
EXAM = 12


class FakeApi:
    def __init__(self, role: str) -> None:
        self.role = role
        self.corrections: list[dict] = []
        self.rows = [
            {"attempt_id": 701, "student_user_id": 31, "student_name": "Ravi Kumar", "register_number": "R-01",
             "attempt_no": 1, "status": "submitted", "awarded_marks": 6, "total_marks": 10, "corrected": False},
            {"attempt_id": 702, "student_user_id": 32, "student_name": "Meena Das", "register_number": "R-02",
             "attempt_no": 1, "status": "submitted", "awarded_marks": 9, "total_marks": 10, "corrected": False},
        ]
        self.history = [
            {"score_version": 1, "kind": "automatic", "previous_marks": None, "awarded_marks": 6, "total_marks": 10,
             "reason": None, "by_user_id": 5, "by_name": "Asha Admin", "at": "2026-12-10T04:30:00+00:00"},
        ]

    def handle(self, route) -> None:
        req = route.request
        path = urlparse(req.url).path.removeprefix("/api")
        if path == "/auth/me":
            return route.fulfill(json={
                "id": 5, "full_name": "Asha Admin", "email": "staff@demo.example.com", "is_super_admin": False,
                "roles": [self.role], "institution_ids": [INST], "mfa_enabled": False, "mfa_setup_required": False,
            })
        if path == f"/institutions/{INST}/exams":
            return route.fulfill(json=[{"id": EXAM, "title": "Algebra unit test", "status": "closed",
                                        "class_group_name": "8-A", "results_published": True}])
        if path == f"/institutions/{INST}/exams/{EXAM}/report":
            return route.fulfill(json={
                "exam_id": EXAM, "exam_title": "Algebra unit test", "exam_status": "closed",
                "results_published": True, "participants": 2, "completed": 2,
                "score_distribution": [r["awarded_marks"] for r in self.rows], "rows": self.rows,
            })
        if path == f"/institutions/{INST}/attempts/701/correct" and req.method == "POST":
            body = json.loads(req.post_data or "{}")
            self.corrections.append(body)
            if not str(body.get("reason", "")).strip():
                return route.fulfill(status=422, json={"detail": "A reason is required"})
            self.history.append({
                "score_version": 2, "kind": "correction", "previous_marks": 6, "awarded_marks": body["awarded_marks"],
                "total_marks": 10, "reason": body["reason"], "by_user_id": 5, "by_name": "Asha Admin",
                "at": "2026-12-11T05:00:00+00:00",
            })
            self.rows[0].update(awarded_marks=body["awarded_marks"], corrected=True)
            return route.fulfill(json={"attempt_id": 701, "awarded_marks": body["awarded_marks"], "score_version": 2})
        if path == f"/institutions/{INST}/attempts/701/score-history":
            return route.fulfill(json={"attempt_id": 701, "exam_id": EXAM, "time_zone": "Asia/Kolkata",
                                       "entries": self.history})
        route.fulfill(status=404, json={"detail": f"Unexpected {req.method} {path}"})


def _open(page: Page, api: FakeApi) -> None:
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}/admin/results?exam={EXAM}")
    expect(page.get_by_text("Per-student results")).to_be_visible()


def test_admin_corrects_score_with_reason_and_sees_history(page: Page) -> None:
    api = FakeApi("institution_admin")
    _open(page, api)
    row = page.get_by_role("row").filter(has_text="Ravi Kumar")
    expect(row.get_by_text("Corrected")).to_have_count(0)

    row.get_by_role("button", name="Correct score for Ravi Kumar").click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("Current score: 6 / 10")
    dialog.get_by_label("New score").fill("8")

    # Saving without a reason is blocked in the browser; nothing is sent.
    dialog.get_by_label("Reason").fill("   ")
    dialog.get_by_role("button", name="Save correction").click()
    expect(dialog.get_by_text("A reason is required")).to_be_visible()
    assert api.corrections == []

    # Out-of-range scores are refused too.
    dialog.get_by_label("New score").fill("11")
    dialog.get_by_label("Reason").fill("Q3 answer key was wrong")
    dialog.get_by_role("button", name="Save correction").click()
    expect(dialog.get_by_text("Enter a whole number from 0 to 10.")).to_be_visible()
    assert api.corrections == []

    dialog.get_by_label("New score").fill("8")
    dialog.get_by_role("button", name="Save correction").click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    assert api.corrections == [{"awarded_marks": 8, "reason": "Q3 answer key was wrong"}]

    row = page.get_by_role("row").filter(has_text="Ravi Kumar")
    expect(row).to_contain_text("80%")
    expect(row.get_by_text("Corrected")).to_be_visible()
    # Only the corrected row is badged.
    expect(page.get_by_role("row").filter(has_text="Meena Das").get_by_text("Corrected")).to_have_count(0)

    row.get_by_role("button", name="Score history for Ravi Kumar").click()
    history = page.get_by_role("dialog")
    correction = history.get_by_role("row").filter(has_text="Correction")
    expect(correction).to_contain_text("6 → 8 / 10")
    expect(correction).to_contain_text("Q3 answer key was wrong")
    expect(correction).to_contain_text("Asha Admin")
    expect(correction).to_contain_text("10:30")  # 05:00 UTC shown in Asia/Kolkata
    expect(history.get_by_role("row").filter(has_text="Automatic")).to_contain_text("6 / 10")


def test_cancel_sends_nothing(page: Page) -> None:
    api = FakeApi("institution_admin")
    _open(page, api)
    page.get_by_role("button", name="Correct score for Ravi Kumar").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("button", name="Cancel").click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    assert api.corrections == []


def test_teacher_sees_no_correct_score_action(page: Page) -> None:
    api = FakeApi("teacher")
    _open(page, api)
    expect(page.get_by_role("row").filter(has_text="Ravi Kumar")).to_be_visible()
    expect(page.get_by_role("button", name="Correct score for Ravi Kumar")).to_have_count(0)
    expect(page.get_by_role("button", name="Correct score", exact=False)).to_have_count(0)
    # History stays readable for assigned teachers.
    expect(page.get_by_role("button", name="Score history for Ravi Kumar")).to_be_visible()

"""US-18 (gap #10): the exam screen records leaving the tab; College Admins see
counts and a timeline on the results screen. API is a test double at /api."""
from __future__ import annotations

import os
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

from test_exam_mobile import _attempt

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
INST = 95
EXAM = 16

SET_VISIBILITY = """(state) => {
  Object.defineProperty(document, 'visibilityState', { get: () => state, configurable: true });
  document.dispatchEvent(new Event('visibilitychange'));
}"""
ADVANCE_CLOCK = """(ms) => { const real = Date.now.bind(Date); Date.now = () => real() + ms; }"""


def test_leaving_the_exam_tab_is_reported(page: Page) -> None:
    posted: list[dict] = []

    def handle(route) -> None:
        req = route.request
        path = urlparse(req.url).path.removeprefix("/api")
        if path == "/attempts/701" and req.method == "GET":
            return route.fulfill(json=_attempt())
        if path == "/attempts/701/integrity-events":
            posted.extend(req.post_data_json["events"])
            return route.fulfill(json={"accepted": len(req.post_data_json["events"])})
        route.fulfill(status=404, json={"detail": f"Unexpected {req.method} {path}"})

    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", handle)
    page.goto(f"{BASE_URL}/student/attempts/701")
    expect(page.get_by_text("Question 1 of 40")).to_be_visible()

    # A one-second switch is not recorded.
    page.evaluate(SET_VISIBILITY, "hidden")
    page.evaluate(ADVANCE_CLOCK, 1000)
    page.evaluate(SET_VISIBILITY, "visible")
    # A five-second switch is.
    page.evaluate(SET_VISIBILITY, "hidden")
    page.evaluate(ADVANCE_CLOCK, 5000)
    page.evaluate(SET_VISIBILITY, "visible")
    page.wait_for_function("() => !localStorage.getItem('mm_integrity_701')")
    assert len(posted) == 1
    assert posted[0]["duration_seconds"] == 5 and len(posted[0]["client_event_id"]) >= 8


REPORT = {
    "exam_id": EXAM, "exam_title": "OS CIA-1", "exam_status": "closed", "results_published": False,
    "participants": 1, "completed": 1, "score_distribution": [7], "held": True, "expected": 1, "absentees": [],
    "integrity_visible": True,
    "rows": [{"student_user_id": 2, "student_name": "Bala", "register_number": "23CS002", "attempt_id": 41,
              "attempt_no": 1, "status": "submitted", "awarded_marks": 7, "total_marks": 10, "corrected": False,
              "integrity_events": 2}],
}
TIMELINE = {
    "attempt_id": 41, "exam_id": EXAM, "student_user_id": 2, "student_name": "Bala", "register_number": "23CS002",
    "started_at": "2026-12-20T04:30:00+00:00", "submitted_at": "2026-12-20T05:10:00+00:00",
    "left_tab_count": 2, "left_tab_seconds": 75, "devices": 1,
    "events": [
        {"kind": "device", "at": "2026-12-20T04:30:01+00:00", "duration_seconds": None, "ip": "203.0.113.7", "user_agent": "Firefox"},
        {"kind": "left_tab", "at": "2026-12-20T04:40:00+00:00", "duration_seconds": 70, "ip": None, "user_agent": None},
        {"kind": "left_tab", "at": "2026-12-20T04:50:00+00:00", "duration_seconds": 5, "ip": None, "user_agent": None},
    ],
}


def test_admin_opens_the_integrity_timeline(page: Page) -> None:
    def handle(route) -> None:
        path = urlparse(route.request.url).path.removeprefix("/api")
        if path == "/auth/me":
            return route.fulfill(json={
                "id": 5, "full_name": "Asha Admin", "email": "staff@demo.example.com", "is_super_admin": False,
                "roles": ["institution_admin"], "institution_ids": [INST], "mfa_enabled": False, "mfa_setup_required": False})
        if path == f"/institutions/{INST}/exams":
            return route.fulfill(json=[{"id": EXAM, "title": "OS CIA-1", "status": "closed",
                                        "class_group_name": None, "results_published": False}])
        if path == f"/institutions/{INST}/exams/{EXAM}/report":
            return route.fulfill(json=REPORT)
        if path == f"/institutions/{INST}/attempts/41/integrity":
            return route.fulfill(json=TIMELINE)
        route.fulfill(status=409, json={"detail": "not needed"})

    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", handle)
    page.goto(f"{BASE_URL}/admin/results?exam={EXAM}")
    page.get_by_role("button", name="Integrity timeline for Bala").click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("Left the exam tab 2 time(s), 1 min 15 s in total. Devices used: 1.")
    expect(dialog.get_by_role("row").filter(has_text="203.0.113.7")).to_contain_text("Firefox")
    expect(dialog.get_by_role("row").filter(has_text="1 min 10 s")).to_contain_text("Left the exam tab")


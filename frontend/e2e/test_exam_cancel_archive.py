"""US-02: Institution Admin cancels a scheduled exam and archives a published one.

Runs against a deterministic API test double, so no demo data is touched.
"""
from __future__ import annotations

import os
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import Page, expect

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
INSTITUTION_ID = 77
CORS = {
    "access-control-allow-origin": BASE_URL,
    "access-control-allow-credentials": "true",
    "access-control-allow-headers": "authorization,content-type",
    "access-control-allow-methods": "GET,POST,PUT,OPTIONS",
}


def _exam(exam_id: int, status: str) -> dict:
    return {
        "id": exam_id, "title": f"Exam {exam_id}", "status": status,
        "num_questions": 2, "duration_minutes": 30, "attempt_limit": 1,
        "randomize": True, "negative_marking": False, "result_release_rule": "manual",
        "frozen": status != "draft", "class_group_id": 5, "class_group_name": "Class-A",
        "results_published": status in {"published", "archived"},
        "distribution": [{"type": "single_mcq", "count": 2}],
        "start_at": "2034-01-01T09:00:00Z", "end_at": "2034-01-01T10:00:00Z",
        "timezone": "UTC",
    }


class FakeApi:
    def __init__(self) -> None:
        self.exams = {1: _exam(1, "scheduled"), 2: _exam(2, "published"), 3: _exam(3, "archived")}
        self.cancel_bodies: list[dict] = []
        self.archived: list[int] = []

    def handle(self, route) -> None:
        request = route.request
        path, method = urlparse(request.url).path.removeprefix("/api"), request.method
        base = f"/institutions/{INSTITUTION_ID}/exams"
        if method == "OPTIONS":
            route.fulfill(status=204, headers=CORS)
            return
        if path == "/auth/me":
            self._ok(route, {
                "id": 9004, "full_name": "Automation Admin", "email": "admin@demo.example.com",
                "is_super_admin": False, "roles": ["institution_admin"],
                "institution_ids": [INSTITUTION_ID],
            })
        elif path == base and method == "GET":
            # Which exams are shown is decided on the server (US-24).
            query = parse_qs(urlparse(request.url).query)
            wanted = query.get("status", [None])[0]
            self._ok(route, [e for e in self.exams.values() if (
                e["status"] == wanted if wanted else
                e["status"] != "archived" or query.get("archived") != ["false"])])
        elif path.startswith(base + "/") and method == "GET":
            exam_id = int(path.rsplit("/", 1)[1])
            self._ok(route, self.exams[exam_id])
        elif path.endswith("/cancel") and method == "POST":
            exam_id = int(path.split("/")[-2])
            self.cancel_bodies.append(request.post_data_json)
            self.exams[exam_id]["status"] = "cancelled"
            self._ok(route, self.exams[exam_id])
        elif path.endswith("/archive") and method == "POST":
            exam_id = int(path.split("/")[-2])
            self.archived.append(exam_id)
            self.exams[exam_id]["status"] = "archived"
            self._ok(route, self.exams[exam_id])
        else:
            route.fulfill(status=404, json={"detail": f"Unexpected {method} {path}"}, headers=CORS)

    @staticmethod
    def _ok(route, payload) -> None:
        route.fulfill(status=200, json=payload, headers=CORS)


def _signed_in_admin(page: Page, api: FakeApi) -> None:
    page.add_init_script(
        "localStorage.setItem('mm_access_token', 'automation-admin-token');"
    )
    page.route(f"{API_ORIGIN}/**", api.handle)


def test_admin_cancels_scheduled_exam_with_reason(page: Page) -> None:
    api = FakeApi()
    _signed_in_admin(page, api)
    page.goto(f"{BASE_URL}/admin/exams/1")
    expect(page.get_by_role("heading", name="Exam 1")).to_be_visible()

    page.get_by_role("button", name="Cancel exam").click()
    dialog = page.get_by_role("dialog")
    confirm = dialog.get_by_role("button", name="Cancel exam")
    expect(confirm).to_be_disabled()  # a reason is required
    dialog.get_by_label("Reason").fill("Exam moved to next term")
    confirm.click()

    expect(page.get_by_text("Cancelled. Students no longer see this exam.", exact=False)).to_be_visible()
    assert api.cancel_bodies == [{"reason": "Exam moved to next term"}]
    expect(page.get_by_role("button", name="Cancel exam")).to_have_count(0)


def test_admin_archives_published_exam_and_list_hides_it(page: Page) -> None:
    api = FakeApi()
    _signed_in_admin(page, api)

    page.goto(f"{BASE_URL}/admin/exams")
    expect(page.get_by_role("cell", name="Exam 2", exact=True)).to_be_visible()
    expect(page.get_by_role("cell", name="Exam 3", exact=True)).to_have_count(0)  # archived hidden by default
    page.get_by_label("Status filter").select_option("archived")
    expect(page.get_by_role("cell", name="Exam 3", exact=True)).to_be_visible()

    page.goto(f"{BASE_URL}/admin/exams/2")
    expect(page.get_by_role("heading", name="Exam 2")).to_be_visible()
    page.get_by_role("button", name="Archive").click()
    page.get_by_role("dialog").get_by_role("button", name="Archive").click()
    expect(page.get_by_text("Archived. Students keep access", exact=False)).to_be_visible()
    assert api.archived == [2]

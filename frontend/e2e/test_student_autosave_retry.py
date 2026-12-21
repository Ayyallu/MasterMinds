"""US-19: autosave survives network drops, reloads and early submits.

The API is a deterministic test double, so no demo data is touched. Network
failures are simulated by aborting the answer PUT at the browser level.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
ATTEMPT_URL = f"{BASE_URL}/student/attempts/601"
PENDING_KEY = "mm_pending_answers_601"

CORS = {
    "access-control-allow-origin": BASE_URL,
    "access-control-allow-credentials": "true",
    "access-control-allow-headers": "authorization,content-type",
    "access-control-allow-methods": "GET,POST,PUT,OPTIONS",
}


class FakeApi:
    """Serves one in-progress attempt; `offline` makes answer saves fail."""

    def __init__(self, failures_before_success: int | None) -> None:
        # None = keep failing until `go_online()`; N = fail N times, then succeed.
        self.failures_left = failures_before_success
        self.saved: list[dict] = []
        self.failed_puts = 0
        self.submitted = False

    def go_online(self) -> None:
        self.failures_left = 0

    def handle(self, route) -> None:
        request = route.request
        path, method = urlparse(request.url).path.removeprefix("/api"), request.method
        if method == "OPTIONS":
            route.fulfill(status=204, headers=CORS)
        elif path == "/attempts/601" and method == "GET":
            route.fulfill(status=200, json=_attempt(), headers=CORS)
        elif path == "/attempts/601/answers/701" and method == "PUT":
            if self.failures_left is None or self.failures_left > 0:
                if self.failures_left is not None:
                    self.failures_left -= 1
                self.failed_puts += 1
                route.abort("internetdisconnected")
                return
            self.saved.append(request.post_data_json)
            route.fulfill(
                status=200,
                json={"question_version_id": 701, "answer_version": len(self.saved)},
                headers=CORS,
            )
        elif path == "/attempts/601/submit" and method == "POST":
            self.submitted = True
            payload = _attempt()
            payload.update({"status": "submitted", "submitted_at": _iso(0), "seconds_remaining": 0})
            route.fulfill(status=200, json=payload, headers=CORS)
        else:
            route.fulfill(status=404, json={"detail": f"Unexpected {method} {path}"}, headers=CORS)


def _open_attempt(page: Page, api: FakeApi) -> None:
    page.add_init_script("localStorage.setItem('mm_access_token', 'playwright-access-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    # Accept the "leave exam?" prompt so a reload can go ahead.
    page.on("dialog", lambda dialog: dialog.accept())
    page.goto(ATTEMPT_URL)
    expect(page.get_by_text("What is 2 + 2?")).to_be_visible()


def test_failed_save_retries_without_student_action(page: Page) -> None:
    api = FakeApi(failures_before_success=2)
    _open_attempt(page, api)

    page.get_by_label("4", exact=True).check()
    expect(page.get_by_text("Saved on this device, will retry")).to_be_visible()

    # No further interaction: the backoff retry must save it on its own.
    expect(page.get_by_text("Saved", exact=True)).to_be_visible(timeout=15000)
    assert api.failed_puts == 2
    assert api.saved[-1] == {"selected_option_ids": [802]}
    assert page.evaluate(f"localStorage.getItem('{PENDING_KEY}')") is None


def test_unsaved_answer_survives_reload(page: Page) -> None:
    api = FakeApi(failures_before_success=None)
    _open_attempt(page, api)

    page.get_by_label("4", exact=True).check()
    expect(page.get_by_text("Saved on this device, will retry")).to_be_visible()
    pending = page.evaluate(f"JSON.parse(localStorage.getItem('{PENDING_KEY}'))")
    assert pending == {"701": {"selected_option_ids": [802]}}

    # The server never got the answer; after a reload it must be restored
    # from this device and sent once the connection is back.
    api.go_online()
    page.reload()
    expect(page.get_by_text("What is 2 + 2?")).to_be_visible()
    expect(page.get_by_label("4", exact=True)).to_be_checked()
    expect(page.get_by_text("Saved", exact=True)).to_be_visible(timeout=15000)
    assert api.saved[-1] == {"selected_option_ids": [802]}
    assert page.evaluate(f"localStorage.getItem('{PENDING_KEY}')") is None


def test_submit_waits_for_unsaved_answers(page: Page) -> None:
    api = FakeApi(failures_before_success=None)
    _open_attempt(page, api)

    page.get_by_label("4", exact=True).check()
    expect(page.get_by_text("Saved on this device, will retry")).to_be_visible()

    page.get_by_role("button", name="Review & submit").click()
    page.get_by_role("button", name="Submit exam", exact=True).last.click()
    expect(page.get_by_text("1 answer not yet saved — retrying")).to_be_visible()
    assert api.submitted is False

    api.go_online()
    expect(page.get_by_text("Saved", exact=True)).to_be_visible(timeout=20000)
    page.get_by_role("button", name="Review & submit").click()
    page.get_by_role("button", name="Submit exam", exact=True).last.click()
    expect(page.get_by_role("heading", name="Exam submitted")).to_be_visible()
    assert api.submitted is True
    assert api.saved[-1] == {"selected_option_ids": [802]}


def _iso(minutes: int) -> str:
    now = datetime.now(timezone.utc).replace(microsecond=0)
    return (now + timedelta(minutes=minutes)).isoformat().replace("+00:00", "Z")


def _attempt() -> dict:
    return {
        "id": 601, "exam_id": 501, "status": "in_progress", "attempt_no": 1,
        "started_at": _iso(0), "deadline_at": _iso(30), "submitted_at": None,
        "seconds_remaining": 1800,
        "questions": [{
            "question_version_id": 701, "type": "single_mcq",
            "text": "What is 2 + 2?", "marks": 2,
            "options": [{"id": 801, "text": "3"}, {"id": 802, "text": "4"}],
            "answer": None,
        }],
    }

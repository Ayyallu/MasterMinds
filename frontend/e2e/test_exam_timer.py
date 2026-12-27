"""The exam timer follows the server, not the device clock.

The API is a test double at /api. A wrong device clock is simulated by shifting
`Date` in the page; `performance.now()` is left alone.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import pytest
from playwright.sync_api import Page, expect

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
HOUR_MS = 3_600_000

SHIFT_CLOCK = """
window.__shift = %d;
(() => {
  const Real = Date;
  class Shifted extends Real {
    constructor(...args) { if (args.length) super(...args); else super(Real.now() + window.__shift); }
    static now() { return Real.now() + window.__shift; }
  }
  window.Date = Shifted;
})();
"""
SET_VISIBILITY = """(state) => {
  Object.defineProperty(document, 'visibilityState', { get: () => state, configurable: true });
  document.dispatchEvent(new Event('visibilitychange'));
}"""


class FakeApi:
    """One in-progress attempt that ends `seconds` from now by the server's clock."""

    def __init__(self, seconds: int = 1800) -> None:
        self.ends_in(seconds)
        self.loads = 0
        self.failing_loads = 0
        self.closed = False
        self.submits = 0
        self.submit_down = False
        self.failed_submits = 0
        self.saved: list[dict] = []
        self.events: list[dict] = []

    def ends_in(self, seconds: int) -> None:
        self.deadline = datetime.now(timezone.utc) + timedelta(seconds=seconds)

    def attempt(self) -> dict:
        now = datetime.now(timezone.utc)
        open_ = not self.closed and not self.submits
        return {
            "id": 601, "exam_id": 501, "status": "in_progress" if open_ else "submitted", "attempt_no": 1,
            "started_at": (now - timedelta(minutes=5)).isoformat(), "deadline_at": self.deadline.isoformat(),
            "submitted_at": None if open_ else now.isoformat(),
            "seconds_remaining": max(0, int((self.deadline - now).total_seconds())) if open_ else 0,
            "questions": [{
                "question_version_id": 701, "type": "single_mcq", "text": "What is 2 + 2?", "marks": 2,
                "options": [{"id": 801, "text": "3"}, {"id": 802, "text": "4"}],
                # Always the state before this visit, like a response that was
                # built just before an answer was saved.
                "answer": None,
            }],
        }

    def handle(self, route) -> None:
        req = route.request
        path = urlparse(req.url).path.removeprefix("/api")
        if path == "/attempts/601" and req.method == "GET":
            self.loads += 1
            if self.failing_loads > 0:
                self.failing_loads -= 1
                return route.fulfill(status=503, json={"detail": "busy"})
            return route.fulfill(json=self.attempt())
        if path == "/attempts/601/answers/701" and req.method == "PUT":
            self.saved.append(req.post_data_json)
            return route.fulfill(json={"question_version_id": 701, "answer_version": len(self.saved)})
        if path == "/attempts/601/submit" and req.method == "POST":
            if self.submit_down:
                self.failed_submits += 1
                return route.fulfill(status=503, json={"detail": "busy"})
            self.submits += 1
            return route.fulfill(json=self.attempt())
        if path == "/attempts/601/integrity-events":
            self.events.extend(req.post_data_json["events"])
            return route.fulfill(json={"accepted": len(req.post_data_json["events"])})
        route.fulfill(status=404, json={"detail": f"Unexpected {req.method} {path}"})


def _open(page: Page, api: FakeApi, shift_ms: int = 0) -> None:
    page.add_init_script(SHIFT_CLOCK % shift_ms)
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.on("dialog", lambda d: d.accept())
    page.goto(f"{BASE_URL}/student/attempts/601")


def _seconds_shown(page: Page) -> int:
    total = 0
    for part in page.get_by_role("timer").inner_text().strip().split(":"):
        total = total * 60 + int(part)
    return total


def _expect_about(page: Page, seconds: int, timeout: int = 5000) -> None:
    """The timer shows `seconds`, or up to 15 less for the time the test took."""
    page.wait_for_function(
        """([hi, lo]) => {
          const el = document.querySelector('[role=timer]');
          if (!el) return false;
          const s = el.textContent.trim().split(':').reduce((a, p) => a * 60 + Number(p), 0);
          return s <= hi && s >= lo;
        }""",
        arg=[seconds, seconds - 15], timeout=timeout,
    )


@pytest.mark.parametrize("shift_ms", [HOUR_MS, -HOUR_MS], ids=["fast", "slow"])
def test_wrong_device_clock_does_not_change_the_time_left(page: Page, shift_ms: int) -> None:
    api = FakeApi(seconds=1800)
    _open(page, api, shift_ms)
    expect(page.get_by_text("What is 2 + 2?")).to_be_visible()
    _expect_about(page, 1800)
    before = _seconds_shown(page)
    page.wait_for_timeout(2500)
    assert 1 <= before - _seconds_shown(page) <= 5  # it counts down
    assert api.submits == 0


def test_submits_once_when_the_server_time_runs_out(page: Page) -> None:
    api = FakeApi(seconds=5)
    _open(page, api, -HOUR_MS)
    expect(page.get_by_text("What is 2 + 2?")).to_be_visible()
    expect(page.get_by_role("heading", name="Exam submitted")).to_be_visible(timeout=15000)
    assert api.submits == 1


def test_failed_submit_at_the_deadline_is_retried_with_a_delay(page: Page) -> None:
    api = FakeApi(seconds=2)
    api.submit_down = True
    _open(page, api)
    expect(page.get_by_role("timer")).to_have_text("00:00", timeout=10000)
    page.wait_for_timeout(6000)
    # Without a delay this is hundreds of requests a second.
    assert 2 <= api.failed_submits <= 6

    # The connection coming back submits without waiting for the delay to end.
    api.submit_down = False
    page.evaluate("() => window.dispatchEvent(new Event('online'))")
    expect(page.get_by_role("heading", name="Exam submitted")).to_be_visible(timeout=2500)
    assert api.submits == 1


def test_timer_resyncs_when_the_tab_is_shown_again(page: Page) -> None:
    api = FakeApi(seconds=1800)
    _open(page, api)
    with page.expect_response("**/attempts/601/answers/701"):
        page.get_by_label("4", exact=True).check()
    page.wait_for_function("() => !localStorage.getItem('mm_pending_answers_601')")

    # The device slept with performance.now() paused: the server is 20 minutes on.
    page.evaluate(SET_VISIBILITY, "hidden")
    api.ends_in(600)
    api.failing_loads = 1  # the first request after waking up fails
    page.evaluate(SET_VISIBILITY, "visible")
    _expect_about(page, 600, timeout=15000)
    # Only the clock is taken from that response, never its older answers.
    expect(page.get_by_label("4", exact=True)).to_be_checked()
    assert api.saved == [{"selected_option_ids": [802]}]


def test_timer_resyncs_after_sleep_with_the_tab_left_open(page: Page) -> None:
    api = FakeApi(seconds=1800)
    _open(page, api)
    _expect_about(page, 1800)
    # Closing the lid need not fire visibilitychange; Date jumps, performance.now() does not.
    api.ends_in(600)
    page.evaluate("() => { window.__shift += 20 * 60 * 1000; }")
    _expect_about(page, 600)
    assert api.submits == 0


def test_resync_shows_an_attempt_the_server_closed(page: Page) -> None:
    api = FakeApi(seconds=1800)
    _open(page, api)
    expect(page.get_by_text("What is 2 + 2?")).to_be_visible()
    page.evaluate(SET_VISIBILITY, "hidden")
    api.closed = True
    page.evaluate(SET_VISIBILITY, "visible")
    expect(page.get_by_role("heading", name="Exam submitted")).to_be_visible()
    assert api.submits == 0


@pytest.mark.parametrize("shift_ms", [HOUR_MS, -HOUR_MS], ids=["fast", "slow"])
def test_leaving_the_tab_is_reported_in_server_time(page: Page, shift_ms: int) -> None:
    # The server skips events before the attempt started or in the future.
    api = FakeApi(seconds=7200)
    _open(page, api, shift_ms)
    expect(page.get_by_text("What is 2 + 2?")).to_be_visible()
    left_at = datetime.now(timezone.utc)
    page.evaluate(SET_VISIBILITY, "hidden")
    page.wait_for_timeout(3200)
    page.evaluate(SET_VISIBILITY, "visible")
    page.wait_for_function("() => !localStorage.getItem('mm_integrity_601')")
    assert len(api.events) == 1
    started = datetime.fromisoformat(api.events[0]["started_at"].replace("Z", "+00:00"))
    assert abs((started - left_at).total_seconds()) < 10

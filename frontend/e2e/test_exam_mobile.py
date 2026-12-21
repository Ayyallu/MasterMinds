"""US-51: the exam screen on a 360 px phone: no sideways scroll, 44 px tap
targets, the timer stays visible, a question navigator with answered /
unanswered / flagged states, and a visible offline save status.
The API is a test double at /api."""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

from a11y import assert_accessible

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
N = 40


def _iso(minutes: int) -> str:
    now = datetime.now(timezone.utc).replace(microsecond=0)
    return (now + timedelta(minutes=minutes)).isoformat().replace("+00:00", "Z")


def _attempt(saved: dict[int, dict] | None = None) -> dict:
    long_word = "Supercalifragilisticexpialidocious" * 3
    questions = []
    for i in range(N):
        questions.append({
            "question_version_id": 1000 + i, "type": "single_mcq", "marks": 1,
            "text": f"Question text {i + 1}: which statement about process scheduling is correct? {long_word}",
            "options": [{"id": 5000 + i * 4 + k, "text": f"Option {k + 1} for question {i + 1}, a fairly long "
                         f"answer that has to wrap on a narrow phone screen"} for k in range(4)],
            "answer": (saved or {}).get(1000 + i),
        })
    return {"id": 701, "exam_id": 501, "status": "in_progress", "attempt_no": 1, "started_at": _iso(0),
            "deadline_at": _iso(45), "submitted_at": None, "seconds_remaining": 2700, "questions": questions}


class FakeApi:
    def __init__(self) -> None:
        self.offline = False
        self.saved: dict[int, dict] = {}

    def handle(self, route) -> None:
        req = route.request
        path = urlparse(req.url).path.removeprefix("/api")
        if path == "/attempts/701" and req.method == "GET":
            return route.fulfill(json=_attempt(self.saved))
        if path.startswith("/attempts/701/answers/") and req.method == "PUT":
            if self.offline:
                return route.abort("internetdisconnected")
            qid = int(path.rsplit("/", 1)[1])
            self.saved[qid] = req.post_data_json
            return route.fulfill(json={"question_version_id": qid, "answer_version": 1})
        route.fulfill(status=404, json={"detail": f"Unexpected {req.method} {path}"})


def _open(page: Page, api: FakeApi) -> None:
    page.set_viewport_size({"width": 360, "height": 740})
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.on("dialog", lambda d: d.accept())
    page.goto(f"{BASE_URL}/student/attempts/701")
    expect(page.get_by_text("Question 1 of 40")).to_be_visible()


def test_phone_layout_has_no_sideways_scroll_and_big_targets(page: Page) -> None:
    _open(page, FakeApi())
    assert page.evaluate("document.documentElement.scrollWidth") <= 360
    for box in [o.bounding_box() for o in page.locator(".exam-option").all()]:
        assert box and box["height"] >= 44, box
    for name in ("Previous question", "Next question"):
        box = page.get_by_role("button", name=name).bounding_box()
        assert box and box["height"] >= 44 and box["width"] >= 44, (name, box)
    flag = page.get_by_role("button", name="Flag for review").bounding_box()
    assert flag and flag["height"] >= 44
    # The timer stays on screen after scrolling to the end of the question.
    page.mouse.wheel(0, 3000)
    page.wait_for_timeout(200)
    timer = page.get_by_role("timer").bounding_box()
    assert timer and 0 <= timer["y"] and timer["y"] + timer["height"] <= 740, timer
    expect(page.get_by_role("button", name="Next question")).to_be_in_viewport()
    assert_accessible(page, "exam on a phone")


def test_navigator_shows_states_and_jumps(page: Page) -> None:
    api = FakeApi()
    _open(page, api)
    page.locator(".exam-option").first.click()
    expect(page.get_by_text("Saved", exact=True)).to_be_visible()
    page.get_by_role("button", name="Next question").click()
    page.get_by_role("button", name="Next question").click()
    expect(page.get_by_text("Question 3 of 40")).to_be_visible()
    page.get_by_role("button", name="Flag for review").click()
    expect(page.get_by_role("button", name="Flagged", exact=True)).to_have_attribute("aria-pressed", "true")

    page.get_by_role("button", name="Questions 1/40 · 1 flagged").click()
    nav = page.get_by_role("dialog", name="Questions")
    expect(nav.locator(".palette-btn")).to_have_count(N)
    expect(nav.get_by_role("button", name="Question 1, answered")).to_be_visible()
    expect(nav.get_by_role("button", name="Question 2, not answered", exact=True)).to_be_visible()
    expect(nav.get_by_role("button", name="Question 3, not answered, flagged")).to_be_visible()
    expect(nav.get_by_text("Answered 1")).to_be_visible()
    expect(nav.get_by_text("Not answered 39")).to_be_visible()
    expect(nav.get_by_text("Flagged 1")).to_be_visible()
    for box in [b.bounding_box() for b in nav.locator(".palette-btn").all()[:8]]:
        assert box and box["height"] >= 44 and box["width"] >= 44, box
    assert_accessible(page, "question navigator on a phone")
    nav.get_by_role("button", name="Question 25, not answered", exact=True).click()
    expect(nav).to_have_count(0)
    expect(page.get_by_text("Question 25 of 40")).to_be_visible()
    # Flags survive a reload on this device.
    page.reload()
    page.get_by_role("button", name="Questions 1/40 · 1 flagged").click()
    expect(page.get_by_role("dialog", name="Questions").get_by_role(
        "button", name="Question 3, not answered, flagged")).to_be_visible()


def test_offline_answer_shows_device_status_then_saved(page: Page) -> None:
    api = FakeApi()
    _open(page, api)
    api.offline = True
    page.locator(".exam-option").nth(1).click()
    expect(page.get_by_text("Saved on this device, will retry")).to_be_visible()
    expect(page.get_by_role("timer")).to_be_in_viewport()
    api.offline = False
    expect(page.get_by_text("Saved", exact=True)).to_be_visible(timeout=15000)
    assert api.saved[1000] == {"selected_option_ids": [5001]}

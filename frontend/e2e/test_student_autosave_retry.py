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


def _open_attempt(page: Page, api: FakeApi | TwoQuestionApi) -> None:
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


class TwoQuestionApi:
    """Two questions; the server refuses every answer in `refuse` with a 400."""

    def __init__(self, questions: list[dict], refuse: list[dict]) -> None:
        self.questions = questions
        self.refuse = refuse
        self.puts: list[tuple[int, dict]] = []
        self.saved: dict[int, dict] = {}
        self.submitted = False

    def handle(self, route) -> None:
        request = route.request
        path, method = urlparse(request.url).path.removeprefix("/api"), request.method
        payload = _attempt() | {"questions": self.questions}
        if path == "/attempts/601" and method == "GET":
            route.fulfill(status=200, json=payload, headers=CORS)
        elif path.startswith("/attempts/601/answers/") and method == "PUT":
            qid, body = int(path.rsplit("/", 1)[1]), request.post_data_json
            self.puts.append((qid, body))
            if body in self.refuse:
                route.fulfill(status=400, json={"detail": "This answer was refused"}, headers=CORS)
                return
            self.saved[qid] = body
            route.fulfill(status=200, json={"question_version_id": qid, "answer_version": 1}, headers=CORS)
        elif path == "/attempts/601/submit" and method == "POST":
            self.submitted = True
            payload.update({"status": "submitted", "submitted_at": _iso(0), "seconds_remaining": 0})
            route.fulfill(status=200, json=payload, headers=CORS)
        else:
            route.fulfill(status=404, json={"detail": f"Unexpected {method} {path}"}, headers=CORS)


def _mcq(qid: int, text: str, first_option: int) -> dict:
    return {"question_version_id": qid, "type": "single_mcq", "text": text, "marks": 1, "answer": None,
            "options": [{"id": first_option, "text": "Yes"}, {"id": first_option + 1, "text": "No"}]}


def test_answer_refused_with_400_does_not_block_the_others(page: Page) -> None:
    api = TwoQuestionApi(
        [_mcq(701, "What is 2 + 2?", 801), _mcq(702, "Is 7 prime?", 811)],
        refuse=[{"selected_option_ids": [801]}],
    )
    _open_attempt(page, api)
    page.get_by_label("Yes", exact=True).check()
    expect(page.get_by_text("This answer was refused")).to_be_visible()

    page.get_by_role("button", name="Next", exact=True).click()
    expect(page.get_by_text("Is 7 prime?")).to_be_visible()
    with page.expect_response("**/attempts/601/answers/702"):
        page.get_by_label("Yes", exact=True).check()
    expect(page.get_by_text("Saved", exact=True)).to_be_visible()
    assert api.saved == {702: {"selected_option_ids": [811]}}
    # The refused answer is parked, not sent again and again.
    assert [qid for qid, _ in api.puts] == [701, 702]

    # Submitting now would lose the refused answer without a word.
    _submit(page)
    expect(page.get_by_text("Correct or clear your answer first. Question: 1")).to_be_visible()
    expect(page.get_by_text("What is 2 + 2?")).to_be_visible()
    assert api.submitted is False
    with page.expect_response("**/attempts/601/answers/701"):
        page.get_by_label("No", exact=True).check()
    page.get_by_role("button", name="Next", exact=True).click()
    _submit(page)
    expect(page.get_by_role("heading", name="Exam submitted")).to_be_visible()
    assert api.submitted is True


def _submit(page: Page) -> None:
    page.get_by_role("button", name="Review & submit").click()
    page.get_by_role("button", name="Submit exam", exact=True).last.click()


def test_half_typed_number_is_not_lost_on_submit(page: Page) -> None:
    number = {"question_version_id": 702, "type": "numerical", "text": "What is 2 - 4?", "marks": 1,
              "options": [], "answer": None}
    api = TwoQuestionApi([_mcq(701, "What is 2 + 2?", 801), number], refuse=[])
    _open_attempt(page, api)
    page.get_by_role("button", name="Next", exact=True).click()
    page.get_by_label("Numerical answer").fill("-")
    _submit(page)
    expect(page.get_by_text("Correct or clear your answer first. Question: 2")).to_be_visible()
    assert api.submitted is False
    page.get_by_label("Numerical answer").fill("-2")
    _submit(page)
    expect(page.get_by_role("heading", name="Exam submitted")).to_be_visible()
    assert api.submitted is True and api.saved == {702: {"numerical_value": "-2"}}


def test_number_check_matches_the_server_limits(page: Page) -> None:
    # Same limits as backend/app/numbers.py: 40 characters, exponent within +/-30.
    question = {"question_version_id": 701, "type": "numerical", "text": "What is 2 + 2?", "marks": 1,
                "options": [], "answer": None}
    api = TwoQuestionApi([question], refuse=[])
    _open_attempt(page, api)
    box = page.get_by_label("Numerical answer")
    hint = page.get_by_text("Enter a number, e.g. 3.14")
    for value in ("1e99", "1e31", "10e30", "1e-31", "0.1e-30", "1" * 41, "1" * 32, "1e" + "9" * 30):
        box.fill(value)
        expect(hint).to_be_visible()
        page.wait_for_timeout(600)  # longer than the autosave pause
        assert api.puts == [], value
    for value in ("1e30", "0.1e31", "1e-30", "10e-31", "0e99", "-0.5", "1" * 31, " " * 5 + "0" * 39 + "7"):
        box.fill(value)
        expect(hint).to_have_count(0)
        page.wait_for_timeout(700)
        assert api.saved.get(701) == {"numerical_value": value}, value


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

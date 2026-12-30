"""US-112: the live view of an exam. The API is a test double at /api."""
from __future__ import annotations

from urllib.parse import urlparse

from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_course_outcomes import INST, FakeApi, _open
from test_student_autosave_retry import FakeApi as StudentApi, _open_attempt


def _row(uid, roll, state, **over):
    return {"student_user_id": uid, "name": f"Student {uid}", "register_number": roll, "state": state, "answered": 0,
            "seconds_left": None, "last_heard_at": None, "last_saved_at": None, "submitted_at": None, **over}


NOW = "2026-12-30T10:00:00Z"
ROWS = [
    _row(1, "23CS001", "offline", answered=4, seconds_left=1190, last_heard_at="2026-12-30T09:57:00Z",
         extra_minutes=15, left_exam=2),
    _row(2, "23CS002", "writing", answered=7, seconds_left=1190, last_heard_at=NOW, extra_minutes=0, left_exam=0),
    _row(3, "23CS003", "not_started"),
    _row(4, "23CS004", "submitted", answered=10, submitted_at=NOW, extra_minutes=0, left_exam=0),
]


class LiveApi(FakeApi):
    admin = True
    fail = False
    asked = 0

    def handle(self, route) -> None:
        if urlparse(route.request.url).path == f"/api/institutions/{INST}/exams/501/live":
            self.asked += 1
            if self.fail:
                return route.abort("internetdisconnected")
            rows = ROWS if self.admin else [
                {k: v for k, v in r.items() if k not in ("extra_minutes", "left_exam")} for r in ROWS]
            return route.fulfill(json={
                "exam_id": 501, "title": "OS CIA-1", "status": "live", "end_at": None, "at": NOW, "total_questions": 10,
                "admin": self.admin, "counts": {s: 1 for s in ("offline", "writing", "not_started", "submitted")},
                "rows": rows})
        return super().handle(route)


def test_states_filter_and_refresh(page: Page) -> None:
    page.clock.install()
    api = LiveApi()
    _open(page, api, "/admin/exams/live?exam=501")
    first = page.get_by_role("row").nth(1)
    expect(first).to_contain_text("23CS001")
    expect(first).to_contain_text("Since ")
    expect(page.get_by_role("row").nth(2)).to_contain_text("Last heard at")
    expect(first).to_contain_text("4/10")
    expect(first).to_contain_text("20 min")
    expect(first).to_contain_text("(+15 min extra)")
    expect(page.get_by_role("columnheader", name="Left the exam")).to_be_visible()
    assert_accessible(page, "live exam view")

    tile = page.get_by_role("button", name="Not started 1")
    tile.click()
    expect(tile).to_have_attribute("aria-pressed", "true")
    expect(page.get_by_role("row")).to_have_count(2)
    page.get_by_role("button", name="Show all 4").click()
    expect(page.get_by_role("row")).to_have_count(5)

    before = api.asked
    api.fail = True
    page.clock.run_for(16_000)
    expect(page.get_by_text("No connection. You see the state of")).to_be_visible()
    expect(first).to_contain_text("23CS001")
    api.fail = False
    page.clock.run_for(16_000)
    expect(page.get_by_text("No connection")).to_have_count(0)
    assert api.asked >= before + 2


def test_faculty_do_not_see_leaving_or_extra_time_and_it_fits_a_phone(page: Page) -> None:
    api = LiveApi()
    api.admin = False
    page.set_viewport_size({"width": 360, "height": 740})
    _open(page, api, "/admin/exams/live?exam=501")
    expect(page.get_by_role("cell", name="23CS001")).to_be_visible()
    expect(page.get_by_role("columnheader", name="Left the exam")).to_have_count(0)
    expect(page.get_by_text("extra)")).to_have_count(0)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_the_exam_screen_sends_a_signal_and_an_error_changes_nothing(page: Page) -> None:
    page.clock.install()
    signals: list[str] = []
    page.on("request", lambda r: signals.append(r.method) if r.url.endswith("/attempts/601/signal") else None)
    _open_attempt(page, StudentApi(failures_before_success=0))  # it answers 404 to a signal
    page.clock.run_for(5_100)
    expect(page.get_by_text("What is 2 + 2?")).to_be_visible()
    page.wait_for_timeout(200)
    assert signals == ["POST"]
    page.clock.run_for(30_100)
    page.wait_for_timeout(200)
    assert signals == ["POST", "POST"]
    page.get_by_label("4", exact=True).check()
    page.clock.run_for(1_000)
    expect(page.get_by_text("Saved", exact=True)).to_be_visible()

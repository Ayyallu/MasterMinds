"""US-126 to US-129 in the browser: course material, the demo exam, the exam
calendar and reported questions. The API is a test double at /api."""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import pytest
from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_dashboards import COLLEGE, PROFILE, _me

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
LOCK = {"detail": "Course material is closed while you have an exam", "locked": True, "locked_until": "2030-01-01T10:00:00Z"}


def _exam(i, title, start, **more):
    return {"id": i, "institution_id": 7, "institution_name": "ABC College", "title": title, "course_code": "CS301",
            "course_name": "Operating Systems", "offering_name": None, "exam_type": "CIA-1", "status": "scheduled",
            "start_at": start.isoformat(), "end_at": (start + timedelta(hours=2)).isoformat(), "time_zone": "Asia/Kolkata",
            "duration_minutes": 60, "attempt_limit": 1, "results_published": False, "can_start": False, "practice": False,
            "attempts": []} | more


def _question(**more):
    return {"question_id": 9, "version_id": 90, "version_no": 1, "type": "single_mcq", "text": "What maps pages to frames?",
            "explanation": "The page table.", "difficulty": "easy", "marks": 2, "status": "approved", "topics": [],
            "options": [{"id": 1, "text": "Page table", "order_index": 0, "is_correct": True, "image": None},
                        {"id": 2, "text": "Inode", "order_index": 1, "is_correct": False, "image": None}],
            "numerical_answer": None, "numerical_tolerance": None, "image": None} | more


class Api:
    def __init__(self, page: Page, role: str = "student") -> None:
        self.role, self.locked, self.exams = role, False, []
        self.calls: list[tuple[str, str, dict | None]] = []
        self.report = None
        self.reported = [{
            "question_id": 9, "question": _question(), "course_id": 5, "course_code": "CS301", "course_name": "Operating Systems",
            "reports": 6, "reasons": [{"reason": "unclear", "count": 4}, {"reason": "many_answers", "count": 2}],
            "comments": ["Both can be right"], "last_reported_at": "2026-12-30T05:00:00Z", "shared": False, "retired": False,
            "can_retire": False, "new_version": None, "outcome": None, "reply": None, "decided_at": None}]
        page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
        page.route(f"{API_ORIGIN}/**", self.handle)

    def handle(self, route) -> None:
        method = route.request.method
        path = urlparse(route.request.url).path.removeprefix("/api")
        body = route.request.post_data_json if method != "GET" and route.request.post_data else None
        self.calls.append((method, path, body))
        if path == "/auth/me":
            return route.fulfill(json=_me([self.role]))
        if path == "/student/material":
            files = [{"id": 3, "title": "Unit 1 notes", "filename": "unit1.pdf", "content_type": "application/pdf",
                      "size_bytes": 250_000, "page_count": 12}]
            return route.fulfill(json={"courses": [
                {"id": 5, "code": "CS301", "name": "Operating Systems", "locked": self.locked,
                 "locked_until": LOCK["locked_until"] if self.locked else None, "files": [] if self.locked else files}]})
        if path == "/student/material/3":
            if self.locked:
                return route.fulfill(status=409, json=LOCK)
            return route.fulfill(body=b"%PDF-1.4 test", content_type="application/pdf")
        if path.endswith("/calendar.ics"):
            return route.fulfill(body="BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n", content_type="text/calendar")
        if path == "/attempts/31/result":
            return route.fulfill(json={
                "attempt_id": 31, "exam_id": 4, "exam_title": "CIA-1", "practice": False, "attempt_no": 1, "total_marks": 2,
                "awarded_marks": 0, "questions": [{
                    "version_id": 90, "type": "single_mcq", "text": "What maps pages to frames?", "marks": 2, "awarded": 0,
                    "correct": False, "answered": True, "your_answer": None, "report": self.report,
                    "options": [{"id": 1, "text": "Page table", "selected": False}, {"id": 2, "text": "Inode", "selected": True}]}]})
        if path == "/student/question-reports":
            self.report = {"reason": body["reason"], "outcome": None, "reply": None, "decided_at": None}
            return route.fulfill(status=201, json=self.report)
        if path == "/institutions/7/question-reports":
            decided = "decided=true" in route.request.url
            return route.fulfill(json={"waiting": len(self.reported), "questions": [] if decided else self.reported})
        if path == "/institutions/7/question-reports/9":
            self.reported = []
            return route.fulfill(json={"answered": 6})
        if path == "/institutions/7/questions/search":
            return route.fulfill(json=[_question(), _question(version_id=91, version_no=2, status="draft")])
        answers = {"/institutions/7/profile": COLLEGE, "/student/profile": PROFILE, "/student/exams": self.exams,
                   "/institutions/7/offerings": [], "/institutions/7/courses": [], "/student/chat": {"enabled": False, "courses": []}}
        if path in answers:
            return route.fulfill(json=answers[path])
        route.fulfill(status=404, json={"detail": f"Unexpected {path}"})

    def sent(self, path):
        return [b for m, p, b in self.calls if m != "GET" and p == path]


def _phone(page: Page) -> None:
    page.set_viewport_size({"width": 360, "height": 740})


def _fits(page: Page) -> None:
    assert page.evaluate("document.documentElement.scrollWidth") <= 360


# --- US-126 ------------------------------------------------------------------
def test_open_and_save_course_material(page: Page) -> None:
    api = Api(page)
    _phone(page)
    page.goto(f"{BASE_URL}/student")
    page.get_by_role("link", name="Course material").click()
    expect(page.get_by_text("Unit 1 notes")).to_be_visible()
    expect(page.get_by_text("PDF · 12 pages · 244 KB")).to_be_visible()
    _fits(page)
    assert_accessible(page, "course material")
    with page.expect_download() as saved:
        page.get_by_role("button", name="Save Unit 1 notes").click()
    assert saved.value.suggested_filename == "unit1.pdf"
    with page.expect_popup() as tab:
        page.get_by_role("button", name="Open Unit 1 notes").click()
    tab.value.close()
    # An exam begins while the page is open.
    api.locked = True
    page.get_by_role("button", name="Save Unit 1 notes").click()
    expect(page.get_by_text("Closed while you have an exam, until")).to_be_visible()
    expect(page.get_by_role("button", name="Save Unit 1 notes")).to_have_count(0)


# --- US-127 ------------------------------------------------------------------
def test_try_the_exam_screen(page: Page) -> None:
    api = Api(page)
    _phone(page)
    page.goto(f"{BASE_URL}/student")
    page.get_by_test_id("demo-offer").get_by_role("link", name="Try the exam screen").click()
    note = page.get_by_text("Demo, nothing is saved")
    expect(note).to_be_visible()
    expect(page.get_by_role("timer")).to_contain_text("04:5")
    asked = len(api.calls)
    page.get_by_label("Mars").check()
    forward = page.get_by_role("button", name="Next question")
    forward.click()
    page.get_by_label("2", exact=True).check()
    page.get_by_label("8", exact=True).check()
    forward.click()
    page.get_by_label("True").check()
    forward.click()
    page.get_by_role("textbox").fill("sixty")
    forward.click()
    page.get_by_role("textbox").fill("I like maths.")
    expect(note).to_be_visible()
    _fits(page)
    assert_accessible(page, "demo exam")
    page.get_by_role("button", name="Submit", exact=True).click()
    page.get_by_role("dialog").get_by_role("button", name="Submit exam").click()
    expect(page.get_by_text("Question 4 of 5")).to_be_visible()  # the number is not a number
    page.get_by_role("textbox").fill("60")
    forward.click()
    page.get_by_role("button", name="Submit", exact=True).click()
    page.get_by_role("dialog").get_by_role("button", name="Submit exam").click()
    expect(page.get_by_role("heading", name="It worked")).to_be_visible()
    expect(page.get_by_text("The result appears on your home screen")).to_be_visible()
    assert len(api.calls) == asked  # nothing went to the server
    page.get_by_role("link", name="Back to dashboard").click()
    expect(page.get_by_text("23CS042")).to_be_visible()
    expect(page.get_by_test_id("demo-offer")).to_have_count(0)
    expect(page.get_by_role("link", name="Try the exam screen")).to_be_visible()  # in the profile


def test_the_demo_ends_by_itself(page: Page) -> None:
    Api(page)
    page.clock.install()
    page.goto(f"{BASE_URL}/student/try")
    expect(page.get_by_role("timer")).to_be_visible()
    page.clock.run_for(5 * 60 * 1000 + 1500)
    expect(page.get_by_text("The time ran out")).to_be_visible()


@pytest.mark.parametrize("status,at_all", [("submitted", True), ("in_progress", False)])
def test_when_the_demo_is_not_offered(page: Page, status, at_all) -> None:
    api = Api(page)
    api.exams = [_exam(4, "CIA-1", datetime.now(timezone.utc), status="live", attempts=[
        {"id": 31, "attempt_no": 1, "status": status, "started_at": "2026-12-31T05:00:00Z", "submitted_at": None}])]
    page.goto(f"{BASE_URL}/student")
    expect(page.get_by_text("23CS042")).to_be_visible()
    expect(page.get_by_test_id("demo-offer")).to_have_count(0)
    expect(page.get_by_role("link", name="Try the exam screen")).to_have_count(1 if at_all else 0)


# --- US-128 ------------------------------------------------------------------
NOW = datetime(2026, 11, 10, 6, tzinfo=timezone.utc)
JAN = datetime(2027, 1, 12, 4, 30, tzinfo=timezone.utc)


def _calendar(page: Page, api: Api) -> None:
    api.exams = [_exam(1, "Unit test 2", JAN),
                 _exam(2, "Try unit 2", JAN + timedelta(days=2), practice=True, exam_type="Practice")]
    page.clock.set_fixed_time(NOW)
    page.goto(f"{BASE_URL}/student/calendar")


def test_calendar_months_and_my_own_calendar(browser) -> None:
    context = browser.new_context(timezone_id="Europe/London", viewport={"width": 1100, "height": 800})
    page = context.new_page()
    api = Api(page)
    _calendar(page, api)
    expect(page.get_by_role("heading", name="November 2026")).to_be_visible()
    expect(page.get_by_text("No exams in November 2026")).to_be_visible()
    page.get_by_role("button", name="Go to January 2027").click()
    grid = page.get_by_role("table", name="January 2027")
    expect(grid.get_by_role("button", name="Try unit 2")).to_contain_text("Practice test")
    chip = grid.get_by_role("button", name="Unit test 2")
    expect(chip).to_contain_text("4:30")
    expect(chip).to_contain_text("CS301 Operating Systems · 60 min")
    assert_accessible(page, "exam calendar")
    chip.click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("Greenwich Mean Time")
    expect(dialog).to_contain_text("Your college planned it in India Standard Time")
    expect(dialog).to_contain_text("10:00")
    with page.expect_download() as file:
        dialog.get_by_role("button", name="Add to my calendar").click()
    assert file.value.suggested_filename == "exam-1.ics"
    # The exam is moved: here the new time, and a note that the own calendar is behind.
    api.exams[0] = _exam(1, "Unit test 2", JAN + timedelta(days=7))
    page.goto(f"{BASE_URL}/student")
    expect(page.get_by_text("An exam in your own calendar was moved.")).to_be_visible()
    page.get_by_role("link", name="Exam calendar").first.click()
    page.get_by_role("button", name="Unit test 2").first.click()
    expect(dialog).to_contain_text("19 January 2027" if "19 January" in dialog.inner_text() else "January 19, 2027")
    expect(dialog).to_contain_text("Your calendar still has the old time")
    with page.expect_download():
        dialog.get_by_role("button", name="Add the new time").click()
    expect(dialog.get_by_text("still has the old time")).to_have_count(0)
    context.close()


def test_calendar_is_a_list_on_phones(page: Page) -> None:
    api = Api(page)
    _phone(page)
    _calendar(page, api)
    page.get_by_role("button", name="Go to January 2027").click()
    expect(page.get_by_role("table")).to_have_count(0)
    expect(page.get_by_role("heading", level=3)).to_have_count(2)
    page.get_by_role("button", name="Unit test 2").click()
    expect(page.get_by_role("dialog").get_by_role("button", name="Add to my calendar")).to_be_visible()
    page.keyboard.press("Escape")
    _fits(page)
    assert_accessible(page, "exam calendar on a phone")
    page.get_by_role("button", name="Next month").click()
    expect(page.get_by_text("No later exams are planned yet.")).to_be_visible()


# --- US-129 ------------------------------------------------------------------
def test_student_reports_a_question(page: Page) -> None:
    api = Api(page)
    _phone(page)
    page.goto(f"{BASE_URL}/student/results/31")
    page.get_by_role("button", name="Report this question").click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("This does not change your marks.")
    send = dialog.get_by_role("button", name="Send report")
    expect(send).to_be_disabled()
    dialog.get_by_label("Something else").check()
    expect(send).to_be_disabled()  # needs words
    dialog.get_by_label("Say what is wrong").fill("Both can be right")
    assert_accessible(page, "report a question")
    send.click()
    expect(page.get_by_text("Thank you. Your faculty will look at it.")).to_be_visible()
    expect(page.get_by_text("You reported this question")).to_be_visible()
    assert api.sent("/student/question-reports") == [
        {"attempt_id": 31, "version_id": 90, "reason": "other", "comment": "Both can be right"}]
    api.report |= {"outcome": "nothing_wrong", "reply": "Read section 3 again."}
    page.reload()
    expect(page.get_by_text("Read section 3 again.")).to_be_visible()
    expect(page.get_by_role("button", name="Report this question")).to_have_count(0)
    _fits(page)


def test_faculty_answer_reported_questions(page: Page) -> None:
    api = Api(page, "teacher")
    page.goto(f"{BASE_URL}/admin/question-reports")
    expect(page.get_by_text("6 students")).to_be_visible()
    expect(page.get_by_text("The question is unclear: 4")).to_be_visible()
    expect(page.get_by_text("Both can be right")).to_be_visible()
    assert_accessible(page, "reported questions")
    page.get_by_role("button", name="Answer the reports").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("radio", name="Corrected")).to_be_disabled()
    expect(dialog.get_by_role("radio", name="Retired")).to_be_disabled()
    expect(dialog).to_contain_text("Do not give away the right answer")
    page.keyboard.press("Escape")

    with page.expect_request("**/questions/search"):
        page.get_by_role("link", name="Open in the question bank").click()
    expect(page.get_by_text("Only one question is shown")).to_be_visible()
    assert api.sent("/institutions/7/questions/search")[-1] == {"question_id": 9}

    api.reported[0]["new_version"] = {"version_no": 2, "status": "in_review"}
    page.goto(f"{BASE_URL}/admin/question-reports")
    expect(page.get_by_text("Version 2 has been made. Its status: in review.")).to_be_visible()
    page.get_by_role("button", name="Answer the reports").click()
    dialog.get_by_role("radio", name="Corrected").check()
    dialog.get_by_label("Reply to the students").fill("Thank you, it is corrected.")
    assert_accessible(page, "answer the reports")
    dialog.get_by_role("button", name="Send reply").click()
    expect(page.get_by_text("No reported questions are waiting")).to_be_visible()
    assert api.sent("/institutions/7/question-reports/9") == [{"outcome": "corrected", "reply": "Thank you, it is corrected."}]

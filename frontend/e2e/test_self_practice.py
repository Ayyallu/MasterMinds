"""US-123 to US-125: a student's progress, practising by themselves, and their
mistakes; US-124 for faculty. The API is a test double at /api."""
from __future__ import annotations

import os
import re
from urllib.parse import parse_qs, urlparse

import pytest
from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_dashboards import COLLEGE, PROFILE, _me

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")


def _line(i, title, percent, kind="CIA-1"):
    return {"exam_id": i, "attempt_id": 100 + i, "title": title, "exam_type": kind, "date": f"2026-0{i}-10T04:30:00+00:00",
            "time_zone": "Asia/Kolkata", "marks": percent // 2, "out_of": 50, "percent": percent}


def _area(got, of, questions, level, practice=0, **names):
    return {"marks": got, "out_of": of, "percent": got * 100 / of, "questions": questions, "level": level,
            "practice": practice, **names}


PROGRESS = {"min_questions": 3, "weak_below": 50, "strong_from": 75, "courses": [
    {"course_id": 5, "course_code": "CS301", "course_name": "Operating Systems",
     "exams": [_line(1, "Unit 1", 40), _line(2, "Unit 2", 64), _line(3, "Unit 3", 80)],
     "practice_tests": [_line(4, "Try it", 90, "Practice")], "practice": {"answered": 10, "right": 7},
     "topics": [_area(5, 25, 3, "weak", 6, name="paging"), _area(18, 20, 3, "strong", name="files"),
                _area(0, 1, 1, None, name="threads")],
     "outcomes": [_area(5, 20, 4, "weak", 6, co_id=9, code="CO1", description="Explain paging")]},
    {"course_id": 6, "course_code": "CS351", "course_name": "Machine Learning", "exams": [_line(5, "ML 1", 70)],
     "practice_tests": [], "practice": {"answered": 0, "right": 0}, "topics": [], "outcomes": []},
]}
LOCK = {"detail": "Practice is closed while you have an exam", "locked": True, "locked_until": "2030-01-01T10:00:00Z"}


def _options(right=None, chosen=None):
    out = [{"id": 1, "text": "Page table"}, {"id": 2, "text": "Inode"}]
    if right:
        for o in out:
            o |= {"is_correct": o["id"] == right, "selected": o["id"] == chosen}
    return out


class Api:
    def __init__(self, page: Page, role: str = "student") -> None:
        self.role, self.locked, self.drop = role, False, False
        self.started: list[dict] = []
        self.answers: list[dict] = []
        self.sent = 0
        self.mistakes = 12
        self.available = 6
        page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
        page.route(f"{API_ORIGIN}/**", self.handle)

    def question(self):
        n = len(self.answers)
        if n == 0:
            return {"item_id": 51, "number": 1, "type": "single_mcq", "text": "What maps pages to frames?", "options": _options()}
        if n == 1:
            return {"item_id": 52, "number": 2, "type": "numerical", "text": "How many bits for 4 KB?", "options": []}
        return None

    def checked(self, i):
        a = self.answers[i]
        base = {"item_id": a["item_id"], "number": i + 1, "version_id": 70 + i, "marks": 1, "answered": True}
        if i == 0:
            right = a["selected_option_ids"] == [1]
            return base | {"type": "single_mcq", "text": "What maps pages to frames?", "correct": right, "awarded": int(right),
                           "options": _options(1, a["selected_option_ids"][0]), "explanation": "The page table does.",
                           "your_answer": None, "correct_answer": None, "tolerance": None}
        right = a["numerical_value"] == "12"
        return base | {"type": "numerical", "text": "How many bits for 4 KB?", "correct": right, "awarded": int(right),
                       "options": [], "your_answer": a["numerical_value"], "correct_answer": "12", "tolerance": "0",
                       "explanation": None}

    def state(self):
        right = sum(self.checked(i)["correct"] for i in range(len(self.answers)))
        return {"total": 2, "answered": len(self.answers), "right": right, "finished": len(self.answers) == 2,
                "question": self.question()}

    def session(self):
        done = len(self.answers) == 2
        return {"id": 31, "course_id": 5, "course_code": "CS301", "course_name": "Operating Systems", "mistakes": False,
                "topic": "paging", "co_code": None, "created_at": "2026-12-31T05:00:00Z",
                **self.state(), "questions": [self.checked(0), self.checked(1)] if done else []}

    def overview(self):
        lock = {"locked": self.locked, "locked_until": LOCK["locked_until"] if self.locked else None}
        s = {k: v for k, v in self.session().items() if k not in ("questions", "question")}
        return {"left_today": 200, "sessions": [s] if self.answers else [], "courses": [
            {"id": 5, "code": "CS301", "name": "Operating Systems", "available": self.available, "mistakes": self.mistakes,
             "topics": [{"name": "paging", "count": 6}] if self.available else [],
             "outcomes": [{"id": 9, "code": "CO1", "description": "Explain paging", "count": 6}] if self.available else [], **lock}]}

    def handle(self, route) -> None:
        url = urlparse(route.request.url)
        path, post = url.path.removeprefix("/api"), route.request.method == "POST"
        if path == "/auth/me":
            return route.fulfill(json=_me([self.role]))
        if path == "/student/practice/sessions" and post:
            self.started.append(route.request.post_data_json)
            if self.drop:
                self.drop = False
                return route.abort()
            return route.fulfill(json=self.session())
        if path.startswith("/student/practice/") and self.locked:
            return route.fulfill(status=409, json=LOCK)
        if path == "/student/practice/sessions/31/answers":
            self.sent += 1
            self.answers.append(route.request.post_data_json)
            return route.fulfill(json={"checked": self.checked(len(self.answers) - 1), **self.state()})
        if path == "/student/practice/mistakes":
            assert parse_qs(url.query)["course_id"] == ["5"]
            return route.fulfill(json={"questions": [
                {"question_id": 1, "text": "What maps pages to frames?", "added_at": "2026-12-01T00:00:00Z", "right_once": True}]})
        answers = {"/institutions/7/profile": COLLEGE, "/student/profile": PROFILE, "/student/exams": [],
                   "/student/internal-marks": {"enabled": True, "courses": []}, "/student/progress": PROGRESS,
                   "/student/practice": self.overview(), "/student/practice/sessions/31": self.session()}
        if path in answers:
            return route.fulfill(json=answers[path])
        route.fulfill(status=404, json={"detail": f"Unexpected {path}"})


def _fits(page: Page) -> None:
    assert page.evaluate("document.documentElement.scrollWidth") <= 360


def test_progress_and_from_a_weak_topic_to_practice(page: Page) -> None:
    Api(page)
    page.set_viewport_size({"width": 360, "height": 740})
    page.goto(f"{BASE_URL}/student")
    page.get_by_role("link", name="My progress").click()
    results = page.get_by_role("region", name="Results over time")
    rows = results.get_by_role("listitem")
    expect(rows).to_have_count(3)
    expect(rows.nth(0)).to_contain_text("1. Unit 1")
    expect(rows.nth(2)).to_contain_text("80%")
    expect(page.get_by_test_id("progress-chart")).to_be_visible()
    topics = page.get_by_role("region", name="By topic").get_by_role("listitem")
    expect(topics.nth(0)).to_contain_text(re.compile("Paging.*Weak.*5 of 25 marks"))
    expect(topics.nth(2)).to_contain_text("Not enough questions yet")
    expect(topics.nth(2)).not_to_contain_text("%")
    practice = page.get_by_role("region", name="Practice (does not count)")
    expect(practice).to_contain_text("7 of 10 right")
    expect(practice).to_contain_text("Try it")
    _fits(page)
    assert_accessible(page, "my progress")
    page.get_by_role("link", name="Practise this: Paging").click()
    expect(page.get_by_label("Topic or outcome")).to_have_value("t:paging")


def test_no_topics_is_explained(page: Page) -> None:
    Api(page)
    page.goto(f"{BASE_URL}/student/progress")
    page.get_by_label("Course", exact=True).select_option("6")
    expect(page.get_by_text("have no course outcome or topic")).to_be_visible()
    expect(page.get_by_test_id("progress-chart")).to_have_count(0)


def test_a_practice_from_start_to_finish(page: Page) -> None:
    api = Api(page)
    page.set_viewport_size({"width": 360, "height": 740})
    page.goto(f"{BASE_URL}/student/practice?course=5&topic=paging")
    expect(page.get_by_text("Only 6 questions fit this choice")).to_be_visible()
    assert_accessible(page, "practice")
    _fits(page)
    # A lost reply: starting again sends the same request, not a second one.
    api.drop = True
    page.get_by_role("button", name="Start", exact=True).click()
    expect(page.get_by_text("Cannot reach the server")).to_be_visible()
    page.get_by_role("button", name="Start", exact=True).click()
    expect(page.get_by_text("What maps pages to frames?")).to_be_visible()
    assert api.started[0] == api.started[1]
    assert (api.started[0]["topic"], api.started[0]["count"], api.started[0]["mistakes"]) == ("paging", 10, False)

    expect(page.get_by_role("button", name="Check")).to_be_disabled()
    page.get_by_label("Inode").check()
    page.get_by_role("button", name="Check").click()
    expect(page.get_by_text("That is not right")).to_be_visible()
    expect(page.get_by_text("The page table does.")).to_be_visible()
    expect(page.get_by_role("radio")).to_have_count(0)
    assert_accessible(page, "a checked question")
    _fits(page)
    page.get_by_role("button", name="Next question").click()
    expect(page.get_by_text("Question 2 of 2")).to_be_visible()

    # Going on later starts at the question that is not answered.
    page.goto(f"{BASE_URL}/student/practice")
    expect(page.get_by_text("1 of 2 answered")).to_be_visible()
    page.get_by_role("link", name="Go on").click()
    page.get_by_label("Your numerical answer").fill("12")
    page.get_by_role("button", name="Check").click()
    expect(page.get_by_text("That is right")).to_be_visible()
    page.get_by_role("button", name="Finish").click()
    expect(page.get_by_text("1 of 2 right")).to_be_visible()
    expect(page.get_by_role("region", name="Questions you got wrong")).to_contain_text("What maps pages to frames?")
    assert api.sent == 2


def test_an_exam_takes_the_answer_off_the_screen(page: Page) -> None:
    api = Api(page)
    page.goto(f"{BASE_URL}/student/practice/31")
    page.get_by_label("Page table").check()
    page.get_by_role("button", name="Check").click()
    expect(page.get_by_text("The page table does.")).to_be_visible()
    api.locked = True
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    expect(page.get_by_text("Practice for this course is closed while you have an exam, until")).to_be_visible()
    expect(page.get_by_text("The page table does.")).to_have_count(0)
    page.goto(f"{BASE_URL}/student/practice")
    expect(page.get_by_text("is closed while you have an exam")).to_be_visible()
    expect(page.get_by_role("button", name="Start", exact=True)).to_have_count(0)
    expect(page.get_by_role("button", name="Practise my mistakes")).to_have_count(0)


def test_my_mistakes(page: Page) -> None:
    api = Api(page)
    page.goto(f"{BASE_URL}/student/practice")
    mine = page.get_by_role("region", name="My mistakes")
    expect(mine).to_contain_text("12 questions to try again")
    mine.get_by_role("button", name="Show the questions").click()
    expect(mine.get_by_role("listitem")).to_contain_text("Right once")
    mine.get_by_role("button", name="Practise my mistakes").click()
    page.wait_for_url("**/student/practice/31")
    assert api.started[0]["mistakes"] is True and api.started[0]["topic"] is None


@pytest.mark.parametrize("available", [0, 6])
def test_nothing_to_practise_or_no_mistakes(page: Page, available: int) -> None:
    api = Api(page)
    api.available, api.mistakes = available, 0
    page.goto(f"{BASE_URL}/student/practice")
    expect(page.get_by_text("No mistakes to try again" if available else "Your faculty have not added practice questions yet")).to_be_visible()

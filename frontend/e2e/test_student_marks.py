"""US-122: a student's internal marks, and the college's switch for them.
The API is a test double at /api."""
from __future__ import annotations

import os
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_dashboards import COLLEGE, PROFILE, _me

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")


def _exam(i, title, state, marks=None, weighted=None, **more):
    return {"exam_id": i, "title": title, "exam_type": f"CIA-{i}", "weightage": "20.00", "out_of": 50,
            "state": state, "marks": marks, "weighted": weighted, **more}


COURSES = [
    {"offering_id": 3, "offering_name": "CS301 Odd 2026", "course_code": "CS301", "course_name": "Operating Systems",
     "term_name": "Odd 2026", "total": "29.50", "maximum": "40.00", "exams": [
         _exam(1, "Unit 1", "scored", 40, "16.00"),
         _exam(2, "Unit 2", "scored", 27, "13.50",
               supplementary={"exam_id": 9, "title": "Second chance", "out_of": 40}),
         _exam(3, "Unit 3", "not_published")]},
    {"offering_id": 4, "offering_name": "CS351 Odd 2026", "course_code": "CS351", "course_name": "Machine Learning",
     "term_name": "Odd 2026", "total": "0.00", "maximum": "20.00", "exams": [_exam(4, "ML 1", "absent", None, "0.00")]},
]


class Api:
    def __init__(self, page: Page, role: str = "student", marks: dict | None = None, shown: bool = True) -> None:
        self.role, self.shown, self.fail = role, shown, False
        self.marks = marks or {"enabled": True, "courses": COURSES}
        page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
        page.route(f"{API_ORIGIN}/**", self.handle)

    def handle(self, route) -> None:
        path = urlparse(route.request.url).path.removeprefix("/api")
        me = _me([self.role])
        me["colleges"][0]["internal_marks"] = self.shown
        if path == "/institutions/7/student-settings" and route.request.method == "PUT":
            self.shown = route.request.post_data_json["internal_marks"]
        answers = {"/auth/me": me, "/institutions/7/profile": COLLEGE, "/student/profile": PROFILE,
                   "/student/exams": [], "/institutions/7/student-settings": {"internal_marks": self.shown}}
        if path == "/student/internal-marks":
            if self.fail:
                return route.fulfill(status=500, json={"detail": "Something went wrong"})
            return route.fulfill(json=self.marks)
        if path in answers:
            return route.fulfill(json=answers[path])
        route.fulfill(status=404, json={"detail": f"Unexpected {path}"})


def test_marks_of_each_course(page: Page) -> None:
    Api(page)
    page.set_viewport_size({"width": 360, "height": 740})
    page.goto(f"{BASE_URL}/student")
    page.get_by_role("link", name="Open internal marks").click()

    course = page.get_by_role("region", name="CS301 Operating Systems")
    rows = course.get_by_role("listitem")
    expect(rows.nth(0)).to_contain_text("40 of 50 marks")
    expect(rows.nth(0)).to_contain_text("16 of 20")
    expect(rows.nth(1)).to_contain_text("27 of 40 marks")
    expect(rows.nth(1)).to_contain_text("Result of the supplementary exam Second chance")
    expect(rows.nth(2)).to_contain_text("Not published yet")
    expect(course.get_by_test_id("marks-total")).to_contain_text("29.5 of 40")
    expect(page.get_by_role("region", name="CS351 Machine Learning")).to_contain_text("Absent")
    assert page.evaluate("document.documentElement.scrollWidth") <= 360
    back = page.get_by_role("link", name="Dashboard")
    assert back.evaluate("e => e.scrollWidth <= e.clientWidth"), "the text does not fit the button"
    assert_accessible(page, "internal marks")


def test_no_marks_and_a_failed_load(page: Page) -> None:
    api = Api(page, marks={"enabled": True, "courses": []})
    api.fail = True
    page.goto(f"{BASE_URL}/student/marks")
    expect(page.get_by_text("Something went wrong")).to_be_visible()
    api.fail = False
    page.get_by_role("button", name="Try again").click()
    expect(page.get_by_text("No marks yet")).to_be_visible()


def test_hidden_by_the_college(page: Page) -> None:
    Api(page, marks={"enabled": False, "courses": []}, shown=False)
    page.goto(f"{BASE_URL}/student")
    expect(page.get_by_role("heading", name="Results")).to_be_visible()
    expect(page.get_by_role("link", name="Open internal marks")).to_have_count(0)
    page.goto(f"{BASE_URL}/student/marks")
    expect(page.get_by_text("Your college does not show internal marks here.")).to_be_visible()


def test_college_admin_turns_it_off_and_on(page: Page) -> None:
    api = Api(page, role="institution_admin")
    page.goto(f"{BASE_URL}/admin/student-marks")
    page.get_by_role("button", name="Turn off").click()
    expect(page.get_by_text("Internal marks are hidden from students")).to_be_visible()
    assert api.shown is False
    page.get_by_role("button", name="Turn on").click()
    expect(page.get_by_text("Students can see their internal marks")).to_be_visible()
    assert api.shown is True
    assert_accessible(page, "marks for students")


def test_faculty_cannot_change_it(page: Page) -> None:
    Api(page, role="teacher")
    page.goto(f"{BASE_URL}/admin/student-marks")
    expect(page.get_by_text("Only College Admins can change this.")).to_be_visible()
    expect(page.get_by_role("link", name="Marks for students")).to_have_count(0)

"""US-24: people and exams in pages with search on the server. US-15: rules with a topic.
US-26: the global library in the staff menu. The API is a test double at /api."""
from __future__ import annotations

import os
import re
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_dashboards import COLLEGE, _me

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")

STUDENTS = [{"user_id": i, "full_name": f"Student {i:03}", "email": None, "register_number": f"MM-{i:03}",
             "status": "pending" if i == 120 else "active", "roles": ["student"], "joined_at": None,
             "enrollments": [], "teaching": [], "placement": None} for i in range(1, 121)]
EXAMS = [{"id": i, "title": f"Quiz {i}", "status": "draft", "class_group_name": None, "offering_name": "CS301 Odd",
          "exam_type": "Quiz", "start_at": None, "end_at": None, "timezone": "UTC", "duration_minutes": 30}
         for i in range(1, 61)]


class Api:
    def __init__(self, page: Page, role: str = "institution_admin") -> None:
        self.role, self.asked, self.sent = role, [], None
        page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
        page.route(f"{API_ORIGIN}/**", self.handle)

    def page_of(self, rows: list, query: dict) -> dict:
        self.asked.append(query)
        rows = [r for r in rows if query.get("q", "").lower() in str(r).lower()
                and query.get("status") in (None, r["status"])]
        size, no = int(query.get("page_size", 50)), int(query.get("page", 1))
        part = rows[(no - 1) * size:no * size]
        return {"items": part, "total": len(rows), "page": no, "page_size": size,
                "next_page": no + 1 if no * size < len(rows) else None}

    def handle(self, route) -> None:
        url = urlparse(route.request.url)
        path, query = url.path.removeprefix("/api"), {k: v[-1] for k, v in parse_qs(url.query).items()}
        base = "/institutions/7"
        if path == "/auth/me":
            return route.fulfill(json=_me([self.role]))
        if path == f"{base}/profile":
            return route.fulfill(json=COLLEGE)
        if path == f"{base}/members":
            return route.fulfill(json=self.page_of(STUDENTS, query))
        if path == f"{base}/exams" and route.request.method == "POST":
            self.sent = route.request.post_data_json
            return route.fulfill(status=422, json={"detail": "Not saved in this test"})
        if path == f"{base}/exams":
            return route.fulfill(json=self.page_of(EXAMS, query))
        if path == f"{base}/exams/topics":
            assert query == {"course_offering_id": "3", "practice": "false"}
            return route.fulfill(json=[{"name": "fractions", "questions": 4}])
        if path == f"{base}/offerings":
            return route.fulfill(json=[{"id": 3, "name": "CS301 Odd", "course_id": 1, "course_code": "CS301",
                                        "term_name": "Odd", "registered_count": 60, "sections": []}])
        if path == f"{base}/courses/1/outcomes":
            return route.fulfill(json={"can_manage": False, "outcomes": []})
        route.fulfill(json=[])


def test_students_in_pages(page: Page) -> None:
    api = Api(page)
    page.goto(f"{BASE_URL}/admin/people")
    expect(page.get_by_text("1 to 50 of 120")).to_be_visible()
    expect(page.get_by_text("Student 001")).to_be_visible()
    expect(page.get_by_text("Student 051")).to_have_count(0)
    expect(page.get_by_role("button", name="Previous")).to_be_disabled()
    page.get_by_role("button", name="Next").click()
    expect(page.get_by_text("51 to 100 of 120")).to_be_visible()
    page.get_by_role("button", name="Next").click()
    expect(page.get_by_text("101 to 120 of 120")).to_be_visible()
    expect(page.get_by_role("button", name="Next")).to_be_disabled()

    # The search asks the server, and starts at the first page again.
    page.get_by_role("searchbox").or_(page.get_by_label(re.compile("search", re.I))).first.fill("MM-07")
    expect(page.get_by_text("1 to 10 of 10")).to_be_visible()
    assert api.asked[-1]["q"] == "MM-07" and api.asked[-1]["page"] == "1"
    assert all(int(q["page_size"]) <= 200 for q in api.asked)
    assert_accessible(page, "people in pages")


def test_exams_in_pages(page: Page) -> None:
    api = Api(page)
    page.goto(f"{BASE_URL}/admin/exams")
    expect(page.get_by_text("1 to 50 of 60")).to_be_visible()
    assert api.asked[-1]["archived"] == "false"
    page.get_by_role("button", name="Next").click()
    expect(page.get_by_text("Quiz 60")).to_be_visible()
    page.get_by_label(re.compile("search", re.I)).first.fill("nothing like this")
    expect(page.get_by_text(re.compile(" of 60"))).to_have_count(0)


def test_a_rule_with_a_topic(page: Page) -> None:
    api = Api(page, "teacher")
    page.goto(f"{BASE_URL}/admin/exams")
    page.get_by_role("button", name="Create exam").first.click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Exam title").fill("Unit 1")
    dialog.get_by_label("Exam type").select_option("CIA-1")
    dialog.get_by_label("Weightage").fill("20")
    dialog.get_by_label("Rule 1 topic").fill(" fractions ")
    expect(page.locator("#exam-topics option")).to_have_attribute("value", "fractions")
    dialog.get_by_role("button", name="Create draft").click()
    expect(dialog.get_by_text("Not saved in this test")).to_be_visible()
    assert api.sent["distribution"][0]["topic"] == "fractions"


def test_global_library_in_the_menu(page: Page) -> None:
    Api(page, "teacher")
    page.goto(f"{BASE_URL}/admin")
    links = page.get_by_role("link", name="Global library")
    expect(links).to_have_count(1)
    links.click()
    expect(page).to_have_url(f"{BASE_URL}/admin/global")
    expect(page.get_by_role("heading", name="Global library").first).to_be_visible()
    # Only reviewers make and decide shared questions.
    expect(page.get_by_role("tab")).to_have_count(0)

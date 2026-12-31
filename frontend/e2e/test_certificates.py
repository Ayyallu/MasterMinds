"""US-130 and US-131 in the browser: skill tests, certificates and the public
check page. The API is a test double at /api."""
from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import pytest
from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_dashboards import COLLEGE, PROFILE, _me

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
NUMBER = "7K2M-9QXA-31TB-VW8D"
VALID = {"id": 1, "status": "valid", "skill": "Python programming", "exam_title": "Python basics", "college": "ABC College",
         "issued_on": "2026-12-31", "reason": None, "name": "பிரியா கண்ணன்", "number": NUMBER, "has_logo": False,
         "institution_id": 7, "check_url": f"https://exams.example.com/certificate?number={NUMBER}"}
WITHDRAWN = {"id": 2, "status": "withdrawn", "skill": "SQL", "exam_title": "SQL", "college": "ABC College",
             "issued_on": "2026-11-02", "reason": "Wrong paper"}
SCORE = WITHDRAWN | {"id": 3, "status": "score", "skill": "Linux", "exam_title": "Linux", "reason": None}


class Api:
    def __init__(self, page: Page, role: str = "student") -> None:
        self.role = role
        self.calls: list[tuple[str, str, dict | None]] = []
        self.certificates = [VALID, WITHDRAWN, SCORE]
        self.skill_test = {"skill": "Python programming", "pass_percent": 60, "passed": True, "certificate": VALID}
        self.rows = [{"id": 1, "number": NUMBER, "full_name": "Priya", "register_number": "23CS001",
                      "issued_on": "2026-12-31", "status": "valid", "reason": None}]
        if role:
            page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
        page.route(f"{API_ORIGIN}/**", self.handle)

    def handle(self, route) -> None:
        method = route.request.method
        path = urlparse(route.request.url).path.removeprefix("/api")
        body = route.request.post_data_json if method != "GET" and route.request.post_data else None
        self.calls.append((method, path, body))
        exam = {"id": 4, "title": "Python basics", "status": "published", "exam_type": "Skill test", "skill_name": "Python programming",
                "pass_percent": 60, "class_group_name": None, "results_published": True}
        if path == "/auth/me":
            return route.fulfill(json=_me([self.role]))
        if path == "/student/certificates":
            return route.fulfill(json={"certificates": self.certificates})
        if path == "/attempts/31/result":
            return route.fulfill(json={
                "attempt_id": 31, "exam_id": 4, "exam_title": "Python basics", "practice": False, "attempt_no": 1,
                "total_marks": 20, "awarded_marks": 12, "skill_test": self.skill_test, "questions": []})
        if path.startswith("/public/certificates/"):
            number = path.rsplit("/", 1)[1]
            if number == NUMBER:
                return route.fulfill(json={"valid": True, "name": "Priya", "skill": "Python programming",
                                           "college": "ABC College", "issued_on": "2026-12-31"})
            if number == "ENDED":
                return route.fulfill(json={"valid": False})
            return route.fulfill(status=404, json={"detail": "No certificate has this number"})
        if path == "/institutions/7/exams" and method == "GET":
            return route.fulfill(json=[exam])
        if path == "/institutions/7/exams" and method == "POST":
            return route.fulfill(status=201, json=exam | {"id": 5, "status": "draft"})
        if path == "/institutions/7/offerings":
            return route.fulfill(json=[{"id": 3, "name": "CS301 A", "course_id": 5, "course_code": "CS301", "term_name": "Odd",
                                        "registered_count": 4, "sections": []}])
        if path == "/institutions/7/courses/5/outcomes":
            return route.fulfill(json={"can_manage": False, "outcomes": []})
        if path == "/institutions/7/exams/4/report":
            return route.fulfill(json={"exam_id": 4, "exam_title": "Python basics", "exam_status": "published",
                                       "results_published": True, "participants": 0, "completed": 0,
                                       "score_distribution": [], "rows": [], "held": True, "expected": 0,
                                       "absentees": [], "needs_marking": 0, "has_descriptive": False})
        if path == "/institutions/7/exams/4/certificates":
            return route.fulfill(json={"certificates": self.rows})
        if path == "/institutions/7/certificates/1/withdraw":
            self.rows = [self.rows[0] | {"status": "withdrawn", "reason": body["reason"]}]
            return route.fulfill(status=204)
        if path == "/institutions/7/profile":
            return route.fulfill(json=COLLEGE)
        if path == "/student/profile":
            return route.fulfill(json=PROFILE)
        return route.fulfill(json=[])


def _fits(page: Page) -> None:
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def test_my_certificates_and_the_pdf(page: Page) -> None:
    Api(page)
    page.goto(f"{BASE_URL}/student/certificates")
    expect(page.get_by_role("heading", name="My certificates")).to_be_visible()
    expect(page.get_by_text(NUMBER)).to_be_visible()
    expect(page.get_by_text("Your college withdrew this certificate. Reason: Wrong paper")).to_be_visible()
    expect(page.get_by_text("Your score was corrected and is now below the pass mark.")).to_be_visible()
    expect(page.get_by_role("button", name=re.compile("Download certificate"))).to_have_count(1)
    assert_accessible(page, "my certificates")
    with page.expect_download() as info:
        page.get_by_role("button", name="Download certificate for Python programming").click()
    assert info.value.suggested_filename == f"certificate-{NUMBER}.pdf"
    data = Path(info.value.path()).read_bytes()
    assert data.startswith(b"%PDF-1.4") and data.rstrip().endswith(b"%%EOF")
    # The table at the end points to every object.
    start = int(data.rsplit(b"startxref\n", 1)[1].split()[0])
    offsets = re.findall(rb"(\d{10}) 00000 n ", data[start:])
    assert [data[int(o):].split(b" ", 1)[0] for o in offsets] == [b"1", b"2", b"3", b"4", b"5", b"6"]
    assert b"\xff\xd8\xff" in data  # the picture
    if keep := os.getenv("KEEP_CERTIFICATE"):
        Path(keep).write_bytes(data)


def test_the_result_says_whether_i_passed(page: Page) -> None:
    api = Api(page)
    page.goto(f"{BASE_URL}/student/results/31")
    card = page.locator(".card", has=page.get_by_role("heading", name="Skill test: Python programming"))
    expect(card.get_by_text("Passed", exact=True)).to_be_visible()
    expect(card.get_by_role("button", name=re.compile("Download"))).to_be_visible()
    api.skill_test = api.skill_test | {"passed": False, "certificate": None}
    page.reload()
    expect(card.get_by_text("Not passed")).to_be_visible()
    expect(card.get_by_text("Pass mark 60%")).to_be_visible()
    expect(card.get_by_role("button")).to_have_count(0)


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_anybody_can_check_a_certificate(page: Page, theme) -> None:
    api = Api(page, role="")
    page.add_init_script(f"localStorage.setItem('mm_theme', '{theme}');")
    page.set_viewport_size({"width": 360, "height": 780})
    page.goto(f"{BASE_URL}/certificate?number={NUMBER}")
    expect(page.get_by_text("Valid", exact=True)).to_be_visible()
    for text in ("Priya", "Python programming", "ABC College", "December 31, 2026"):
        expect(page.get_by_text(text)).to_be_visible()
    assert page.locator('meta[name="robots"]').get_attribute("content") == "noindex, nofollow"
    _fits(page)
    assert_accessible(page, "check page")
    # Another number: the old answer goes at once.
    page.get_by_label("Certificate number").fill("ENDED")
    expect(page.get_by_text("Priya")).to_have_count(0)
    page.get_by_role("button", name="Check").click()
    expect(page.get_by_text("Not valid", exact=True)).to_be_visible()
    page.get_by_label("Certificate number").fill("1234")
    page.get_by_role("button", name="Check").click()
    expect(page.get_by_text("No certificate has this number.")).to_be_visible()
    assert not any(path == "/auth/me" for _, path, _ in api.calls)


def test_admin_withdraws_a_certificate(page: Page) -> None:
    api = Api(page, role="institution_admin")
    page.goto(f"{BASE_URL}/admin/results?exam=4")
    expect(page.get_by_role("cell", name=NUMBER)).to_be_visible()
    page.get_by_role("button", name="Withdraw the certificate of Priya").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_text("This cannot be undone")).to_be_visible()
    expect(dialog.get_by_role("button", name="Withdraw")).to_be_disabled()
    dialog.get_by_label("Reason").fill("Wrong paper")
    assert_accessible(page, "withdraw dialog")
    dialog.get_by_role("button", name="Withdraw").click()
    expect(page.get_by_text("Withdrawn", exact=True)).to_be_visible()
    expect(page.get_by_text("Wrong paper")).to_be_visible()
    assert ("POST", "/institutions/7/certificates/1/withdraw", {"reason": "Wrong paper"}) in api.calls


def test_faculty_see_but_do_not_withdraw(page: Page) -> None:
    Api(page, role="teacher")
    page.goto(f"{BASE_URL}/admin/results?exam=4")
    expect(page.get_by_role("cell", name=NUMBER)).to_be_visible()
    expect(page.get_by_role("button", name=re.compile("Withdraw"))).to_have_count(0)


def test_write_a_skill_test(page: Page) -> None:
    api = Api(page, role="teacher")
    page.goto(f"{BASE_URL}/admin/exams")
    page.get_by_role("button", name="Create exam").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Exam title").fill("Python basics")
    dialog.get_by_label("Exam type").select_option("Skill test")
    expect(dialog.get_by_label("Weightage")).to_be_disabled()
    dialog.get_by_label("Skill", exact=True).fill("Python programming")
    save = dialog.get_by_role("button", name="Create draft")
    dialog.get_by_label("Pass mark in %").fill("")
    save.click()
    expect(dialog.get_by_text("Enter a pass mark between 1 and 100 percent.")).to_be_visible()
    dialog.get_by_label("Pass mark in %").fill("60")
    save.click()
    expect(dialog).to_have_count(0)
    body = next(b for m, p, b in api.calls if m == "POST" and p == "/institutions/7/exams")
    assert (body["exam_type"], body["skill_name"], body["pass_percent"], body["weightage"]) == (
        "Skill test", "Python programming", 60, 0)


def test_pass_mark_is_shown_before_the_exam(page: Page) -> None:
    api = Api(page)
    exam = {"id": 4, "institution_id": 7, "institution_name": "ABC College", "title": "Python basics", "course_code": "CS301",
            "course_name": "Operating Systems", "offering_name": None, "exam_type": "Skill test", "status": "live",
            "skill_name": "Python programming", "pass_percent": 60, "start_at": datetime.now(timezone.utc).isoformat(),
            "end_at": "2099-01-01T00:00:00Z", "time_zone": "Asia/Kolkata", "duration_minutes": 60, "attempt_limit": 1,
            "results_published": False, "can_start": True, "practice": False, "attempts": []}
    page.route(f"{API_ORIGIN}/student/exams", lambda r: r.fulfill(json=[exam]))
    page.goto(f"{BASE_URL}/student")
    expect(page.get_by_text("Pass mark 60%")).to_be_visible()
    expect(page.get_by_role("link", name="My certificates")).to_be_visible()
    assert api.calls

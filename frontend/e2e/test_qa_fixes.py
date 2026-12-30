"""Failures F4, F6, F7, F8, F11, F13 of docs/QA_ROLES_2026-12-30.md. The API is a test double."""
from __future__ import annotations

import json
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_dashboards import API_ORIGIN, BASE_URL, INST, _me
from test_platform_users import COLLEGE

B = f"/institutions/{INST}"


def _member(uid: int, name: str, roll: str, **kw) -> dict:
    return {"user_id": uid, "full_name": name, "email": None, "register_number": roll, "roles": ["student"],
            "status": "active", "joined_at": "2026-12-01T00:00:00Z", "enrollments": [], "placement": None, **kw}


class Api:
    def __init__(self, me: dict | None, gets: dict) -> None:
        self.me, self.gets = me, gets
        self.calls: list[tuple[str, str, object]] = []

    def handle(self, route) -> None:
        req = route.request
        path = urlparse(req.url).path.removeprefix("/api")
        if req.method != "GET":
            self.calls.append((path, urlparse(req.url).query, json.loads(req.post_data) if req.post_data else None))
        if path == "/auth/me":
            return route.fulfill(json=self.me) if self.me else route.fulfill(status=401, json={"detail": "No"})
        if path == "/auth/login":
            self.me = _me(["teacher"])
            return route.fulfill(json={"access_token": "t2", "refresh_token": None, "mfa_required": False})
        if path == "/auth/logout":
            self.me = None
            return route.fulfill(status=204, body="")
        if path == f"{B}/profile":
            return route.fulfill(json=COLLEGE)
        if path in self.gets:
            return route.fulfill(json=self.gets[path])
        if req.method == "GET":
            return route.fulfill(json=[])
        route.fulfill(status=404, json={"detail": f"Unexpected {req.method} {path}"})


def _open(page: Page, api: Api, path: str) -> None:
    if api.me:
        page.add_init_script("if (!sessionStorage.getItem('seeded')) { sessionStorage.setItem('seeded', '1');"
                             " localStorage.setItem('mm_access_token', 'automation-token'); }")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}{path}")


def test_people_show_where_students_are_placed(page: Page) -> None:
    api = Api(_me(["institution_admin"]), {
        f"{B}/members": [
            _member(1, "Asha Placed", "CS001", placement={"programme": "BTCSE", "batch": "2026-30", "section": "A"}),
            _member(2, "Bala New", "CS002")],
        f"{B}/students": {"items": [], "total": 0, "page": 1, "page_size": 50},
    })
    _open(page, api, "/admin/people")
    placed = page.get_by_role("row").filter(has_text="Asha Placed")
    expect(placed).to_contain_text("BTCSE · 2026-30 · A")
    expect(placed.get_by_role("button", name="Set section")).to_have_count(0)
    new = page.get_by_role("row").filter(has_text="Bala New")
    expect(new).to_contain_text("Not placed yet")
    expect(page.get_by_role("button", name="Enroll")).to_have_count(0)  # no old sections here
    with page.expect_request(lambda r: "/students?" in r.url and "q=CS002" in r.url):
        new.get_by_role("button", name="Set section").click()
    expect(page.get_by_role("tab", name="Student records")).to_have_attribute("aria-selected", "true")
    page.get_by_role("tab", name="Faculty", exact=True).click()
    expect(page.get_by_role("link", name="Open Courses")).to_have_attribute("href", "/admin/courses")
    expect(page.get_by_text("Assign faculty to an old section")).to_have_count(0)


JOINED = {"institution_id": 8, "college": "Beta College", "role": "teacher"}


def test_signed_in_person_joins_a_second_college(page: Page) -> None:
    api = Api(_me(["teacher"]), {"/invitations/accept-signed-in": JOINED})
    _open(page, api, "/invite?token=inv-1")
    expect(page).to_have_url(f"{BASE_URL}/invite")
    page.get_by_role("button", name="I already have an account").click()
    expect(page.get_by_text("You are signed in as Meena Rao (meena@demo.example.com).")).to_be_visible()
    assert_accessible(page, "join with an account")
    page.get_by_role("button", name="Join with this account").click()
    expect(page.get_by_text("You have joined Beta College.")).to_be_visible()
    assert api.calls == [("/invitations/accept-signed-in", "", {"token": "inv-1"})]
    expect(page.get_by_role("link", name="Continue")).to_have_attribute("href", "/admin")
    assert page.evaluate("sessionStorage.getItem('mm_invitation')") is None


def test_signed_out_person_signs_in_and_comes_back(page: Page) -> None:
    api = Api(None, {"/invitations/accept-signed-in": JOINED})
    _open(page, api, "/invite?token=inv-2")
    page.get_by_role("button", name="I already have an account").click()
    page.wait_for_url("**/login?next=%2Finvite")  # the code is never in the address
    page.get_by_label("Email or roll number").fill("meena@demo.example.com")
    page.get_by_label("Password", exact=True).fill("Password123!")
    page.get_by_role("button", name="Sign in").click()
    page.wait_for_url("**/invite")
    page.get_by_role("button", name="Join with this account").click()
    expect(page.get_by_text("You have joined Beta College.")).to_be_visible()
    assert api.calls[-1] == ("/invitations/accept-signed-in", "", {"token": "inv-2"})


def test_phone_number_is_checked_in_the_form(page: Page) -> None:
    errors: list[str] = []
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "pattern" in m.text.lower() else None)
    _open(page, Api(_me([], super_admin=True), {}), "/admin/institutions/new")
    phone = page.locator("input[pattern*='6,32']")
    for value, ok in (("+91 (44) 2345-6789", True), ("call me now", False)):
        phone.fill(value)
        assert phone.evaluate("e => e.checkValidity()") is ok, value
    assert errors == []


def test_approver_sees_the_rules_before_approving(page: Page) -> None:
    exam = {"id": 501, "title": "OS CIA-1", "status": "awaiting_approval", "department_id": 1, "num_questions": 0,
            "frozen": False, "start_at": None, "end_at": None, "class_group_name": None, "offering_name": "CS301 (A)",
            "results_published": False, "rejection_reason": None, "rejected_at": None, "exam_type": "CIA-1",
            "weightage": 20, "duration_minutes": 60, "attempt_limit": 1, "randomize": True, "negative_marking": False,
            "result_release_rule": "manual", "timezone": "Asia/Kolkata", "chosen_question_ids": [9],
            "distribution": [{"count": 3, "type": None, "difficulty": "easy"},
                             {"count": 2, "type": "numerical", "bloom_level": "apply", "co_id": 4, "co_code": "CO2"}]}
    api = Api({**_me(["teacher"]), "hod_department_ids": [1], "hod_by_institution": {str(INST): [1]}},
              {f"{B}/exams/501": exam})
    _open(page, api, "/admin/exams/501")
    rules = page.get_by_test_id("exam-rules")
    expect(rules).to_contain_text("3 × Any type · Easy")
    expect(rules).to_contain_text("2 × Numerical · Apply · CO2")
    expect(page.locator(".stat").filter(has_text="Questions planned")).to_contain_text("6")
    expect(page.get_by_text("Waiting for approval by a College Admin or the Head of Department.", exact=False)).to_be_visible()
    exam.update(exam_type="Practice", weightage=0)
    page.reload()
    expect(page.locator(".stat").filter(has_text="Attempts")).to_contain_text("Unlimited")


def test_academic_structure_fits_a_phone(page: Page) -> None:
    page.set_viewport_size({"width": 375, "height": 740})
    api = Api(_me(["institution_admin"]), {f"{B}/academic-years": [
        {"id": 1, "name": "A long name of an academic year 2026-2027", "is_current": True}]})
    _open(page, api, "/admin/academic")
    edit = page.get_by_role("button", name="Delete academic year A long name", exact=False)
    expect(edit).to_be_in_viewport(ratio=0.9)
    assert page.evaluate("document.documentElement.scrollWidth") <= 375
    # The table scrolls inside its card and the keyboard can reach it.
    box = page.get_by_role("group", name="Table, scroll sideways for more").first
    expect(box).to_have_attribute("tabindex", "0")

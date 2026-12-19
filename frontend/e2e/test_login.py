"""US-47: one sign-in page for everyone. API is a test double at /api."""
from __future__ import annotations

import os
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
FAILED = "Email/roll number or password is incorrect"

USERS = {
    "rao@abc.edu.in": {"id": 2, "full_name": "Dr. Rao", "email": "rao@abc.edu.in", "is_super_admin": False,
                       "roles": ["teacher"], "institution_ids": [5]},
    "ABC:23CS001": {"id": 3, "full_name": "Student One", "email": None, "is_super_admin": False,
                    "roles": ["student"], "institution_ids": [5]},
}


def _api(page: Page, logins: list) -> None:
    state = {"user": None}

    def handle(route) -> None:
        req = route.request
        path = urlparse(req.url).path.removeprefix("/api")
        if path == "/auth/login" and req.method == "POST":
            body = req.post_data_json or {}
            logins.append(body)
            key = body.get("email") or f"{body.get('institution_code')}:{body.get('register_number')}"
            if body.get("password") == "Password123!" and key in USERS:
                state["user"] = USERS[key]
                route.fulfill(status=200, json={"access_token": f"tok-{key}", "refresh_token": None,
                                                 "token_type": "bearer", "mfa_required": False})
            else:
                route.fulfill(status=401, json={"detail": FAILED})
        elif path == "/auth/me":
            if state["user"]:
                route.fulfill(status=200, json=state["user"])
            else:
                route.fulfill(status=401, json={"detail": "Not signed in"})
        elif req.method == "GET":
            route.fulfill(status=200, json=[])
        else:
            route.fulfill(status=200, json={})

    page.route(f"{API_ORIGIN}/**", handle)


def test_bookmark_returns_after_faculty_sign_in(page: Page) -> None:
    logins: list = []
    _api(page, logins)
    page.goto(f"{BASE_URL}/admin/exams")
    expect(page).to_have_url(f"{BASE_URL}/login?next=%2Fadmin%2Fexams")
    expect(page.get_by_label("College code")).to_have_count(0)
    page.get_by_label("Email or roll number").fill("rao@abc.edu.in")
    page.get_by_label("Password").fill("Password123!")
    page.get_by_role("button", name="Sign in").click()
    expect(page).to_have_url(f"{BASE_URL}/admin/exams")
    assert logins[-1] == {"email": "rao@abc.edu.in", "password": "Password123!"}


def test_student_signs_in_with_roll_number_and_lands_on_dashboard(page: Page) -> None:
    logins: list = []
    _api(page, logins)
    page.goto(f"{BASE_URL}/login?college=abc")
    expect(page.get_by_label("College code")).to_have_value("ABC")
    page.get_by_label("Email or roll number").fill("23CS001")
    page.get_by_label("Password").fill("Password123!")
    page.get_by_role("button", name="Sign in").click()
    expect(page).to_have_url(f"{BASE_URL}/student")
    assert logins[-1] == {"institution_code": "ABC", "register_number": "23CS001", "password": "Password123!"}


def test_failures_show_one_message_and_unsafe_next_is_ignored(page: Page) -> None:
    logins: list = []
    _api(page, logins)
    page.goto(f"{BASE_URL}/login?next=%2F%2Fevil.example.com")
    page.get_by_label("Email or roll number").fill("nobody@abc.edu.in")
    page.get_by_label("Password").fill("wrong")
    page.get_by_role("button", name="Sign in").click()
    expect(page.get_by_text(FAILED)).to_be_visible()
    page.get_by_label("Email or roll number").fill("rao@abc.edu.in")
    page.get_by_label("Password").fill("Password123!")
    page.get_by_role("button", name="Sign in").click()
    expect(page).to_have_url(f"{BASE_URL}/admin")

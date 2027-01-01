"""US-47 and US-48: one sign-in page for everyone, with the college worked out. API is a test double at /api."""
from __future__ import annotations

import os
from urllib.parse import parse_qs, urlparse

import pytest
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


# 1x1 transparent PNG.
PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082"
)

COLLEGES = {
    "ABC": {"code": "ABC", "name": "Anna Bharathi College", "city": "Coimbatore", "has_logo": True},
    "XYZ": {"code": "XYZ", "name": "Xavier Institute", "city": "Chennai", "has_logo": False},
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
        elif path == "/public/colleges/ABC/logo":
            route.fulfill(status=200, body=PNG, content_type="image/png")
        elif path.startswith("/public/colleges"):
            code = path.removeprefix("/public/colleges").strip("/").upper()
            if path == "/public/colleges":
                q = (parse_qs(urlparse(req.url).query).get("q") or [""])[0].lower()
                route.fulfill(status=200, json=[c for c in COLLEGES.values() if q in c["name"].lower() or q in c["city"].lower()])
            elif code in COLLEGES:
                route.fulfill(status=200, json=COLLEGES[code])
            else:
                route.fulfill(status=404, json={"detail": "College not found"})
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


def test_college_link_asks_only_for_roll_number_then_is_remembered(page: Page) -> None:
    logins: list = []
    _api(page, logins)
    page.goto(f"{BASE_URL}/login?college=abc")
    card = page.get_by_label("Your college")
    expect(card.get_by_text("Anna Bharathi College")).to_be_visible()
    expect(card.get_by_text("Coimbatore")).to_be_visible()
    logo = card.locator("img")
    expect(logo).to_have_attribute("src", "/api/public/colleges/ABC/logo")
    page.wait_for_function("() => document.querySelector('[aria-label=\"Your college\"] img')?.naturalWidth === 1")
    expect(page.get_by_label("Email or roll number")).to_have_count(0)
    page.get_by_label("Roll number").fill("23CS001")
    page.get_by_label("Password").fill("Password123!")
    page.get_by_role("button", name="Sign in").click()
    expect(page).to_have_url(f"{BASE_URL}/student")
    assert logins[-1] == {"institution_code": "ABC", "register_number": "23CS001", "password": "Password123!"}

    # Next visit on this device: the college is pre-selected.
    # Leave the dashboard first, so its own signed-out redirect cannot race this navigation.
    page.goto("about:blank")
    page.add_init_script("localStorage.removeItem('mm_access_token')")
    page.goto(f"{BASE_URL}/login")
    expect(page.get_by_label("Your college").get_by_text("Anna Bharathi College")).to_be_visible()
    # "Not your college?" switches to the search.
    page.get_by_role("button", name="Not your college?").click()
    page.get_by_label("Email or roll number").fill("21IT004")
    page.get_by_label("Find your college").fill("chen")
    page.get_by_role("button", name="Xavier Institute, Chennai").click()
    expect(page.get_by_label("Your college").get_by_text("Xavier Institute")).to_be_visible()
    assert page.evaluate("localStorage.getItem('mm_last_college')") is None


def test_unknown_college_link_falls_back_to_search(page: Page) -> None:
    _api(page, [])
    page.goto(f"{BASE_URL}/login?college=NOPE")
    expect(page.get_by_text("This college link isn't recognised.")).to_be_visible()
    page.get_by_label("Email or roll number").fill("23CS001")
    page.get_by_label("Find your college").fill("an")
    expect(page.get_by_role("button", name="Anna Bharathi College, Coimbatore")).to_have_count(0)  # under 3 letters
    page.get_by_label("Find your college").fill("anna")
    expect(page.get_by_role("button", name="Anna Bharathi College, Coimbatore")).to_be_visible()


@pytest.mark.parametrize("target", ["/%09/evil.example.com", "/%0A%5Cevil.example.com", "/x/..//evil.example.com",
                                    "/%5Cevil.example.com", "/x/../login", "/%09api/auth/me"])
def test_next_never_leaves_the_app(page: Page, target: str) -> None:
    """Security review 2027-01-01: browsers drop tabs and line breaks from an address."""
    _api(page, [])
    away: list = []
    page.route("**://evil.example.com/**", lambda route: (away.append(route.request.url), route.abort()))
    page.goto(f"{BASE_URL}/login?next={target}")
    page.get_by_label("Email or roll number").fill("rao@abc.edu.in")
    page.get_by_label("Password").fill("Password123!")
    page.get_by_role("button", name="Sign in").click()
    expect(page).to_have_url(f"{BASE_URL}/admin")
    assert away == []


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

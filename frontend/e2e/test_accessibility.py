"""US-50: axe finds no serious or critical issues on the login, student
dashboard and exam screens, in light and dark themes. API is a test double."""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import pytest
from playwright.sync_api import Page, expect

from a11y import assert_accessible

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")

# 1x1 PNG.
PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082"
)
COLLEGE = {"code": "ABC", "name": "Anna Bharathi College", "city": "Coimbatore", "has_logo": True}
PROFILE = {
    "id": 77, "name": "Anna Bharathi College", "code": "ABC", "status": "active", "institution_type": "college",
    "affiliation": None, "established_year": 1998, "head_name": None, "email": None, "phone": None,
    "website": None, "address_line1": None, "address_line2": None, "city": "Coimbatore", "state": None,
    "postal_code": None, "country": None, "time_zone": "Asia/Kolkata", "has_logo": True,
    "created_at": "2026-01-01T00:00:00Z", "updated_at": None,
}


def _iso(minutes: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat()


def _attempt() -> dict:
    return {
        "id": 601, "exam_id": 501, "status": "in_progress", "attempt_no": 1,
        "started_at": _iso(0), "deadline_at": _iso(30), "submitted_at": None, "seconds_remaining": 1800,
        "questions": [
            {"question_version_id": 701, "type": "single_mcq", "text": "What is 2 + 2?", "marks": 2,
             "options": [{"id": 801, "text": "3"}, {"id": 802, "text": "4"}], "answer": None},
            {"question_version_id": 702, "type": "numerical", "text": "Speed of light in km/s (approx)?", "marks": 3,
             "options": [], "answer": None},
        ],
    }


def _api(page: Page, signed_in: bool) -> None:
    def handle(route) -> None:
        req = route.request
        path = urlparse(req.url).path.removeprefix("/api")
        if path == "/public/colleges/ABC":
            route.fulfill(status=200, json=COLLEGE)
        elif path.endswith("/logo"):
            route.fulfill(status=200, body=PNG, content_type="image/png")
        elif path == "/public/colleges":
            route.fulfill(status=200, json=[COLLEGE])
        elif path == "/auth/me":
            if signed_in:
                route.fulfill(status=200, json={"id": 9001, "full_name": "Student One", "email": None,
                                                 "is_super_admin": False, "roles": ["student"], "institution_ids": [77]})
            else:
                route.fulfill(status=401, json={"detail": "Not signed in"})
        elif path == "/institutions/77/profile":
            route.fulfill(status=200, json=PROFILE)
        elif path == "/student/exams":
            route.fulfill(status=200, json=[
                {"id": 501, "institution_id": 77, "institution_name": "Anna Bharathi College",
                 "title": "CS301 CIA-1", "status": "live", "start_at": _iso(-5), "end_at": _iso(55),
                 "duration_minutes": 30, "attempt_limit": 1, "results_published": False, "can_start": True,
                 "attempts": []},
                {"id": 502, "institution_id": 77, "institution_name": "Anna Bharathi College",
                 "title": "MA201 Quiz", "status": "published", "start_at": _iso(-3000), "end_at": _iso(-2900),
                 "duration_minutes": 20, "attempt_limit": 1, "results_published": True, "can_start": False,
                 "attempts": [{"id": 590, "attempt_no": 1, "status": "submitted", "started_at": _iso(-3000),
                               "submitted_at": _iso(-2990)}]},
            ])
        elif path == "/attempts/601" and req.method == "GET":
            route.fulfill(status=200, json=_attempt())
        else:
            route.fulfill(status=404, json={"detail": "Not found"})

    page.route(f"{API_ORIGIN}/**", handle)


def _theme(page: Page, theme: str, signed_in: bool) -> None:
    script = f"localStorage.setItem('mm_theme', '{theme}');"
    if signed_in:
        script += "localStorage.setItem('mm_access_token', 'playwright-access-token');"
    page.add_init_script(script)
    _api(page, signed_in)


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_login_screens(page: Page, theme: str) -> None:
    _theme(page, theme, signed_in=False)
    page.goto(f"{BASE_URL}/login")
    expect(page.get_by_role("heading", name="Sign in")).to_be_visible()
    assert page.evaluate("document.documentElement.dataset.theme") == theme
    page.get_by_label("Email or roll number").fill("23CS001")
    page.get_by_label("Find your college").fill("anna")
    expect(page.get_by_role("button", name="Anna Bharathi College, Coimbatore")).to_be_visible()
    assert_accessible(page, f"login with search ({theme})")
    page.goto(f"{BASE_URL}/login?college=ABC")
    expect(page.get_by_label("Roll number")).to_be_visible()
    page.get_by_label("Roll number").fill("23CS001")
    page.get_by_label("Password").fill("wrong")
    assert_accessible(page, f"login with college ({theme})")


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_student_dashboard_shows_college_branding(page: Page, theme: str) -> None:
    _theme(page, theme, signed_in=True)
    page.goto(f"{BASE_URL}/student")
    expect(page.get_by_text("CS301 CIA-1", exact=True)).to_be_visible()
    header = page.locator("header.topbar")
    expect(header.get_by_text("Anna Bharathi College")).to_be_visible()
    expect(header.locator("img")).to_be_visible()
    assert_accessible(page, f"student dashboard ({theme})")


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_exam_screen(page: Page, theme: str) -> None:
    _theme(page, theme, signed_in=True)
    page.goto(f"{BASE_URL}/student/attempts/601")
    expect(page.get_by_text("What is 2 + 2?")).to_be_visible()
    assert_accessible(page, f"exam screen ({theme})")


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_landing_page(page: Page, theme: str) -> None:
    _api(page, signed_in=False)
    _theme(page, theme, signed_in=False)
    page.goto(f"{BASE_URL}/")
    expect(page.get_by_role("heading", level=1)).to_have_text("College exams, from the question paper to the published marks")
    for name, href in (("Take an exam", "/student"), ("Register as a student", "/student/register"),
                       ("Register your institution", "/register-institution"), ("Manage an institution", "/admin")):
        expect(page.get_by_role("link", name=name)).to_have_attribute("href", href)
    # The picture of the exam screen is not read aloud.
    preview = page.locator(".exam-preview")
    expect(preview).to_be_visible()
    expect(preview).to_have_attribute("aria-hidden", "true")
    assert_accessible(page, f"landing page ({theme})")


def test_theme_choice_is_remembered(page: Page) -> None:
    _api(page, signed_in=True)
    page.add_init_script("localStorage.setItem('mm_access_token', 'playwright-access-token');")
    page.emulate_media(color_scheme="dark")
    page.goto(f"{BASE_URL}/student")
    expect(page.get_by_text("CS301 CIA-1", exact=True)).to_be_visible()
    assert page.evaluate("document.documentElement.dataset.theme") == "dark"  # follows the device
    page.get_by_label("Theme").select_option("light")
    assert page.evaluate("document.documentElement.dataset.theme") == "light"
    page.reload()
    expect(page.get_by_text("CS301 CIA-1", exact=True)).to_be_visible()
    assert page.evaluate("document.documentElement.dataset.theme") == "light"


def test_axe_check_catches_low_contrast(page: Page) -> None:
    """Guard against a silently passing check."""
    _theme(page, "light", signed_in=False)
    page.goto(f"{BASE_URL}/login")
    expect(page.get_by_role("heading", name="Sign in")).to_be_visible()
    page.evaluate("""() => {
        const p = document.createElement('p');
        p.textContent = 'Hard to read';
        p.style.cssText = 'color:#bbbbbb;background:#ffffff';
        document.querySelector('form').appendChild(p);
    }""")
    with pytest.raises(AssertionError, match="color-contrast"):
        assert_accessible(page, "planted low contrast")


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_faculty_header_shows_college_branding(page: Page, theme: str) -> None:
    page.add_init_script(f"localStorage.setItem('mm_theme', '{theme}');"
                         "localStorage.setItem('mm_access_token', 'playwright-access-token');")

    def handle(route) -> None:
        path = urlparse(route.request.url).path.removeprefix("/api")
        if path == "/auth/me":
            route.fulfill(status=200, json={"id": 2, "full_name": "Dr. Rao", "email": "rao@abc.edu.in",
                                             "is_super_admin": False, "roles": ["teacher"], "institution_ids": [77]})
        elif path == "/institutions/77/profile":
            route.fulfill(status=200, json=PROFILE)
        elif path.endswith("/logo"):
            route.fulfill(status=200, body=PNG, content_type="image/png")
        else:
            route.fulfill(status=200, json=[])

    page.route(f"{API_ORIGIN}/**", handle)
    page.goto(f"{BASE_URL}/admin")
    header = page.locator("header.topbar")
    expect(header.get_by_text("Anna Bharathi College")).to_be_visible()
    expect(header.locator("img")).to_be_visible()
    assert_accessible(page, f"faculty dashboard ({theme})")

"""US-44: Super Admin creates faculty and students in a college from the Institutions page.
The API is a test double at /api."""
from __future__ import annotations

import json
import os
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

from a11y import assert_accessible

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")

COLLEGE = {
    "id": 7, "name": "ABC Engineering", "code": "ABCE", "status": "active", "institution_type": "college",
    "affiliation": None, "established_year": None, "head_name": None, "email": "office@abc.example.com",
    "phone": None, "website": None, "address_line1": None, "address_line2": None, "city": "Chennai",
    "state": "TN", "postal_code": None, "country": "India", "time_zone": "Asia/Kolkata", "has_logo": False,
    "created_at": "2026-01-01T00:00:00Z", "updated_at": None,
}
OPTIONS = {
    "departments": [{"id": 3, "name": "CSE", "code": "CSE"}],
    "programmes": [{"id": 5, "code": "BTCSE", "name": "B.Tech CSE", "semesters": 8, "batches": [
        {"id": 11, "name": "2023-27", "current_semester": 3,
         "sections": [{"id": 21, "name": "A"}, {"id": 22, "name": "B"}]}]}],
}


class FakeApi:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict | None]] = []
        self.rolls: set[str] = {"23CS001"}

    def handle(self, route) -> None:
        req = route.request
        path = urlparse(req.url).path.removeprefix("/api")
        body = json.loads(req.post_data) if req.post_data else None
        if req.method != "GET":
            self.calls.append((req.method, path, body))
        if path == "/auth/me":
            return route.fulfill(json={
                "id": 1, "full_name": "Root Admin", "email": "root@demo.example.com", "is_super_admin": True,
                "roles": ["super_admin"], "institution_ids": [], "mfa_enabled": True, "mfa_setup_required": False})
        if path == "/admin/institutions":
            return route.fulfill(json=[COLLEGE])
        if path == "/admin/institutions/7/user-options":
            return route.fulfill(json=OPTIONS)
        if path == "/admin/institutions/7/users" and req.method == "POST":
            if "student" in body["roles"]:
                if body["roll_number"].upper() in self.rolls:
                    return route.fulfill(status=409, json={"detail": "This roll number is already used in this college"})
                self.rolls.add(body["roll_number"].upper())
                return route.fulfill(status=201, json={
                    "user_id": 51, "full_name": body["full_name"], "institution_code": "ABCE",
                    "roll_number": body["roll_number"], "email_sent": False, "token": "one-time-token-xyz",
                    "expires_at": "2026-12-27T00:00:00Z"})
            return route.fulfill(status=201, json={
                "user_id": 50, "full_name": body["full_name"], "institution_code": "ABCE", "roll_number": None,
                "email_sent": True, "sent_to": body["email"], "expires_at": "2026-12-27T00:00:00Z"})
        route.fulfill(status=404, json={"detail": f"Unexpected {req.method} {path}"})


def _open(page: Page, api: FakeApi) -> None:
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}/admin/institutions")


def test_super_admin_creates_faculty(page: Page) -> None:
    api = FakeApi()
    _open(page, api)
    page.get_by_role("button", name="Add user to ABC Engineering").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("heading", name="Add a user to ABC Engineering")).to_be_visible()
    expect(dialog.get_by_label("Department (optional)")).to_contain_text("CSE")
    assert_accessible(page, "add user dialog (staff)")
    dialog.get_by_label("Full name").fill("Dr. Rao")
    dialog.get_by_role("button", name="Create user").click()
    expect(dialog.get_by_text("Staff accounts need an email address.")).to_be_visible()
    dialog.get_by_label("Email").fill("rao@abc.example.com")
    dialog.get_by_label("Department (optional)").select_option(label="CSE")
    dialog.get_by_role("button", name="Create user").click()
    expect(dialog.get_by_text("A set-password email was sent to rao@abc.example.com.")).to_be_visible()
    assert ("POST", "/admin/institutions/7/users", {
        "full_name": "Dr. Rao", "email": "rao@abc.example.com", "roles": ["teacher"],
        "central_reviewer": False, "department_id": 3}) in api.calls
    dialog.get_by_role("button", name="Done").click()
    expect(page.get_by_role("dialog")).to_have_count(0)


def test_super_admin_creates_student_and_duplicate_refused(page: Page) -> None:
    api = FakeApi()
    _open(page, api)
    page.get_by_role("button", name="Add user to ABC Engineering").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Student").check()
    dialog.get_by_label("Full name").fill("Asha Rao")
    dialog.get_by_label("Roll number").fill("23CS001")
    dialog.get_by_label("Programme").select_option(label="BTCSE · B.Tech CSE")
    dialog.get_by_label("Batch").select_option(label="2023-27")
    dialog.get_by_label("Section").select_option(label="A")
    expect(dialog.get_by_text("Defaults to the batch's semester 3")).to_be_visible()
    assert_accessible(page, "add user dialog (student)")
    dialog.get_by_role("button", name="Create user").click()
    expect(dialog.get_by_text("This roll number is already used in this college")).to_be_visible()

    dialog.get_by_label("Roll number").fill("23CS002")
    dialog.get_by_role("button", name="Create user").click()
    link = dialog.get_by_label("One-time link")
    expect(link).to_have_value(f"{BASE_URL}/reset-password?token=one-time-token-xyz")
    expect(dialog).to_contain_text("college code ABCE and roll number 23CS002")
    assert ("POST", "/admin/institutions/7/users", {
        "full_name": "Asha Rao", "email": None, "roles": ["student"], "roll_number": "23CS002",
        "programme_id": 5, "batch_id": 11, "section_id": 21, "current_semester": None}) in api.calls

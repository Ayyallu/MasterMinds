"""US-46: the Super Admin searches users across colleges, disables and
re-enables an account with a reason, changes roles and sends an access link.
The API is a test double at /api."""
from __future__ import annotations

import json
import os
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_platform_users import COLLEGE

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")

SUPER = {"id": 1, "full_name": "Root Admin", "email": "root@demo.example.com", "is_super_admin": True,
         "roles": ["super_admin"], "institution_ids": [], "mfa_enabled": True, "mfa_setup_required": False}
COLLEGE_ADMIN = {"id": 5, "full_name": "Asha Admin", "email": "asha@demo.example.com", "is_super_admin": False,
                 "roles": ["institution_admin"], "institution_ids": [7], "hod_department_ids": [],
                 "mfa_enabled": False, "mfa_setup_required": False}


def _user(uid, name, email, code, roles, roll=None, status="active"):
    return {"id": uid, "full_name": name, "email": email, "status": status, "is_super_admin": False,
            "mfa_enabled": False, "platform_roles": [],
            "colleges": [{"institution_id": 7, "code": code, "name": "Demo College", "institution_status": "active",
                          "roll_number": roll, "membership_status": "active", "roles": roles}]}


class FakeApi:
    def __init__(self, me: dict) -> None:
        self.me = me
        self.users = {
            21: _user(21, "Priya Nair", "priya.n@demo.example.com", "DEMO", ["teacher"]),
            22: _user(22, "Priya Kumar", None, "DEMO", ["student"], roll="23CS001"),
        }
        self.calls: list[tuple[str, str, dict | None]] = []
        self.queries: list[dict] = []

    def handle(self, route) -> None:
        req = route.request
        url = urlparse(req.url)
        path = url.path.removeprefix("/api")
        body = json.loads(req.post_data) if req.post_data else None
        if req.method != "GET":
            self.calls.append((req.method, path, body))
        if path == "/auth/me":
            return route.fulfill(json=self.me)
        if path == "/institutions/7/profile":
            return route.fulfill(json=COLLEGE)
        if path == "/admin/institutions":
            return route.fulfill(json=[COLLEGE])
        if path == "/admin/users":
            self.queries.append({k: v[0] for k, v in parse_qs(url.query).items()})
            items = list(self.users.values())
            return route.fulfill(json={"items": items, "total": len(items), "page": 1, "page_size": 50, "pages": 1})
        if path.startswith("/admin/users/"):
            uid = int(path.split("/")[3])
            user = self.users[uid]
            if path.endswith("/disable"):
                user["status"] = "disabled"
            elif path.endswith("/enable"):
                user["status"] = "active"
            elif path.endswith("/roles"):
                user["colleges"][0]["roles"] = sorted(body["roles"])
            elif path.endswith("/reset-password"):
                if body.get("new_password"):
                    return route.fulfill(json={"user_id": uid, "method": "set_by_admin", "email_sent": False})
                sent = {"email_sent": True, "sent_to": user["email"]} if user["email"] else {"email_sent": False, "token": "rst-9"}
                return route.fulfill(json={"user_id": uid, "method": "link", "expires_at": "2026-12-31T10:00:00+00:00", **sent})
            elif path.endswith("/access-link"):
                if user["email"]:
                    return route.fulfill(json={"user_id": uid, "email_sent": True, "sent_to": user["email"],
                                               "expires_at": "2026-12-28T10:00:00+00:00"})
                return route.fulfill(json={"user_id": uid, "email_sent": False, "token": "tok-123",
                                           "expires_at": "2026-12-28T10:00:00+00:00"})
            return route.fulfill(json=user)
        if req.method == "GET" and path.startswith("/institutions/7/"):
            return route.fulfill(json=[])
        route.fulfill(status=404, json={"detail": f"Unexpected {req.method} {path}"})


def _open(page: Page, api: FakeApi) -> None:
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}/admin/users")


def test_search_disable_enable_and_roles(page: Page) -> None:
    api = FakeApi(SUPER)
    _open(page, api)
    page.get_by_label("Name, email or roll number").fill("priya")
    page.get_by_label("College").select_option(value=str(COLLEGE["id"]))
    page.get_by_role("button", name="Search").click()
    expect(page.get_by_test_id("users-total")).to_have_text("2 users · page 1 of 1 · 50 per page")
    assert api.queries[-1] == {"q": "priya", "institution_id": str(COLLEGE["id"]), "page": "1"}
    expect(page.get_by_text("Roll 23CS001")).to_be_visible()
    assert_accessible(page, "user search results")

    page.get_by_role("button", name="Disable Priya Nair").click()
    disable = page.get_by_role("button", name="Disable account")
    expect(disable).to_be_disabled()
    page.get_by_label("Reason").fill("Reported a lost phone")
    assert_accessible(page, "disable dialog")
    disable.click()
    expect(page.get_by_text("Priya Nair is disabled and signed out.")).to_be_visible()
    assert ("POST", "/admin/users/21/disable", {"reason": "Reported a lost phone"}) in api.calls

    page.get_by_role("button", name="Enable Priya Nair").click()
    page.get_by_label("Reason").fill("Verified by phone call")
    page.get_by_role("button", name="Enable account").click()
    expect(page.get_by_text("Priya Nair is enabled.")).to_be_visible()

    # Students cannot be given staff roles, so only staff rows offer it.
    expect(page.get_by_role("button", name="Change roles of Priya Kumar in DEMO")).to_have_count(0)
    page.get_by_role("button", name="Change roles of Priya Nair in DEMO").click()
    page.get_by_label("College Admin").check()
    page.get_by_label("Reason").fill("Covering for the principal")
    page.get_by_role("button", name="Save roles").click()
    expect(page.get_by_text("Roles of Priya Nair updated.")).to_be_visible()
    assert ("PUT", "/admin/users/21/roles", {"institution_id": 7, "roles": ["institution_admin", "teacher"],
                                             "reason": "Covering for the principal"}) in api.calls


def test_access_link_emailed_or_shown_once(page: Page) -> None:
    api = FakeApi(SUPER)
    _open(page, api)
    page.get_by_role("button", name="Search").click()
    page.get_by_role("button", name="Send access link to Priya Nair").click()
    expect(page.get_by_text("Access link emailed to priya.n@demo.example.com.")).to_be_visible()
    page.get_by_role("button", name="Send access link to Priya Kumar").click()
    expect(page.get_by_role("textbox", name="Access link")).to_have_value(f"{BASE_URL}/reset-password?token=tok-123")


def test_college_admin_does_not_get_cross_college_search(page: Page) -> None:
    api = FakeApi(COLLEGE_ADMIN)
    _open(page, api)
    expect(page.get_by_text("Only the Super Admin can search users across colleges.")).to_be_visible()
    expect(page.get_by_role("link", name="Users", exact=True)).to_have_count(0)
    expect(page.get_by_role("link", name="People")).to_be_visible()
    assert api.queries == []


def test_reset_password_by_link_or_new_password(page: Page) -> None:
    api = FakeApi(SUPER)
    _open(page, api)
    page.get_by_label("Name, email or roll number").fill("priya")
    page.get_by_role("button", name="Search", exact=True).click()

    # By link: a user with an email gets it by email.
    page.get_by_role("button", name="Reset password of Priya Nair").click()
    dialog = page.get_by_role("dialog")
    confirm = dialog.get_by_role("button", name="Reset password", exact=True)
    expect(confirm).to_be_disabled()
    dialog.get_by_label("Reason").fill("Forgot password")
    assert_accessible(page, "reset password dialog")
    confirm.click()
    expect(dialog.get_by_text("emailed to priya.n@demo.example.com")).to_be_visible()
    assert api.calls[-1] == ("POST", "/admin/users/21/reset-password", {"reason": "Forgot password"})
    dialog.get_by_role("button", name="Done").click()

    # By setting a password: generated, shown once, sent to the API.
    page.get_by_role("button", name="Reset password of Priya Kumar").click()
    dialog.get_by_label("Set a new password now").check()
    dialog.get_by_label("Reason").fill("No email address")
    expect(confirm).to_be_disabled()
    dialog.get_by_role("button", name="Generate").click()
    value = dialog.get_by_label("New password", exact=True).input_value()
    assert len(value) == 12
    confirm.click()
    expect(dialog.get_by_text("they must replace it when they sign in")).to_be_visible()
    expect(dialog.get_by_label("New password", exact=True)).to_have_value(value)
    assert api.calls[-1][2] == {"reason": "No email address", "new_password": value}

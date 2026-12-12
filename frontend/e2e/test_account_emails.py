"""US-04: People screen shows "sent" when the server emailed the link, and the
one-time link only when it didn't. Runs against an API test double."""
from __future__ import annotations

import os
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", "http://localhost:8000")
INSTITUTION_ID = 78
CORS = {
    "access-control-allow-origin": BASE_URL,
    "access-control-allow-credentials": "true",
    "access-control-allow-headers": "authorization,content-type",
    "access-control-allow-methods": "GET,POST,PUT,DELETE,OPTIONS",
}


def _member(uid: int, name: str, email: str | None, role: str) -> dict:
    return {
        "user_id": uid, "full_name": name, "email": email, "register_number": None,
        "roles": [role], "status": "active", "joined_at": "2026-01-01T00:00:00Z", "enrollments": [],
    }


class FakeApi:
    def __init__(self, email_works: bool) -> None:
        self.email_works = email_works
        self.invites: list[dict] = []

    def handle(self, route) -> None:
        req = route.request
        path, method = urlparse(req.url).path, req.method
        base = f"/institutions/{INSTITUTION_ID}"
        if method == "OPTIONS":
            return route.fulfill(status=204, headers=CORS)
        if path == "/auth/me":
            return self._ok(route, {
                "id": 9005, "full_name": "Automation Admin", "email": "admin@demo.example.com",
                "is_super_admin": False, "roles": ["institution_admin"], "institution_ids": [INSTITUTION_ID],
            })
        if path == f"{base}/members":
            role = "teacher" if "role=teacher" in req.url else "student"
            rows = [_member(31, "Tara Teacher", "tara@demo.example.com", "teacher")] if role == "teacher" else []
            return self._ok(route, rows)
        if path in (f"{base}/teacher-assignments", f"{base}/class-groups"):
            return self._ok(route, [])
        if path == f"{base}/invitations" and method == "POST":
            body = req.post_data_json
            self.invites.append(body)
            sent = self.email_works and bool(body.get("email"))
            res = {"id": 1, "role": body["role"], "status": "pending", "email": body.get("email"), "email_sent": sent}
            if not sent:
                res["invitation_token"] = "inv-token-123"
            return self._ok(route, res, 201)
        if path == f"{base}/members/31/access-link" and method == "POST":
            if self.email_works:
                return self._ok(route, {"expires_at": "2027-01-01T00:00:00Z", "email_sent": True,
                                        "sent_to": "tara@demo.example.com"}, 201)
            return self._ok(route, {"expires_at": "2027-01-01T00:00:00Z", "email_sent": False,
                                    "token": "reset-token-456"}, 201)
        route.fulfill(status=404, json={"detail": f"Unexpected {method} {path}"}, headers=CORS)

    @staticmethod
    def _ok(route, payload, status: int = 200) -> None:
        route.fulfill(status=status, json=payload, headers=CORS)


def _open_people(page: Page, api: FakeApi) -> None:
    page.add_init_script(
        "localStorage.setItem('mm_access_token', 'automation-admin-token');"
        "localStorage.setItem('mm_refresh_token', 'automation-admin-refresh');"
    )
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}/admin/people")


def test_invitation_and_password_link_are_emailed(page: Page) -> None:
    api = FakeApi(email_works=True)
    _open_people(page, api)
    page.get_by_role("tab", name="Invitations").click()
    page.get_by_label("Email").fill("new.teacher@demo.example.com")
    page.get_by_role("button", name="Create invitation").click()
    expect(page.get_by_text("Invitation sent to new.teacher@demo.example.com.")).to_be_visible()
    expect(page.get_by_role("dialog")).to_have_count(0)  # no link to copy
    assert api.invites == [{"role": "teacher", "email": "new.teacher@demo.example.com", "register_number": None}]

    page.get_by_role("tab", name="Teachers & assignments").click()
    page.get_by_role("button", name="Password link").click()
    expect(page.get_by_text("Password link emailed to tara@demo.example.com", exact=False)).to_be_visible()
    expect(page.get_by_role("dialog")).to_have_count(0)


def test_links_shown_once_when_email_not_configured(page: Page) -> None:
    api = FakeApi(email_works=False)
    _open_people(page, api)
    page.get_by_role("tab", name="Invitations").click()
    page.get_by_label("Email").fill("new.teacher@demo.example.com")
    page.get_by_role("button", name="Create invitation").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.locator("input")).to_have_value(f"{BASE_URL}/invite?token=inv-token-123")
    dialog.get_by_role("button", name="Done").click()

    page.get_by_role("tab", name="Teachers & assignments").click()
    page.get_by_role("button", name="Password link").click()
    expect(page.get_by_role("dialog").locator("input")).to_have_value(f"{BASE_URL}/reset-password?token=reset-token-456")

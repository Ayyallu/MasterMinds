"""US-04: People screen shows "sent" when the server emailed the link, and the
one-time link only when it didn't. Runs against an API test double."""
from __future__ import annotations

import os
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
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
        self.rows: list[dict] = []
        self.actions: list[str] = []

    def handle(self, route) -> None:
        req = route.request
        path, method = urlparse(req.url).path.removeprefix("/api"), req.method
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
        if path == f"{base}/invitations" and method == "GET":
            return self._ok(route, self.rows)
        if path.startswith(f"{base}/invitations/") and method == "POST":
            rid, action = path.rsplit("/", 2)[1:]
            self.actions.append(f"{action}:{rid}")
            row = next(r for r in self.rows if r["id"] == int(rid))
            row["status"] = "revoked" if action == "revoke" else "pending"
            res = {**row, "changed": True}
            if action == "resend":
                res.update(email_sent=False, invitation_token="new-token-789")
            return self._ok(route, res)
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

    page.get_by_role("tab", name="Faculty & assignments").click()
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

    page.get_by_role("tab", name="Faculty & assignments").click()
    page.get_by_role("button", name="Password link").click()
    expect(page.get_by_role("dialog").locator("input")).to_have_value(f"{BASE_URL}/reset-password?token=reset-token-456")


def test_admin_revokes_and_resends_invitations(page: Page) -> None:
    """US-22 (gap #9): the Invitations tab lists invitations with Revoke and Re-send."""
    api = FakeApi(email_works=False)
    api.rows = [
        {"id": 7, "email": "lost@demo.example.com", "role": "teacher", "register_number": None, "status": "expired",
         "expires_at": "2026-12-01T00:00:00Z", "created_at": "2026-11-17T00:00:00Z", "created_by_name": "Automation Admin"},
        {"id": 8, "email": "wrong@demo.example.com", "role": "student", "register_number": "23CS009", "status": "pending",
         "expires_at": "2027-01-05T00:00:00Z", "created_at": "2026-12-22T00:00:00Z", "created_by_name": "Automation Admin"},
        {"id": 9, "email": "done@demo.example.com", "role": "teacher", "register_number": None, "status": "accepted",
         "expires_at": "2026-12-30T00:00:00Z", "created_at": "2026-12-16T00:00:00Z", "created_by_name": None},
    ]
    _open_people(page, api)
    page.get_by_role("tab", name="Invitations").click()
    accepted = page.get_by_role("row").filter(has_text="done@demo.example.com")
    expect(accepted).to_contain_text("Accepted")
    expect(accepted.get_by_role("button")).to_have_count(0)

    page.get_by_role("button", name="Revoke invitation for wrong@demo.example.com").click()
    page.get_by_role("dialog").get_by_role("button", name="Revoke").click()
    expect(page.get_by_role("row").filter(has_text="wrong@demo.example.com")).to_contain_text("Revoked")

    page.get_by_role("button", name="Re-send invitation for lost@demo.example.com").click()
    expect(page.get_by_role("dialog").locator("input")).to_have_value(f"{BASE_URL}/invite?token=new-token-789")
    page.get_by_role("dialog").get_by_role("button", name="Done").click()
    expect(page.get_by_role("row").filter(has_text="lost@demo.example.com")).to_contain_text("Pending")
    assert api.actions == ["revoke:8", "resend:7"]

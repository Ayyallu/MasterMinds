"""US-45: Super Admin bulk-imports students or staff into a college, preview first.
The API is a test double at /api."""
from __future__ import annotations

import json
import os
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_platform_users import COLLEGE

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")

STAFF_CSV = "full_name,email,role,department\nDr. Rao,rao@abc.example.com,Faculty,CSE\nMr. Bad,bad@abc.example.com,Dean,CSE\n"


class FakeApi:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def handle(self, route) -> None:
        req = route.request
        path = urlparse(req.url).path.removeprefix("/api")
        body = json.loads(req.post_data) if req.post_data else None
        if path == "/auth/me":
            return route.fulfill(json={
                "id": 1, "full_name": "Root Admin", "email": "root@demo.example.com", "is_super_admin": True,
                "roles": ["super_admin"], "institution_ids": [], "mfa_enabled": True, "mfa_setup_required": False})
        if path == "/admin/institutions":
            return route.fulfill(json=[COLLEGE])
        if path == "/institutions/7/profile":
            return route.fulfill(json=COLLEGE)
        if path == "/admin/institutions/7/import" and req.method == "POST":
            self.calls.append(body)
            committed = body["commit"]
            return route.fulfill(json={
                "kind": body["kind"], "committed": committed, "total_rows": 2, "valid_rows": 1, "error_rows": 1,
                "created": 1, "updated": 0,
                "errors": [{"row": 2, "message": "Unknown role: Dean (use Faculty or College Admin)"}],
                "emails_sent": 0, "emails_not_sent": 1 if committed else 0})
        route.fulfill(status=404, json={"detail": f"Unexpected {req.method} {path}"})


def test_super_admin_previews_then_imports_staff(page: Page, tmp_path) -> None:
    api = FakeApi()
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}/admin/institutions")
    page.get_by_role("button", name="More actions for ABC Engineering").click()
    page.get_by_role("link", name="Import users into ABC Engineering").click()
    expect(page.get_by_role("heading", name="Import users into ABC Engineering")).to_be_visible()

    page.get_by_label("Staff (faculty and college admins)").check()
    csv_file = tmp_path / "staff.csv"
    csv_file.write_text(STAFF_CSV)
    page.get_by_label("Upload a CSV file").set_input_files(str(csv_file))
    expect(page.get_by_label("CSV content")).to_have_value(STAFF_CSV)
    expect(page.get_by_role("button", name="Import", exact=True)).to_be_disabled()

    page.get_by_role("button", name="Check file").click()
    expect(page.get_by_text("Preview (nothing saved yet)")).to_be_visible()
    expect(page.get_by_text("Unknown role: Dean (use Faculty or College Admin)")).to_be_visible()
    assert api.calls[-1] == {"kind": "staff", "csv_text": STAFF_CSV, "commit": False}
    assert_accessible(page, "college import preview")

    page.get_by_role("button", name="Import 1 valid row").click()
    expect(page.get_by_text("Import saved", exact=True)).to_be_visible()
    expect(page.get_by_text("1 new staff member did not get a set-password email")).to_be_visible()
    assert api.calls[-1]["commit"] is True
    expect(page.get_by_role("button", name="Import 1 valid row")).to_be_disabled()

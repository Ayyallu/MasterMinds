"""US-58: the Super Admin resets a whole college's passwords. The API is a test double at /api."""
from __future__ import annotations

import json
import os
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_platform_users import COLLEGE

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
ROOT = "/admin/institutions/7/password-resets"


class FakeApi:
    def __init__(self) -> None:
        self.confirmed: list[dict] = []
        self.refuse_first = False
        self.exam = False
        self.links_ready = True

    def _reset(self) -> dict:
        return {"id": 3, "scope": "students", "reason": "Passwords leaked", "created_at": "2026-12-27T10:00:00+00:00",
                "by_name": "Root Admin", "accounts": 120, "emailed": 118, "links": 2, "without_email": 2,
                "skipped": {"disabled": 4}, "links_ready": self.links_ready,
                "delivery": {"sent": 90, "waiting": 27, "failed": 1, "not_sent": 0}}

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
        if path == f"{ROOT}/preview":
            exams = [{"id": 5, "title": "Mid-semester maths", "start_at": "2026-12-28T04:00:00+00:00"}]
            return route.fulfill(json={
                "scope": body["scope"], "accounts": 120, "emailed": 118, "links": 2, "without_email": 2,
                "skipped": {"disabled": 4, "self": 1}, "email_ready": True, "active": True,
                "blocking_exams": exams if self.exam else []})
        if path == ROOT and req.method == "POST":
            self.confirmed.append(body)
            if self.refuse_first and len(self.confirmed) == 1:
                return route.fulfill(status=400, json={"detail": "The authenticator code is not correct. Nothing was changed."})
            return route.fulfill(status=201, json=self._reset())
        if path == ROOT:
            return route.fulfill(json=[self._reset()] if self.confirmed else [])
        if path == f"{ROOT}/3/links":
            self.links_ready = False
            return route.fulfill(json={"csv": "roll_number,link\r\n23CS001,https://x.example/reset\r\n"})
        route.fulfill(status=404, json={"detail": f"Unexpected {req.method} {path}"})


def _open(page: Page, api: FakeApi) -> None:
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}/admin/institutions")
    page.get_by_role("button", name="More actions for ABC Engineering").click()
    page.get_by_role("link", name="Reset passwords of ABC Engineering").click()
    expect(page.get_by_role("heading", name="Reset the passwords of ABC Engineering")).to_be_visible()


def test_check_confirm_follow_and_download_once(page: Page) -> None:
    api = FakeApi()
    api.refuse_first = True
    _open(page, api)
    page.get_by_role("button", name="Check first").click()
    expect(page.get_by_text("Preview (nothing changed yet)")).to_be_visible()
    expect(page.get_by_text("Disabled accounts: 4")).to_be_visible()
    expect(page.get_by_text("2 people get no email")).to_be_visible()
    assert_accessible(page, "bulk password reset")

    button = page.get_by_role("button", name="Reset 120 accounts")
    page.get_by_label("College code").fill("WRONG")
    page.get_by_label("Reason").fill("Passwords leaked")
    page.get_by_label("Authenticator code").fill("111111")
    expect(button).to_be_disabled()
    page.get_by_label("College code").fill(COLLEGE["code"].lower())
    button.click()
    expect(page.get_by_text("The authenticator code is not correct. Nothing was changed.")).to_be_visible()
    page.get_by_label("Authenticator code").fill("222222")
    button.click()
    expect(page.get_by_text("The old passwords no longer work.")).to_be_visible()
    first, second = api.confirmed
    assert first["idempotency_key"] == second["idempotency_key"]
    assert (second["scope"], second["reason"], second["totp_code"]) == ("students", "Passwords leaked", "222222")

    expect(page.get_by_text("90 sent, 27 waiting, 1 failed")).to_be_visible()
    page.get_by_role("button", name="Download links (2)").click()
    with page.expect_download() as saved:
        page.get_by_role("dialog").get_by_role("button", name="Download links (2)").click()
    assert saved.value.suggested_filename.endswith("-3.csv")
    expect(page.get_by_text("Downloaded", exact=True)).to_be_visible()


def test_an_exam_blocks_students(page: Page) -> None:
    api = FakeApi()
    api.exam = True
    _open(page, api)
    page.get_by_role("button", name="Check first").click()
    expect(page.get_by_text("Mid-semester maths, starts")).to_be_visible()
    expect(page.get_by_label("Authenticator code")).to_have_count(0)


def test_more_menu_with_the_keyboard_and_dialog_above_the_page(page: Page) -> None:
    api = FakeApi()
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}/admin/institutions")
    more = page.get_by_role("button", name="More actions for ABC Engineering")
    item = page.get_by_role("button", name="Disable ABC Engineering")
    expect(item).to_be_hidden()
    more.focus()
    page.keyboard.press("Enter")
    expect(item).to_be_visible()
    assert_accessible(page, "more menu")
    page.keyboard.press("Escape")
    expect(item).to_be_hidden()
    expect(more).to_be_focused()

    # Opened from inside a table, the dialog still covers the bar at the top.
    more.click()
    item.click()
    expect(page.get_by_role("dialog")).to_be_visible()
    on_top = page.evaluate("""() => {
      const bar = document.querySelector('.topbar').getBoundingClientRect();
      const hit = document.elementFromPoint(bar.left + bar.width / 2, bar.top + bar.height / 2);
      return !hit.closest('.topbar');
    }""")
    assert on_top

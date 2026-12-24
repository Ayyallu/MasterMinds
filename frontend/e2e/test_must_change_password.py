"""US-57: after an administrator reset, only a new password opens the portal."""
from __future__ import annotations

import json
from urllib.parse import urlparse

import pytest
from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_dashboards import API_ORIGIN, BASE_URL, _me


@pytest.mark.parametrize(("role", "start"), [("student", "/student"), ("teacher", "/admin/exams")])
def test_new_password_is_needed_first(page: Page, role: str, start: str) -> None:
    state = {"must": True, "blocked": 0, "body": None}

    def handle(route) -> None:
        path = urlparse(route.request.url).path.removeprefix("/api")
        if path == "/auth/me":
            return route.fulfill(json={**_me([role]), "must_change_password": state["must"]})
        if path == "/auth/password/change":
            state["body"] = json.loads(route.request.post_data or "{}")
            state["must"] = False
            return route.fulfill(status=204, body="")
        if state["must"]:
            state["blocked"] += 1
            return route.fulfill(status=403, json={"detail": "Choose a new password"})
        if path == "/student/exams" or path.startswith("/institutions/7/"):
            return route.fulfill(json=[])
        route.fulfill(status=404, json={"detail": path})

    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", handle)
    page.goto(f"{BASE_URL}{start}")
    title = page.get_by_role("heading", name="Choose a new password")
    expect(title).to_be_visible()
    assert state["blocked"] == 0
    assert_accessible(page, "choose a new password")
    page.get_by_label("Current password").fill("Temp-pass-77")
    page.get_by_label("New password", exact=True).fill("My-own-pass-88")
    page.get_by_label("Confirm new password").fill("My-own-pass-88")
    page.get_by_role("button", name="Update password").click()
    expect(title).to_be_hidden()
    assert state["body"] == {"current_password": "Temp-pass-77", "new_password": "My-own-pass-88"}

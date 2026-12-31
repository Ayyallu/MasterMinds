"""US-59: AI keys in the Super Admin portal and a college's own key.
The API is a test double at /api."""
from __future__ import annotations

import json
import os
from urllib.parse import urlparse

import pytest
from playwright.sync_api import Page, expect

from a11y import assert_accessible

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
KEY = "sk-example-only-000000-WXYZ"


class FakeApi:
    def __init__(self, super_admin: bool, roles: list[str] | None = None) -> None:
        self.super_admin = super_admin
        self.roles = roles or ["institution_admin"]
        self.base = "/admin/ai/keys" if super_admin else "/institutions/7/ai/keys"
        self.can_save = True
        self.allowed = True
        self.test = {"ok": True, "message": None}
        self.keys = {p: {"provider": p, "label": label, "default_model": default, "saved": False, "last4": None,
                         "model": None, "in_use": False, "test_ok": None}
                     for p, label, default in (("nvidia", "NVIDIA", "nemo-1"), ("openai", "OpenAI", ""),
                                               ("claude", "Claude", "claude-model"))}
        self.calls: list[tuple[str, str, dict | None]] = []

    def state(self) -> dict:
        used = next((k for k in self.keys.values() if k["in_use"] and self.allowed), None)
        out = {"can_save": self.can_save, "keys": list(self.keys.values()), "active": {
            "provider": used["provider"] if used else "mock", "model": used["model"] if used else "mock-1",
            "configured": True, "source": ("platform" if self.super_admin else "college") if used else "server"}}
        if self.super_admin:
            return {**out, "active_priced": used is None, "colleges": [
                {"institution_id": 7, "name": "ABC Engineering", "code": "ABCE", "allowed": self.allowed,
                 "provider": "claude", "model": "claude-model"}]}
        return {**out, "allowed": self.allowed}

    def handle(self, route) -> None:
        req = route.request
        path = urlparse(req.url).path.removeprefix("/api")
        body = json.loads(req.post_data) if req.post_data else None
        if req.method != "GET":
            self.calls.append((req.method, path, body))
        if path == "/auth/me":
            return route.fulfill(json={
                "id": 1, "full_name": "Asha Admin", "email": "asha@demo.example.com",
                "is_super_admin": self.super_admin, "roles": ["super_admin"] if self.super_admin else self.roles,
                "institution_ids": [] if self.super_admin else [7], "mfa_enabled": True, "mfa_setup_required": False,
                "colleges": [] if self.super_admin else [{"id": 7, "code": "ABCE", "name": "ABC Engineering"}],
                "roles_by_institution": {} if self.super_admin else {"7": self.roles}, "last_institution_id": None})
        if path == self.base:
            return route.fulfill(json=self.state())
        if path == f"{self.base}/colleges/7":
            self.allowed = body["allowed"]
            return route.fulfill(json={"institution_id": 7, "allowed": self.allowed})
        if path.startswith(f"{self.base}/"):
            provider, _, action = path.removeprefix(f"{self.base}/").partition("/")
            k = self.keys[provider]
            if action == "models":
                return route.fulfill(json={"models": ["model-a", "model-b"]})
            if action == "test":
                k["test_ok"] = self.test["ok"]
                return route.fulfill(json=self.test)
            if req.method == "DELETE":
                k.update(saved=False, last4=None, model=None, in_use=False, test_ok=None)
                return route.fulfill(status=204)
            if body["in_use"]:
                for other in self.keys.values():
                    other["in_use"] = False
            k.update(saved=True, model=body["model"], in_use=body["in_use"],
                     last4=body["api_key"][-4:] if body["api_key"] else k["last4"])
            return route.fulfill(json=k)
        route.fulfill(status=404, json={"detail": f"Unexpected {req.method} {path}"})


def _open(page: Page, api: FakeApi) -> None:
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}/admin/ai-keys")
    expect(page.get_by_role("heading", name="AI keys", exact=True)).to_be_visible()


def test_super_admin_adds_tests_and_removes_a_key(page: Page) -> None:
    api = FakeApi(super_admin=True)
    _open(page, api)
    expect(page.get_by_test_id("ai-active")).to_contain_text("Demo mode")
    assert_accessible(page, "AI keys page")

    page.get_by_role("button", name="Add key for OpenAI").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("button", name="Save and test").click()
    expect(dialog.get_by_text("Enter an API key", exact=True)).to_be_visible()
    field = dialog.get_by_label("API key")
    expect(field).to_have_attribute("type", "password")
    field.fill(KEY)
    dialog.get_by_role("button", name="Load models").click()
    expect(dialog.get_by_text("2 models found", exact=False)).to_be_visible()
    dialog.get_by_label("Model", exact=True).fill("model-b")
    assert_accessible(page, "AI key dialog")
    dialog.get_by_role("button", name="Save and test").click()

    expect(page.get_by_text("OpenAI works with this key and model.")).to_be_visible()
    row = page.get_by_role("row").filter(has_text="OpenAI")
    expect(row).to_contain_text("Ends in WXYZ")
    expect(row).to_contain_text("In use")
    expect(page.get_by_test_id("ai-active")).to_contain_text("model-b")
    expect(page.get_by_role("link", name="Add a price")).to_have_attribute("href", "/admin/ai-budgets")
    assert KEY not in page.content()
    assert ("PUT", "/admin/ai/keys/openai", {"api_key": KEY, "model": "model-b", "in_use": True, "scan_model": ""}) in api.calls

    # Editing the model keeps the key; a failed test says why.
    api.test = {"ok": False, "message": "OpenAI model 'x' is not available (HTTP 404)."}
    page.get_by_role("button", name="Edit key for OpenAI").click()
    page.get_by_role("dialog").get_by_label("Model", exact=True).fill("x")
    page.get_by_role("dialog").get_by_role("button", name="Save and test").click()
    expect(page.get_by_text("is not available (HTTP 404)", exact=False)).to_be_visible()
    assert ("PUT", "/admin/ai/keys/openai", {"api_key": None, "model": "x", "in_use": True, "scan_model": ""}) in api.calls

    page.get_by_role("button", name="Remove key for OpenAI").click()
    page.get_by_role("dialog").get_by_role("button", name="Remove").click()
    expect(row).to_contain_text("Not added")


def test_chatbot_can_use_a_cheaper_model(page: Page) -> None:
    api = FakeApi(super_admin=True)
    api.keys["claude"].update(saved=True, last4="WXYZ", model="big-model", chat_model=None, in_use=True)
    state = api.state
    api.state = lambda: {**state(), "chat_available": True, "chat_priced": False}
    _open(page, api)
    expect(page.get_by_text("The chatbot's model has no price")).to_be_visible()
    page.get_by_role("button", name="Edit key for Claude").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Chatbot model (optional)").fill("small-model")
    assert_accessible(page, "chatbot model")
    dialog.get_by_role("button", name="Save and test").click()
    expect(page.get_by_text("Claude works with this key and model.")).to_be_visible()
    assert next(c[2] for c in api.calls if c[0] == "PUT") == {
        "api_key": None, "model": "big-model", "chat_model": "small-model", "scan_model": "", "in_use": True}


def test_super_admin_turns_off_a_colleges_own_key(page: Page) -> None:
    api = FakeApi(super_admin=True)
    _open(page, api)
    row = page.get_by_role("row").filter(has_text="ABC Engineering")
    expect(row).to_contain_text("Claude")
    page.get_by_role("button", name="Turn off own keys for ABC Engineering").click()
    expect(row).to_contain_text("Turned off")
    page.get_by_role("button", name="Allow own keys for ABC Engineering").click()
    expect(row).to_contain_text("Allowed")


def test_college_admin_uses_the_colleges_own_key(page: Page) -> None:
    api = FakeApi(super_admin=False)
    _open(page, api)
    expect(page.get_by_test_id("ai-active")).to_contain_text("Provided by the platform")
    page.get_by_role("button", name="Add key for Claude").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_label("Model", exact=True)).to_have_value("claude-model")
    dialog.get_by_label("API key").fill(KEY)
    dialog.get_by_role("button", name="Save and test").click()
    expect(page.get_by_test_id("ai-active")).to_contain_text("Your college's key")
    expect(page.get_by_text("Colleges using their own key")).to_have_count(0)


def test_college_blocked_by_the_super_admin_can_only_remove(page: Page) -> None:
    api = FakeApi(super_admin=False)
    api.allowed = False
    api.keys["claude"].update(saved=True, last4="WXYZ", model="claude-model", in_use=True)
    _open(page, api)
    expect(page.get_by_text("has turned off own AI keys", exact=False)).to_be_visible()
    expect(page.get_by_role("button", name="Remove key for Claude")).to_be_visible()
    expect(page.get_by_role("button", name="Edit key for Claude")).to_have_count(0)


@pytest.mark.parametrize("super_admin,text", [(True, "Set AI_KEYS_SECRET"), (False, "Ask the Super Admin")])
def test_missing_server_secret_is_explained(page: Page, super_admin: bool, text: str) -> None:
    api = FakeApi(super_admin=super_admin)
    api.can_save = False
    _open(page, api)
    expect(page.get_by_text(text, exact=False)).to_be_visible()
    expect(page.get_by_role("button", name="Add key for Claude")).to_be_disabled()


def test_faculty_cannot_open_it(page: Page) -> None:
    api = FakeApi(super_admin=False, roles=["teacher"])
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}/admin/ai-keys")
    expect(page.get_by_text("Only College Admins can manage", exact=False)).to_be_visible()
    expect(page.get_by_role("link", name="AI keys")).to_have_count(0)

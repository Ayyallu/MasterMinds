"""US-13 (gap #6): College Admin retires a question after confirming, finds it
under Retired questions and restores it; faculty get no Retire action.
API is a test double at /api."""
from __future__ import annotations

import json
import os
from urllib.parse import urlparse

from playwright.sync_api import Page, expect
from test_platform_users import COLLEGE

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
INST = 91


def _q(qid: int, text: str) -> dict:
    return {"question_id": qid, "version_id": qid * 10, "version_no": 1, "type": "single_mcq", "text": text,
            "explanation": None, "difficulty": "medium", "marks": 1, "status": "approved",
            "options": [{"id": qid * 100, "text": "A", "is_correct": True}], "numerical_answer": None,
            "numerical_tolerance": None, "can_review": True}


class FakeApi:
    def __init__(self, roles: list[str]) -> None:
        self.roles = roles
        self.questions = {1: _q(1, "Old syllabus question"), 2: _q(2, "Current question")}
        self.retired: set[int] = set()
        self.searches: list[dict] = []
        self.actions: list[str] = []

    def handle(self, route) -> None:
        req = route.request
        path = urlparse(req.url).path.removeprefix("/api")
        if path == "/auth/me":
            return route.fulfill(json={
                "id": 5, "full_name": "Asha Admin", "email": "staff@demo.example.com", "is_super_admin": False,
                "roles": self.roles, "institution_ids": [INST], "hod_department_ids": [],
                "mfa_enabled": False, "mfa_setup_required": False,
            })
        if path == f"/institutions/{INST}/profile":
            return route.fulfill(json={**COLLEGE, "id": INST})
        if path == f"/institutions/{INST}/questions/search" and req.method == "POST":
            body = json.loads(req.post_data or "{}")
            self.searches.append(body)
            want = bool(body.get("retired"))
            rows = [{**q, "retired": want} for qid, q in self.questions.items() if (qid in self.retired) == want]
            return route.fulfill(json=rows)
        for action in ("retire", "restore"):
            for qid in self.questions:
                if path == f"/institutions/{INST}/questions/{qid}/{action}" and req.method == "POST":
                    self.actions.append(f"{action} {qid}")
                    (self.retired.add if action == "retire" else self.retired.discard)(qid)
                    return route.fulfill(json={"question_id": qid, "retired": action == "retire", "changed": True})
        if req.method == "GET" and path.startswith(f"/institutions/{INST}/"):
            return route.fulfill(json=[])
        route.fulfill(status=404, json={"detail": f"Unexpected {req.method} {path}"})


def _open(page: Page, api: FakeApi) -> None:
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}/admin/questions")
    page.get_by_role("button", name="Search", exact=True).click()
    expect(page.get_by_text("Old syllabus question")).to_be_visible()


def _actions(page: Page, text: str):
    # The action row sits right after the question card in the same wrapper.
    return page.locator("div.stack.gap-2").filter(has_text=text).last


def test_admin_retires_and_restores_a_question(page: Page) -> None:
    api = FakeApi(["institution_admin"])
    _open(page, api)

    _actions(page, "Old syllabus question").get_by_role("button", name="Retire").click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("Exams that already use it and their results are not changed")
    dialog.get_by_role("button", name="Cancel").click()
    assert api.actions == []

    _actions(page, "Old syllabus question").get_by_role("button", name="Retire").click()
    page.get_by_role("dialog").get_by_role("button", name="Retire").click()
    expect(page.get_by_text("Old syllabus question")).to_have_count(0)
    expect(page.get_by_text("Current question")).to_be_visible()
    assert api.actions == ["retire 1"]

    page.get_by_label("Show").select_option("retired")
    page.get_by_role("button", name="Search", exact=True).click()
    row = _actions(page, "Old syllabus question")
    expect(row.get_by_text("Retired", exact=True)).to_be_visible()
    expect(row.get_by_role("button", name="Edit")).to_have_count(0)
    assert api.searches[-1].get("retired") is True
    row.get_by_role("button", name="Restore").click()
    expect(page.get_by_text("Old syllabus question")).to_have_count(0)
    assert api.actions == ["retire 1", "restore 1"]


def test_faculty_cannot_retire(page: Page) -> None:
    api = FakeApi(["teacher"])
    _open(page, api)
    expect(page.get_by_role("button", name="Retire")).to_have_count(0)

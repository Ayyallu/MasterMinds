"""US-110: approve or submit several questions together. The API is a test double at /api."""
from __future__ import annotations

import json
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_retire_questions import API_ORIGIN, BASE_URL, INST, FakeApi, _q

TEXTS = {1: "What is paging?", 2: "What is a mutex?", 3: "What is a kernel?", 4: "My first draft", 5: "My second draft",
         6: "Draft of a colleague"}


class ManyApi(FakeApi):
    def __init__(self) -> None:
        super().__init__(["institution_admin"])
        self.questions = {i: {**_q(i, t), "status": "in_review" if i <= 3 else "draft", "mine": i in (4, 5)}
                          for i, t in TEXTS.items()}
        self.posted: list[tuple[str, list[int]]] = []

    def handle(self, route) -> None:
        req = route.request
        path = urlparse(req.url).path.removeprefix("/api")
        for action, status in (("approve", "approved"), ("submit", "in_review")):
            if path == f"/institutions/{INST}/versions/{action}-many":
                ids = json.loads(req.post_data)["version_ids"]
                self.posted.append((action, ids))
                refused = [{"version_id": 20, "reason": "Already approved"}] if 20 in ids and action == "approve" else []
                done = [i for i in ids if not any(r["version_id"] == i for r in refused)]
                for i in done:
                    self.questions[i // 10]["status"] = status
                return route.fulfill(json={"done": done, "refused": refused})
        return super().handle(route)


def _open(page: Page, api: ManyApi, path: str) -> None:
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}{path}")


def _tick(page: Page, text: str):
    return page.get_by_role("checkbox", name=f"Select question: {text}")


def test_approve_ticked_questions(page: Page) -> None:
    api = ManyApi()
    _open(page, api, "/admin/questions")
    page.get_by_role("button", name="Search", exact=True).click()
    bar = page.get_by_role("region", name="Approve or submit several questions")
    expect(bar.get_by_role("button", name="Approve")).to_have_count(0)
    _tick(page, TEXTS[1]).check()
    _tick(page, TEXTS[2]).check()
    expect(bar.get_by_text("2 questions ticked")).to_be_visible()
    assert_accessible(page, "question bank with ticked questions")
    bar.get_by_role("button", name="Approve 2").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_text("Approve 2 questions?")).to_be_visible()
    dialog.get_by_role("button", name="Cancel").click()
    assert api.posted == []
    bar.get_by_role("button", name="Approve 2").click()
    page.get_by_role("dialog").get_by_role("button", name="Approve 2").click()

    expect(page.get_by_text("1 question approved")).to_be_visible()
    expect(page.get_by_text("1 question was not changed:")).to_be_visible()
    expect(page.get_by_text("What is a mutex?: Already approved")).to_be_visible()
    assert api.posted == [("approve", [10, 20])]
    expect(bar.get_by_text("Tick questions to approve")).to_be_visible()


def test_submit_my_drafts_from_the_import(page: Page) -> None:
    api = ManyApi()
    _open(page, api, "/admin/questions?status=draft")
    # The list opens with the drafts, without pressing Search.
    expect(page.get_by_text(TEXTS[4])).to_be_visible()
    assert len(api.searches) == 1 and api.searches[0]["status"] == "draft"
    page.get_by_role("button", name="Tick my drafts (2)").click()
    expect(_tick(page, TEXTS[4])).to_be_checked()
    expect(_tick(page, TEXTS[6])).not_to_be_checked()
    page.get_by_role("button", name="Submit 2 for review").click()
    expect(page.get_by_text("2 questions submitted for review")).to_be_visible()
    assert api.posted == [("submit", [40, 50])]


def test_bar_fits_a_phone(page: Page) -> None:
    page.set_viewport_size({"width": 360, "height": 740})
    api = ManyApi()
    _open(page, api, "/admin/questions?status=in_review")
    _tick(page, TEXTS[3]).check()
    expect(page.get_by_role("button", name="Approve 1")).to_be_in_viewport()
    assert page.evaluate("document.documentElement.scrollWidth") <= 360

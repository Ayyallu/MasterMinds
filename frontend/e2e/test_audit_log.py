"""US-08: Institution Admin searches and exports the audit log; Super Admin
filters the platform log by institution. API is a test double at /api."""
from __future__ import annotations

import os
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import Page, expect

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
INST = 81

EVENTS = [
    {"id": 3, "created_at": "2026-12-10T04:30:00+00:00", "time_zone": "Asia/Kolkata", "event_type": "score.corrected",
     "actor_user_id": 5, "actor_name": "Asha Admin", "actor_email": "asha@demo.example.com", "institution_id": INST,
     "institution_name": "Alpha Academy", "target": "attempt:7", "reason": "Marking error on Q3",
     "detail": {"awarded": 8, "reason": "Marking error on Q3"}},
    {"id": 2, "created_at": "2026-12-09T10:00:00+00:00", "time_zone": "Asia/Kolkata", "event_type": "results.published",
     "actor_user_id": None, "actor_name": None, "actor_email": None, "institution_id": INST,
     "institution_name": "Alpha Academy", "target": "exam:1", "reason": None, "detail": {"automatic": True}},
]


class FakeApi:
    def __init__(self, super_admin: bool) -> None:
        self.super_admin = super_admin
        self.queries: list[dict] = []
        self.exports: list[dict] = []

    def handle(self, route) -> None:
        req = route.request
        url = urlparse(req.url)
        path, q = url.path.removeprefix("/api"), {k: v[0] for k, v in parse_qs(url.query).items()}
        if path == "/auth/me":
            me = {"id": 5, "full_name": "Asha Admin", "email": "asha@demo.example.com", "is_super_admin": self.super_admin,
                  "roles": ["super_admin"] if self.super_admin else ["institution_admin"],
                  "institution_ids": [] if self.super_admin else [INST], "mfa_enabled": True, "mfa_setup_required": False}
            return route.fulfill(json=me)
        if path == "/admin/institutions":
            return route.fulfill(json=[{"id": INST, "name": "Alpha Academy", "code": "AA"}, {"id": 82, "name": "Beta College", "code": "BC"}])
        if path.endswith("/audit-events/filters"):
            return route.fulfill(json={"actions": ["results.published", "score.corrected"],
                                       "actors": [{"id": 5, "full_name": "Asha Admin", "email": None}]})
        if path.endswith("/audit-events.csv"):
            self.exports.append(q)
            return route.fulfill(body="time_local,action\n2026-12-10 10:00:00,score.corrected\n",
                                 headers={"content-type": "text/csv"})
        if path.endswith("/audit-events"):
            self.queries.append(q)
            items = [e for e in EVENTS if not q.get("action") or e["event_type"] == q["action"]]
            return route.fulfill(json={"items": items, "total": len(items), "page": int(q.get("page", 1)),
                                       "page_size": 50, "time_zone": "UTC" if self.super_admin else "Asia/Kolkata"})
        route.fulfill(status=404, json={"detail": f"Unexpected {path}"})


def _open(page: Page, api: FakeApi) -> None:
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}/admin/audit")


def test_admin_filters_score_corrections_and_exports(page: Page) -> None:
    api = FakeApi(super_admin=False)
    _open(page, api)
    expect(page.get_by_role("heading", name="Audit log")).to_be_visible()
    expect(page.get_by_role("link", name="Audit log")).to_be_visible()  # in the nav
    # Default view: last 30 days, newest first. Wait for the first list request.
    for _ in range(50):
        if api.queries:
            break
        page.wait_for_timeout(100)
    assert "date_from" in api.queries[-1]

    page.get_by_label("Action filter").select_option("score.corrected")
    expect(page.get_by_text("1 event", exact=True)).to_be_visible()
    row = page.get_by_role("row").filter(has_text="Score corrected")
    expect(row).to_contain_text("Asha Admin")
    expect(row).to_contain_text("attempt:7")
    expect(row).to_contain_text("Marking error on Q3")
    expect(row).to_contain_text("10:00")  # 04:30 UTC shown in Asia/Kolkata
    assert api.queries[-1]["action"] == "score.corrected" and api.queries[-1]["page"] == "1"

    with page.expect_download() as dl:
        page.get_by_role("button", name="Export CSV").click()
    assert dl.value.suggested_filename == "audit-log.csv"
    assert api.exports[-1]["action"] == "score.corrected"


def test_system_actor_and_custom_range(page: Page) -> None:
    api = FakeApi(super_admin=False)
    _open(page, api)
    expect(page.get_by_role("row").filter(has_text="Results published")).to_contain_text("System")
    page.get_by_label("Date filter").select_option("custom")
    page.get_by_label("From date").fill("2026-12-01")
    # "2 events" is on screen already, so wait for the request itself.
    with page.expect_response(lambda r: "date_to=2026-12-10" in r.url):
        page.get_by_label("To date").fill("2026-12-10")
    expect(page.get_by_text("2 events", exact=True)).to_be_visible()
    assert api.queries[-1]["date_from"] == "2026-12-01" and api.queries[-1]["date_to"] == "2026-12-10"


def test_super_admin_filters_by_institution(page: Page) -> None:
    api = FakeApi(super_admin=True)
    _open(page, api)
    expect(page.get_by_text("Your own viewing and exports are recorded too", exact=False)).to_be_visible()
    page.get_by_label("Institution filter").select_option(label="Beta College")
    expect(page.get_by_text("2 events", exact=True)).to_be_visible()
    assert api.queries[-1]["institution_id"] == "82"
    expect(page.get_by_role("columnheader", name="Institution")).to_be_visible()

"""US-105: a person asks for deletion on a public page; the College Admin decides.
The API is a test double at /api."""
from __future__ import annotations

from urllib.parse import urlparse

from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_dashboards import API_ORIGIN, BASE_URL, INST, _me
from test_platform_users import COLLEGE

REQUESTS = f"/institutions/{INST}/deletion-requests"


class FakeApi:
    def __init__(self, roles: list[str]) -> None:
        self.me = _me(roles)
        self.mine = {"institution_id": INST, "college": "ABC Engineering", "records_kept_years": 5, "status": None,
                     "requested_at": None, "decided_at": None, "reason": None}
        self.items = [{"id": n, "user_id": 40 + n, "full_name": f"Student {n}", "email": None, "roll_number": f"21CS00{n}",
                       "status": "open", "requested_at": "2026-12-20T08:00:00Z", "decided_at": None, "reason": None}
                      for n in (1, 2)]
        self.calls: list[tuple[str, str, object]] = []

    def handle(self, route) -> None:
        req = route.request
        path = urlparse(req.url).path.removeprefix("/api")
        body = req.post_data_json if req.post_data else None
        if req.method != "GET":
            self.calls.append((req.method, path, body))
        if path == "/auth/me":
            return route.fulfill(json=self.me)
        if path == f"/institutions/{INST}/profile":
            return route.fulfill(json=COLLEGE)
        if path == "/auth/me/deletion":
            if req.method == "POST" and body["password"] != "right":
                return route.fulfill(status=400, json={"detail": "Current password is incorrect"})
            if req.method != "GET":
                self.mine["status"] = "open" if req.method == "POST" else "withdrawn"
                self.mine["requested_at"] = "2026-12-27T08:00:00Z"
            return route.fulfill(json=[self.mine])
        if path == REQUESTS:
            shown = self.items if "status=open" in req.url else []
            return route.fulfill(json={"records_kept_years": None, "items": shown})
        if path.startswith(f"{REQUESTS}/") and path.endswith(("/complete", "/decline")):
            self.items = [i for i in self.items if str(i["id"]) != path.split("/")[-2]]
            return route.fulfill(json={"id": 1, "account_emptied": True})
        if path == f"{REQUESTS}/records-kept":
            return route.fulfill(json={"records_kept_years": body["years"]})
        return route.fulfill(status=404, json={"detail": "Not found"})


def _open(page: Page, api: FakeApi, path: str, signed_in: bool = True) -> None:
    page.route(f"{API_ORIGIN}/**", api.handle)
    if signed_in:
        page.add_init_script("localStorage.setItem('mm_access_token', 'test-token')")
    page.goto(f"{BASE_URL}{path}")


def test_the_public_page_leads_to_sign_in(page: Page) -> None:
    _open(page, FakeApi(["student"]), "/delete-account", signed_in=False)
    expect(page.get_by_text("What your college keeps")).to_be_visible()
    assert_accessible(page, "delete account, signed out")
    page.get_by_role("link", name="Sign in").click()
    expect(page).to_have_url(f"{BASE_URL}/login?next=%2Fdelete-account")


def test_ask_and_withdraw(page: Page) -> None:
    api = FakeApi(["student"])
    _open(page, api, "/delete-account")
    expect(page.get_by_text("ABC Engineering keeps these records for 5 years.")).to_be_visible()
    page.get_by_label("Your password").fill("wrong")
    page.get_by_role("button", name="Ask for deletion").click()
    expect(page.get_by_text("Current password is incorrect")).to_be_visible()
    page.get_by_label("Your password").fill("right")
    page.get_by_role("button", name="Ask for deletion").click()
    expect(page.get_by_text("Waiting for ABC Engineering.")).to_be_visible()
    assert_accessible(page, "delete account, asked")
    page.get_by_role("button", name="Withdraw request").click()
    expect(page.get_by_text("Request withdrawn.")).to_be_visible()
    expect(page.get_by_role("button", name="Ask for deletion")).to_be_visible()


def test_the_college_admin_decides(page: Page) -> None:
    api = FakeApi(["institution_admin"])
    _open(page, api, "/admin/deletion-requests")
    expect(page.get_by_text("21CS001")).to_be_visible()
    assert_accessible(page, "deletion requests")
    page.get_by_role("button", name="Delete account").first.click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("can't be undone")
    assert api.calls == []
    dialog.get_by_role("button", name="Delete account").click()
    expect(page.get_by_text("The account was deleted.")).to_be_visible()
    expect(page.get_by_text("21CS001")).to_have_count(0)

    page.get_by_role("button", name="Decline").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("button", name="Decline")).to_be_disabled()
    dialog.get_by_label("Reason").fill("Results are not final")
    dialog.get_by_role("button", name="Decline").click()
    expect(page.get_by_text("No requests.")).to_be_visible()
    page.get_by_label("Years your college keeps results").fill("7")
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_text("Saved.")).to_be_visible()
    assert api.calls == [
        ("POST", f"{REQUESTS}/1/complete", None),
        ("POST", f"{REQUESTS}/2/decline", {"reason": "Results are not final"}),
        ("PUT", f"{REQUESTS}/records-kept", {"years": 7}),
    ]

"""US-61: College Admin turns the chatbot on; faculty choose what it may read.
The API is a test double at /api."""
from __future__ import annotations

import re

from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_course_outcomes import COURSE, FACULTY, INST
from test_syllabus import LONG, FakeApi, _open

SETTINGS = f"/institutions/{INST}/chat/settings"
LIMITS = f"/institutions/{INST}/chat/limits"
TRY = f"/institutions/{INST}/courses/{COURSE}/chat/try"
SHARING = f"/institutions/{INST}/courses/{COURSE}/syllabus/61/sharing"


class ChatApi(FakeApi):
    def __init__(self, me: dict, available: bool = True) -> None:
        super().__init__()
        self.me = {**me, "chat_available": available}
        self.settings = {"available": available, "enabled": False, "courses": [],
                         "limits": {"daily_limit": 20, "budget_percent": 30, "monthly_questions": 2000},
                         "month": {"month": "2026-12-01", "own_key": False, "questions": 41, "spent_inr": "120.50",
                                   "share_inr": "300.00", "paused": None}}
        self.reply = {"status": 200, "json": {
            "status": "answered", "answer": "All four conditions must hold, so \\(n \\ge 2\\).",
            "sources": [{"title": "CS301 syllabus", "label": "Page 3"}]}}
        self.docs = [dict(LONG, shared_with_students=False)]

    def handle(self, route) -> None:
        req = route.request
        path = req.url.split("/api", 1)[1]
        if path == "/auth/me":
            return route.fulfill(json=self.me)
        if path == SETTINGS:
            if req.method == "PUT":
                self.calls.append(("PUT", path, req.post_data_json))
                self.settings["enabled"] = req.post_data_json["enabled"]
            return route.fulfill(json=self.settings)
        if path == LIMITS:
            self.calls.append(("PUT", path, req.post_data_json))
            if req.post_data_json["daily_limit"] > 200:
                return route.fulfill(status=422, json={"detail": "Enter between 1 and 200 questions a day"})
            self.settings["limits"] = req.post_data_json
            return route.fulfill(json=self.settings)
        if path == TRY:
            self.calls.append(("POST", path, req.post_data_json))
            return route.fulfill(**self.reply)
        if path == SHARING:
            self.calls.append(("PUT", path, req.post_data_json))
            self.docs[0]["shared_with_students"] = req.post_data_json["shared"]
            return route.fulfill(json={"id": 61, "shared_with_students": req.post_data_json["shared"]})
        super().handle(route)


ADMIN = {**FACULTY, "roles": ["institution_admin"]}


def test_college_admin_turns_the_chatbot_on_and_off(page: Page) -> None:
    api = ChatApi(ADMIN)
    api.settings["courses"] = [{"id": COURSE, "code": "CS301", "name": "Operating Systems", "documents": 2}]
    _open(page, api, "/admin/chatbot")
    expect(page.get_by_text("Students do not see the chatbot.")).to_be_visible()
    expect(page.get_by_role("cell", name="CS301 Operating Systems")).to_be_visible()
    assert_accessible(page, "chatbot settings")
    page.get_by_role("button", name="Turn on").click()
    expect(page.get_by_text("Students can use it for courses that have shared documents.")).to_be_visible()
    page.get_by_role("button", name="Turn off").click()
    expect(page.get_by_text("Students do not see the chatbot.")).to_be_visible()
    assert [c[2] for c in api.calls] == [{"enabled": True}, {"enabled": False}]


def test_faculty_share_a_document_after_confirming(page: Page) -> None:
    api = ChatApi(FACULTY)
    _open(page, api, "/admin/courses")
    page.get_by_role("button", name="Open CS301").click()
    page.get_by_role("button", name="Share with chatbot: CS301 syllabus").click()
    dialog = page.get_by_role("dialog")
    send = dialog.get_by_role("button", name="Share with chatbot")
    expect(send).to_be_disabled()
    dialog.get_by_label("This file has no exam questions or answers").check()
    assert_accessible(page, "share dialog")
    send.click()
    expect(page.get_by_text("Students can ask about this")).to_be_visible()
    page.get_by_role("button", name="Stop sharing CS301 syllabus").click()
    expect(page.get_by_text("Students can ask about this")).to_have_count(0)
    assert [c[2] for c in api.calls] == [{"shared": True, "no_exam_questions": True},
                                         {"shared": False, "no_exam_questions": False}]


def test_a_file_without_text_cannot_be_shared(page: Page) -> None:
    api = ChatApi(FACULTY)
    api.docs[0].update(text_status="no_text", sections=[], total_chars=0)
    _open(page, api, "/admin/courses")
    page.get_by_role("button", name="Open CS301").click()
    expect(page.get_by_role("button", name="Delete CS301 syllabus")).to_be_visible()
    expect(page.get_by_role("button", name=re.compile("chatbot"))).to_have_count(0)


def test_nothing_is_shown_while_the_server_has_it_off(page: Page) -> None:
    api = ChatApi(ADMIN, available=False)
    _open(page, api, "/admin/courses")
    expect(page.get_by_role("link", name="Languages")).to_be_visible()
    expect(page.get_by_role("link", name="Chatbot")).to_have_count(0)
    page.get_by_role("button", name="Open CS301").click()
    expect(page.get_by_role("button", name="Delete CS301 syllabus")).to_be_visible()
    expect(page.get_by_role("button", name=re.compile("chatbot"))).to_have_count(0)


def test_college_admin_changes_the_limits(page: Page) -> None:
    api = ChatApi(ADMIN)
    api.settings["month"]["paused"] = "share"
    _open(page, api, "/admin/chatbot")
    expect(page.get_by_test_id("chat-month")).to_contain_text("₹120.50 of ₹300.00 used, 41 questions")
    expect(page.get_by_text("Paused: the chatbot's share of this month's AI budget is used up.")).to_be_visible()
    assert_accessible(page, "chatbot limits")
    daily, save = page.get_by_label("Questions per student per day"), page.get_by_role("button", name="Save limits")
    daily.fill("2.5")
    save.click()
    expect(page.get_by_text("Enter whole numbers.")).to_be_visible()
    daily.fill("500")
    save.click()
    expect(page.get_by_text("Enter between 1 and 200 questions a day")).to_be_visible()
    daily.fill("10")
    page.get_by_label("Chatbot's share of the monthly AI budget (%)").fill("50")
    save.click()
    expect(page.get_by_text("Limits saved")).to_be_visible()
    assert api.calls[-1][2] == {"daily_limit": 10, "budget_percent": 50, "monthly_questions": 2000}


def test_own_key_college_limits_questions_instead_of_money(page: Page) -> None:
    api = ChatApi(ADMIN)
    api.settings["month"].update(own_key=True, questions=2000, paused="questions")
    _open(page, api, "/admin/chatbot")
    expect(page.get_by_test_id("chat-month")).to_contain_text("2000 of 2000 questions used")
    expect(page.get_by_label("Questions per month for the whole college")).to_have_value("2000")
    expect(page.get_by_label("Chatbot's share of the monthly AI budget (%)")).to_have_count(0)


def test_faculty_try_the_chatbot_on_a_shared_course(page: Page) -> None:
    api = ChatApi(FACULTY)
    _open(page, api, "/admin/courses")
    page.get_by_role("button", name="Open CS301").click()
    expect(page.get_by_role("button", name="Share with chatbot: CS301 syllabus")).to_be_visible()
    expect(page.get_by_label("Try the chatbot")).to_have_count(0)  # nothing shared yet
    api.docs[0]["shared_with_students"] = True
    page.reload()
    page.get_by_role("button", name="Open CS301").click()
    page.get_by_label("Try the chatbot").fill("When does a deadlock happen?")
    ask = page.get_by_role("button", name="Ask", exact=True)
    ask.click()
    expect(page.get_by_text("From: CS301 syllabus, Page 3")).to_be_visible()
    expect(page.locator(".katex").first).to_be_visible()
    assert_accessible(page, "try the chatbot")
    assert api.calls[-1][2] == {"question": "When does a deadlock happen?"}
    api.reply = {"status": 200, "json": {"status": "not_found", "answer": "", "sources": []}}
    ask.click()
    expect(page.get_by_text("The shared documents do not answer this.")).to_be_visible()
    api.reply = {"status": 403, "json": {"detail": "The chatbot has reached its limit for this month."}}
    ask.click()
    expect(page.get_by_text("The chatbot has reached its limit for this month.")).to_be_visible()

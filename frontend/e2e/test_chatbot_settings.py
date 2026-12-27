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
DOCS = f"/institutions/{INST}/chat/documents"
REPORTS = f"/institutions/{INST}/chat/reports"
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
        self.college: list[dict] = []
        self.reports: list[dict] = []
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
        if path == DOCS and req.method == "GET":
            return route.fulfill(json={"max_bytes": 10 * 1024 * 1024, "documents": self.college})
        if path == DOCS:
            self.college.append({"id": 71, "title": "Exam rules", "filename": "rules.txt", "text_status": "ready",
                                 "published_at": None})
            return route.fulfill(status=201, json={"id": 71, "title": "Exam rules", "text_status": "ready"})
        if path == f"{DOCS}/71":
            if req.method == "DELETE":
                self.college = []
                return route.fulfill(status=204, body="")
            self.calls.append(("PUT", path, req.post_data_json))
            self.college[0]["published_at"] = "2026-12-24T09:00:00Z" if req.post_data_json["published"] else None
            return route.fulfill(json={"id": 71})
        if path.startswith(f"{REPORTS}?"):
            fixed = path.endswith("true")
            waiting = [r for r in self.reports if not r["correction"]]
            return route.fulfill(json={"waiting": len(waiting), "reports": [r for r in self.reports if r["correction"]] if fixed else waiting})
        if path.startswith(f"{REPORTS}/"):
            self.calls.append(("POST", path, req.post_data_json))
            report = self.reports[0]
            if path.endswith("/correct"):
                report["correction"] = req.post_data_json["correction"]
            else:
                report["in_course_material"] = True
            return route.fulfill(json=report)
        if path in (TRY, f"/institutions/{INST}/chat/try"):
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


def test_college_admin_publishes_college_information(page: Page) -> None:
    api = ChatApi(ADMIN)
    _open(page, api, "/admin/chatbot")
    expect(page.get_by_text("No college documents yet.")).to_be_visible()
    page.get_by_label("College document file").set_input_files(
        {"name": "rules.txt", "mimeType": "text/plain", "buffer": b"Enter within 30 minutes."})
    expect(page.get_by_text("Not published")).to_be_visible()
    expect(page.get_by_text("Try the chatbot")).to_have_count(0)
    page.get_by_role("button", name="Publish Exam rules").click()
    dialog = page.get_by_role("dialog")
    send = dialog.get_by_role("button", name="Publish")
    expect(send).to_be_disabled()
    dialog.get_by_role("checkbox").check()
    assert_accessible(page, "publish dialog")
    send.click()
    expect(page.get_by_text(re.compile("^Published .*2026"))).to_be_visible()
    assert_accessible(page, "college information")
    page.get_by_label("Try the chatbot").fill("How late can I enter?")
    page.get_by_role("button", name="Ask", exact=True).click()
    expect(page.get_by_text("From: CS301 syllabus, Page 3")).to_be_visible()
    page.get_by_role("button", name="Stop publishing Exam rules").click()
    expect(page.get_by_text("Not published")).to_be_visible()
    page.get_by_role("button", name="Delete Exam rules").click()
    page.get_by_role("dialog").get_by_role("button", name="Delete").click()
    expect(page.get_by_text("No college documents yet.")).to_be_visible()
    assert [c[2] for c in api.calls] == [{"published": True, "no_exam_questions": True}, {"question": "How late can I enter?"},
                                         {"published": False, "no_exam_questions": False}]


def test_faculty_correct_a_reported_answer(page: Page) -> None:
    api = ChatApi(FACULTY)
    api.reports = [{"id": 5, "course_id": COURSE, "course_code": "CS301", "course_name": "Operating Systems",
                    "question": "I am Asha, what is a deadlock?", "answer": "It needs three conditions.",
                    "sources": [{"title": "OS notes", "label": "Page 12"}], "reason": "The book says four",
                    "created_at": "2026-12-24T09:00:00Z", "correction": None, "in_course_material": False}]
    _open(page, api, "/admin")
    page.get_by_role("link", name="Reported answers").click()
    expect(page.get_by_text("The book says four")).to_be_visible()
    assert_accessible(page, "reported answers")
    page.get_by_role("button", name="Write correction").click()
    page.get_by_role("dialog").get_by_label("Correction").fill("It needs four conditions.")
    page.get_by_role("button", name="Save correction").click()
    # Then it is offered to every student, with the question reworded.
    dialog = page.get_by_role("dialog")
    add = dialog.get_by_role("button", name="Add to course material")
    expect(add).to_be_disabled()
    dialog.get_by_role("textbox", name="Question").fill("What is a deadlock?")
    dialog.get_by_role("checkbox").check()
    assert_accessible(page, "add to course material")
    add.click()
    expect(page.get_by_text("No reports are waiting")).to_be_visible()
    page.get_by_role("tab", name="Corrected").click()
    expect(page.get_by_text("In the course material")).to_be_visible()
    assert [c[2] for c in api.calls] == [{"correction": "It needs four conditions."},
                                         {"question": "What is a deadlock?", "no_exam_questions": True}]


def test_admin_corrects_an_answer_about_the_college(page: Page) -> None:
    """US-81: no course; the correction becomes college information."""
    api = ChatApi(ADMIN)
    api.reports = [{"id": 5, "course_id": None, "course_code": None, "course_name": None,
                    "question": "When may I enter the hall?", "answer": "After an hour.",
                    "sources": [{"title": "Exam rules", "label": "Part 1"}], "reason": "The rules say 15 minutes",
                    "created_at": "2026-12-24T09:00:00Z", "correction": "Up to 15 minutes late.", "in_course_material": False}]
    _open(page, api, "/admin/chat-reports")
    page.get_by_role("tab", name="Corrected").click()
    expect(page.get_by_role("main").get_by_text("College information", exact=True)).to_be_visible()
    page.get_by_role("button", name="Add to college information").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("checkbox").check()
    dialog.get_by_role("button", name="Add to college information").click()
    expect(page.get_by_text("In the college information")).to_be_visible()


class PlatformApi(ChatApi):
    """The Super Admin's list of colleges."""

    def __init__(self) -> None:
        super().__init__({"id": 1, "full_name": "Root Admin", "email": "root@example.com", "is_super_admin": True,
                          "roles": ["super_admin"], "institution_ids": [], "mfa_enabled": True,
                          "mfa_setup_required": False}, available=False)
        self.colleges = [
            {"institution_id": 7, "name": "ABC Engineering", "code": "ABCE", "allowed": False, "on_for_students": False, "documents": 0},
            {"institution_id": 8, "name": "XYZ Arts", "code": "XYZA", "allowed": True, "on_for_students": True, "documents": 3},
        ]

    def handle(self, route) -> None:
        req = route.request
        path = req.url.split("/api", 1)[1]
        if path == "/admin/chat/colleges":
            return route.fulfill(json={"server_on": True, "colleges": self.colleges})
        if path.startswith("/admin/chat/colleges/"):
            self.calls.append(("PUT", path, req.post_data_json))
            college = next(c for c in self.colleges if path.endswith(f"/{c['institution_id']}"))
            college["allowed"] = req.post_data_json["allowed"]
            return route.fulfill(json={})
        super().handle(route)


def test_super_admin_turns_the_chatbot_on_and_off_per_college(page: Page) -> None:
    api = PlatformApi()
    _open(page, api, "/admin/institutions")
    page.get_by_role("link", name="Chatbot").click()
    abc = page.get_by_role("row", name=re.compile("ABC Engineering"))
    expect(abc.get_by_role("cell", name="Off", exact=True)).to_have_count(2)
    assert_accessible(page, "chatbot per college")
    page.get_by_role("button", name="Turn on the chatbot for ABC Engineering").click()
    expect(abc).to_contain_text("Waiting for the College Admin")
    page.get_by_role("button", name="Turn off the chatbot for XYZ Arts").click()
    expect(page.get_by_role("button", name="Turn on the chatbot for XYZ Arts")).to_be_visible()
    assert [(c[1], c[2]) for c in api.calls] == [("/admin/chat/colleges/7", {"allowed": True}),
                                                 ("/admin/chat/colleges/8", {"allowed": False})]


def test_the_chatbot_follows_the_college_in_use(page: Page) -> None:
    api = ChatApi(ADMIN)  # available in some college, but not this one
    api.me["colleges"] = [{"id": INST, "code": "ABC", "name": "ABC", "chat_available": False}]
    _open(page, api, "/admin/courses")
    expect(page.get_by_role("link", name="Languages")).to_be_visible()
    expect(page.get_by_role("link", name="Chatbot")).to_have_count(0)

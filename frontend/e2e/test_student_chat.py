"""US-60: students ask the course chatbot. The API is a test double at /api."""
from __future__ import annotations

import os
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_dashboards import INST, PROFILE, _me
from test_platform_users import COLLEGE

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
UNTIL = "2026-12-24T12:00:00Z"


class FakeChat:
    def __init__(self) -> None:
        self.enabled = self.available = True
        self.loads = 0
        self.locked: list[int] = []
        self.left = 5
        self.turns: dict[str, dict] = {}
        self.sent: list[dict] = []
        self.next: tuple[int, dict] | None = None
        self.reply = {"status": "answered", "answer": "A deadlock needs four conditions, with $n > 1$.",
                      "sources": [{"title": "OS notes", "label": "Page 12"}]}

    def handle(self, route) -> None:
        req = route.request
        path = urlparse(req.url).path.removeprefix("/api")
        if path == "/auth/me":
            return route.fulfill(json={**_me(["student"]), "chat_available": self.available})
        if path == f"/institutions/{INST}/profile":
            return route.fulfill(json=COLLEGE)
        if path == "/student/exams":
            return route.fulfill(json=[])
        if path == "/student/profile":
            return route.fulfill(json=PROFILE)
        if path == "/student/chat":
            self.loads += 1
            if not self.enabled:
                return route.fulfill(json={"enabled": False, "courses": []})
            return route.fulfill(json={
                "enabled": True, "daily_limit": 5, "questions_left": self.left, "resets_at": "2026-12-24T18:30:00Z",
                "contact": {"name": "ABC Engineering", "phone": "+91 80 0000 0000", "email": "help@example.com"},
                "courses": [{"id": i, "code": c, "name": n, "locked": i in self.locked,
                             "locked_until": UNTIL if i in self.locked else None}
                            for i, c, n in ((1, "CS301", "Operating Systems"), (2, "CS351", "Machine Learning"))]})
        if path == "/student/chat/threads":
            first = next(iter(self.turns.values()), None)
            return route.fulfill(json=[] if first is None or 1 in self.locked else [
                {"id": 9, "course_id": 1, "course_code": "CS301", "course_name": "Operating Systems",
                 "title": first["question"], "last_activity_at": "2026-12-24T09:00:00Z"}])
        if path == "/student/chat/threads/9":
            if req.method == "DELETE":
                self.turns = {}
                return route.fulfill(status=204, body="")
            return route.fulfill(json={"id": 9, "course_id": 1, "turns": list(self.turns.values())})
        if path == "/student/chat/ask":
            body = req.post_data_json
            self.sent.append(body)
            if self.next:
                status, answer = self.next
                self.next = None
                return route.fulfill(status=status, json=answer)
            self.left -= 1
            turn = {"id": len(self.turns) + 1, "thread_id": 9, "client_id": body["client_id"],
                    "question": body["question"], **self.reply}
            self.turns[body["client_id"]] = turn
            return route.fulfill(json=turn)
        route.fulfill(status=404, json={"detail": f"Unexpected {req.method} {path}"})


def _open(page: Page, api: FakeChat, path: str = "/student/chat") -> None:
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}{path}")


def _ask(page: Page, text: str) -> None:
    page.get_by_label("Your question").fill(text)
    page.get_by_role("button", name="Ask", exact=True).click()


def test_ask_follow_up_reopen_and_delete(page: Page) -> None:
    api = FakeChat()
    _open(page, api, "/student")
    page.get_by_role("link", name="Open the chatbot").click()
    log = page.get_by_role("log")
    expect(page.get_by_text("5 questions left today")).to_be_visible()
    page.wait_for_timeout(500)
    assert api.loads <= 3  # dashboard and chat page, not again and again
    _ask(page, "What is a deadlock?")
    expect(log).to_contain_text("A deadlock needs four conditions")
    expect(log.locator(".katex").first).to_be_visible()
    expect(log).to_contain_text("OS notes, Page 12")
    expect(page.get_by_text("4 questions left today")).to_be_visible()
    # Enter sends too; the follow-up belongs to the same chat.
    page.get_by_label("Your question").fill("Explain that with an example")
    page.get_by_label("Your question").press("Enter")
    expect(log).to_contain_text("Explain that with an example")
    expect(page.get_by_text("3 questions left today")).to_be_visible()
    assert [(b["course_id"], b["thread_id"]) for b in api.sent] == [(1, None), (1, 9)]
    assert_accessible(page, "student chat")

    page.get_by_role("button", name="New chat").click()
    expect(log).not_to_contain_text("deadlock")
    page.get_by_role("button", name="What is a deadlock? CS301").click()
    expect(log).to_contain_text("Explain that with an example")
    page.get_by_role("button", name="Delete chat: What is a deadlock?").click()
    page.get_by_role("dialog").get_by_role("button", name="Delete chat").click()
    expect(page.get_by_text("No chats to show.")).to_be_visible()
    expect(log).not_to_contain_text("deadlock")


def test_failed_question_is_kept_and_sent_again_with_the_same_id(page: Page) -> None:
    api = FakeChat()
    api.next = (503, {"detail": "The chatbot is not available right now. Your question was not counted. Try again."})
    _open(page, api)
    _ask(page, "What is paging?")
    log = page.get_by_role("log")
    expect(log).to_contain_text("What is paging?")
    expect(log).to_contain_text("The chatbot is not available right now")
    log.get_by_role("button", name="Try again").click()
    expect(log).to_contain_text("OS notes, Page 12")
    expect(log.get_by_text("What is paging?")).to_have_count(1)
    assert len(api.sent) == 2 and api.sent[0]["client_id"] == api.sent[1]["client_id"]


def test_limit_gives_the_text_back(page: Page) -> None:
    api = FakeChat()
    api.next = (429, {"detail": "You have asked 5 questions today.", "resets_at": UNTIL})
    _open(page, api)
    expect(page.get_by_text("5 questions left today")).to_be_visible()
    api.left = 0
    _ask(page, "One more?")
    expect(page.get_by_text("You have asked 5 questions today.")).to_be_visible()
    expect(page.get_by_label("Your question")).to_have_value("One more?")
    expect(page.get_by_text("No questions left today.")).to_be_visible()
    expect(page.get_by_role("button", name="Ask", exact=True)).to_be_disabled()


def test_exam_closes_the_chat_and_hides_what_is_on_screen(page: Page) -> None:
    api = FakeChat()
    _open(page, api)
    _ask(page, "What is a deadlock?")
    expect(page.get_by_role("log")).to_contain_text("four conditions")
    api.locked = [1]
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    expect(page.get_by_text("You have an exam, so the chatbot and your old chats are closed until")).to_be_visible()
    expect(page.get_by_text("four conditions")).to_have_count(0)
    expect(page.get_by_label("Your question")).to_have_count(0)
    expect(page.get_by_text("No chats to show.")).to_be_visible()
    # Another course stays open.
    page.get_by_label("Course").select_option("2")
    expect(page.get_by_label("Your question")).to_be_visible()
    api.locked = [1, 2]
    api.next = (409, {"detail": "The chatbot is locked while you have an exam", "locked_until": UNTIL})
    _ask(page, "Anything?")
    expect(page.get_by_text("closed until")).to_be_visible()
    assert_accessible(page, "locked student chat")


def test_no_answer_and_distress(page: Page) -> None:
    api = FakeChat()
    api.reply = {"status": "not_found", "answer": "", "sources": []}
    _open(page, api)
    _ask(page, "Who won the match?")
    log = page.get_by_role("log")
    expect(log).to_contain_text("I could not find this in the course material")
    api.reply = {"status": "distress", "answer": "", "sources": []}
    _ask(page, "A worrying message")
    expect(log).to_contain_text("You do not have to face it alone")
    expect(log.get_by_role("link", name="+91 80 0000 0000")).to_have_attribute("href", "tel:+918000000000")
    expect(log.get_by_role("link", name="help@example.com")).to_be_visible()
    assert_accessible(page, "student chat, distress reply")


def test_phone_screen_does_not_scroll_sideways(page: Page) -> None:
    page.set_viewport_size({"width": 360, "height": 740})
    api = FakeChat()
    api.reply["answer"] = "x" * 300
    _open(page, api)
    _ask(page, "y" * 200)
    expect(page.get_by_role("log")).to_contain_text("Page 12")
    assert page.evaluate("document.documentElement.scrollWidth") <= 360


def test_nothing_is_offered_when_turned_off(page: Page) -> None:
    api = FakeChat()
    api.enabled = False
    _open(page, api, "/student")
    expect(page.get_by_text("23CS042")).to_be_visible()
    expect(page.get_by_role("link", name="Open the chatbot")).to_have_count(0)
    page.goto(f"{BASE_URL}/student/chat")
    expect(page.get_by_text("Your college does not use the chatbot.")).to_be_visible()

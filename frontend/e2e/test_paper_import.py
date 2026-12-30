"""US-111: check the questions that AI found in a paper. The API is a test double at /api."""
from __future__ import annotations

import json
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_course_outcomes import COURSE, INST, FakeApi, _open

BASE = f"/institutions/{INST}/paper-imports"
CHECK_FIRST = "Check the answer suggested by AI first"


def _q(no, **over):
    return {"no": no, "original": f"{no}. Paper text {no}", "type": "single_mcq", "text": f"Question text {no}",
            "marks": 1, "difficulty": "medium", "numerical_answer": None, "numerical_tolerance": None,
            "options": [{"text": "First", "is_correct": True}, {"text": "Second", "is_correct": False}],
            "model_answer": None, "answer_from": "paper", "confirmed": True, "wording_differs": False,
            "needs_picture": False, "saved": False, "problem": None, **over}


class PaperApi(FakeApi):
    def __init__(self) -> None:
        super().__init__()
        self.reads = 0
        self.papers = True
        self.questions = [
            _q(1), _q(2, answer_from="ai", confirmed=False, problem=CHECK_FIRST),
            _q(3, type="essay", options=[], answer_from="none", needs_picture=True, wording_differs=True, original=""),
            _q(4, answer_from="ai", confirmed=False, problem=CHECK_FIRST),
        ]

    def head(self, status="ready"):
        return {"id": 9, "filename": "CIA 2025.docx", "course_id": COURSE, "course": "CS301 - Operating Systems",
                "status": status, "error": None, "found": len(self.questions),
                "saved": sum(q["saved"] for q in self.questions), "created_at": "2026-12-30T10:00:00Z",
                "expires_at": "2027-01-09T10:00:00Z"}

    def handle(self, route) -> None:
        req = route.request
        path = urlparse(req.url).path.removeprefix("/api")
        if not path.startswith(BASE):
            return super().handle(route)
        rest = path.removeprefix(BASE)
        if rest == "" and req.method == "POST":
            self.calls.append(("POST", path, {"form": req.post_data_buffer.decode("utf-8", "replace")}))
            return route.fulfill(status=202, json={"id": 9})
        body = json.loads(req.post_data) if req.post_data else None
        if req.method != "GET":
            self.calls.append((req.method, path, body))
        if rest == "":
            return route.fulfill(json=[self.head()] if self.papers else [])
        if req.method == "DELETE":
            self.papers = False
            return route.fulfill(status=204)
        if rest == "/9":
            self.reads += 1
            if self.reads == 1:
                return route.fulfill(json={**self.head("reading"), "questions": []})
            return route.fulfill(json={**self.head(), "questions": self.questions})
        if rest == "/9/save":
            for q in self.questions:
                q["saved"] = q["saved"] or q["no"] in body["numbers"]
            return route.fulfill(json={"saved": body["numbers"], "refused": []})
        old = self.questions[int(rest.rsplit("/", 1)[1]) - 1]
        old.update({k: body[k] for k in ("text", "options", "type", "marks", "model_answer", "confirmed")})
        old["problem"] = None if old["confirmed"] else CHECK_FIRST
        route.fulfill(json=old)


def _card(page: Page, no: int):
    return page.locator(".card", has=page.get_by_role("heading", name=f"Question {no}", exact=True))


def test_upload_check_and_save(page: Page) -> None:
    api = PaperApi()
    _open(page, api, "/admin/questions")
    page.get_by_role("link", name="Import a paper").click()
    expect(page.get_by_text("We keep the text and the found questions for 10 days, not the file.")).to_be_visible()
    read = page.get_by_role("button", name="Find the questions")
    expect(read).to_be_disabled()
    page.get_by_label("Course", exact=True).select_option(str(COURSE))
    page.get_by_label("Word or PDF file").set_input_files(
        files=[{"name": "CIA 2025.docx", "mimeType": "application/octet-stream", "buffer": b"PK"}])
    read.click()
    expect(page.get_by_text("Reading the paper…")).to_be_visible()
    expect(page.get_by_text("2 answers were suggested by AI")).to_be_visible(timeout=10_000)
    assert_accessible(page, "paper check screen")

    # An unconfirmed AI answer cannot be ticked.
    two = _card(page, 2)
    expect(two).to_contain_text("Answer suggested by AI")
    expect(two.get_by_role("checkbox")).to_be_disabled()
    expect(_card(page, 3)).to_contain_text("Wording differs from the paper")
    expect(_card(page, 3)).to_contain_text("Needs a picture")
    expect(page.get_by_text("2 of 4 unsaved questions ticked")).to_be_visible()
    two.get_by_role("button", name="Answer is right, Question 2").click()
    expect(two.get_by_role("checkbox")).to_be_checked()
    _card(page, 1).get_by_role("checkbox").uncheck()
    page.get_by_role("button", name="Save 2 questions as drafts").click()
    expect(page.get_by_text("2 questions saved as drafts")).to_be_visible()
    assert api.calls[-1][2] == {"numbers": [2, 3]}
    expect(_card(page, 3).get_by_role("button")).to_have_count(0)


def test_edit_a_question_and_delete_the_paper(page: Page) -> None:
    api = PaperApi()
    api.reads = 1
    _open(page, api, "/admin/questions/paper?paper=9")
    _card(page, 4).get_by_role("button", name="Edit question 4").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Question", exact=True).fill("Better words")
    dialog.get_by_label("Option 2 is correct").check()
    dialog.get_by_role("button", name="Add option").click()
    dialog.get_by_label("Option 3", exact=True).fill("Third")
    assert_accessible(page, "paper edit dialog")
    dialog.get_by_role("button", name="Keep changes").click()
    expect(dialog).to_have_count(0)
    expect(_card(page, 4)).to_contain_text("Better words")
    sent = api.calls[-1][2]
    assert [o["is_correct"] for o in sent["options"]] == [False, True, False]
    page.set_viewport_size({"width": 360, "height": 740})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.get_by_role("button", name="Back to your papers").click()
    page.get_by_role("button", name="Delete CIA 2025.docx").click()
    page.get_by_role("dialog").get_by_role("button", name="Delete", exact=True).click()
    expect(page.get_by_text("You have no papers here.")).to_be_visible()
    assert api.calls[-1][0] == "DELETE"

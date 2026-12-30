"""US-109: import questions from a spreadsheet. The API is a test double at /api."""
from __future__ import annotations

from urllib.parse import urlparse

from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_course_outcomes import COURSE, INST, FakeApi, _open

VALUES = {"type": "Single choice", "question": "=Two keys?", "option_a": 'He said "yes"', "option_b": "No",
          "correct_answer": "A, B"}
REPORT = {
    "committed": False, "ready": 2, "ignored_columns": ["Remarks"],
    "rejected": [{"row": 4, "reason": "Single-answer MCQ must have exactly one correct option", "values": VALUES}],
    "questions": [
        {"row": 2, "type": "single_mcq", "text": "What is a semaphore?", "answer": "A counter", "marks": 1},
        {"row": 3, "type": "essay", "text": "Discuss paging", "answer": "", "marks": 10},
    ],
}


class ImportApi(FakeApi):
    refuse: str | None = None

    def handle(self, route) -> None:
        req = route.request
        path = urlparse(req.url).path.removeprefix("/api")
        if path == f"/institutions/{INST}/questions/import/template":
            return route.fulfill(body=b"PK template", content_type="application/octet-stream")
        if path == f"/institutions/{INST}/questions/import":
            form = req.post_data_buffer.decode("utf-8", "replace")
            commit = 'name="commit"\r\n\r\ntrue' in form
            self.calls.append(("POST", path, {"commit": commit, "form": form}))
            if self.refuse:
                return route.fulfill(status=422, json={"detail": self.refuse})
            return route.fulfill(json={**REPORT, "committed": commit})
        return super().handle(route)


def _choose(page: Page) -> None:
    page.get_by_label("Course", exact=True).select_option(str(COURSE))
    page.get_by_label("Excel or CSV file").set_input_files(
        files=[{"name": "paper.csv", "mimeType": "text/csv", "buffer": b"Type,Question\n"}])


def test_check_then_import(page: Page) -> None:
    api = ImportApi()
    _open(page, api, "/admin/questions")
    page.get_by_role("link", name="Import questions").click()
    with page.expect_download() as template:
        page.get_by_role("button", name="Download template").click()
    assert template.value.suggested_filename == "masterminds-questions.xlsx"

    check = page.get_by_role("button", name="Check file")
    expect(check).to_be_disabled()
    _choose(page)
    expect(page.get_by_role("button", name="Import", exact=True)).to_be_disabled()
    check.click()
    expect(page.get_by_text("Check result: nothing saved yet")).to_be_visible()
    expect(page.get_by_role("cell", name="Single-answer MCQ must have exactly one correct option")).to_be_visible()
    expect(page.get_by_role("cell", name="A counter")).to_be_visible()
    expect(page.get_by_text("These columns are not used: Remarks")).to_be_visible()
    assert_accessible(page, "question import, checked")
    with page.expect_download() as refused:
        page.get_by_role("button", name="Download refused rows").click()
    text = open(refused.value.path(), encoding="utf-8-sig", newline="").read()
    assert text.startswith('"Row","Problem","Type","Question"')
    # No formula in the file, and quotes are kept.
    assert '"\'=Two keys?"' in text and '"He said ""yes"""' in text
    assert [b["commit"] for m, p, b in api.calls if p.endswith("/import")] == [False]

    page.get_by_role("button", name="Import 2 questions").click()
    expect(page.get_by_text("2 questions saved as drafts")).to_be_visible()
    expect(page.get_by_text("Import finished")).to_be_visible()
    # The same report cannot be imported twice.
    expect(page.get_by_role("button", name="Import", exact=True)).to_be_disabled()
    last = api.calls[-1][2]
    assert last["commit"] and f'name="course_id"\r\n\r\n{COURSE}' in last["form"] and 'filename="paper.csv"' in last["form"]


def test_a_refused_file_says_why_and_a_new_course_needs_a_new_check(page: Page) -> None:
    api = ImportApi()
    api.refuse = "The file has no questions"
    _open(page, api, "/admin/questions/import")
    _choose(page)
    page.get_by_role("button", name="Check file").click()
    expect(page.get_by_text("The file has no questions")).to_be_visible()
    api.refuse = None
    page.get_by_role("button", name="Check file").click()
    expect(page.get_by_role("button", name="Import 2 questions")).to_be_enabled()
    page.get_by_label("Course", exact=True).select_option("")
    expect(page.get_by_text("Check result: nothing saved yet")).to_have_count(0)
    expect(page.get_by_role("button", name="Import", exact=True)).to_be_disabled()

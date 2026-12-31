"""US-43: upload a course syllabus and generate questions from chosen pages.
The API is a test double at /api."""
from __future__ import annotations

import json
import os
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_course_outcomes import COURSE, FACULTY, INST, OFFERING
from test_platform_users import COLLEGE

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")

# The request once the queue has worked on it.
JOB = {
    "id": 5, "status": "completed", "provider": "mock", "model": "mock-1", "is_global": False,
    "requested_count": 4, "stored_count": 4, "rejected_count": 0, "duplicate_count": 0,
    "done_count": 0, "error": None, "usage": None,
    "breakdown": {"by_type": {"single_mcq": 4}, "by_difficulty": {"medium": 4},
                  "by_bloom": {}, "by_co": {}, "by_source": {"Page 1": 2, "Page 3": 2}}}


def _section(sid: int, n: int, chars: int) -> dict:
    return {"id": sid, "position": n, "label": f"Page {n}", "page_from": n, "page_to": n,
            "char_count": chars, "preview": f"Unit {n} text"}


LONG = {"id": 61, "course_id": COURSE, "title": "CS301 syllabus", "filename": "cs301.pdf",
        "content_type": "application/pdf", "size_bytes": 48_000, "page_count": 3, "text_status": "ready",
        "created_at": "2026-12-01T10:00:00Z", "questions": 0, "total_chars": 15_000,
        "sections": [_section(1, 1, 5000), _section(2, 2, 6000), _section(3, 3, 4000)]}


CHAPTER = {**LONG, "id": 71, "title": "Chapter 1: Processes", "chapter_no": 1, "filename": "ch1.pdf",
           "text_status": "no_text", "total_chars": 0, "sections": []}


class FakeApi:
    def __init__(self) -> None:
        self.docs: list[dict] = []
        self.calls: list[tuple[str, str, object]] = []

    def handle(self, route) -> None:
        req = route.request
        path = urlparse(req.url).path.removeprefix("/api")
        base = f"/institutions/{INST}"
        if req.method != "GET":
            ctype = req.headers.get("content-type", "")
            body = json.loads(req.post_data) if req.post_data and "json" in ctype else req.post_data_buffer
            self.calls.append((req.method, path, body))
        if path == "/auth/me":
            return route.fulfill(json=FACULTY)
        if path == f"{base}/profile":
            return route.fulfill(json=COLLEGE)
        if path == "/ai/status":
            return route.fulfill(json={"provider": "mock", "model": "mock-1", "configured": True})
        if path == f"{base}/offerings":
            return route.fulfill(json=[OFFERING])
        if path == f"{base}/offerings/4":
            return route.fulfill(json={**OFFERING, "students": []})
        if path == f"{base}/offerings/4/practice":
            return route.fulfill(json={"available": 0, "students": 0, "answered": 0, "right": 0, "most_wrong": []})
        if path == f"{base}/offerings/4/internal-marks":
            return route.fulfill(json={"offering_id": 4, "course_code": "CS301", "internal_max": "0",
                                       "exams": [], "not_counted": [], "rows": []})
        if path == f"{base}/courses/{COURSE}/outcomes":
            return route.fulfill(json={"course_id": COURSE, "course_code": "CS301", "course_name": "Operating Systems",
                                       "can_manage": True, "outcomes": []})
        syl = f"{base}/courses/{COURSE}/syllabus"
        if path == syl and req.method == "POST":
            if b'name="chapter_no"' in body:
                self.docs.insert(0, CHAPTER)
                return route.fulfill(status=201, json=CHAPTER)
            self.docs.append(LONG)
            return route.fulfill(status=201, json=LONG)
        if path == f"{syl}/71/scan":
            self.docs[0] = {**self.docs[0], "text_status": "reading"}
            return route.fulfill(status=202, json={"id": 71, "text_status": "reading", "pages": 2})
        if path.startswith(f"{syl}/71/sections/"):
            n = path[-1]
            return route.fulfill(json={"id": int(n), "label": f"Page {n}", "text": f"Whole text of page {n}\n" * 40})
        if path == f"{syl}/71/file":
            self.docs[0] = {**self.docs[0], "filename": "clearer.pdf"}
            return route.fulfill(json=self.docs[0])
        if path == syl:
            return route.fulfill(json={"course_id": COURSE, "course_code": "CS301", "course_name": "Operating Systems",
                                       "can_manage": True, "max_chars": 12_000, "max_bytes": 10 * 1024 * 1024,
                                       "documents": self.docs})
        if path == f"{base}/library/stats":
            return route.fulfill(json={"reused_from_library": 0, "ai_generated": 0, "shared_to_library": 0})
        if path == f"{base}/ai/budget":
            return route.fulfill(status=404, json={"detail": "n/a"})
        if path == f"{base}/ai/jobs":
            return route.fulfill(json=[JOB])
        if path == f"{base}/ai/generate":
            return route.fulfill(status=202, json={**JOB, "status": "pending", "stored_count": 0, "breakdown": None, "ahead": 0, "can_cancel": True})
        if req.method == "GET" and path.startswith(f"{base}/"):
            return route.fulfill(json=[])
        route.fulfill(status=404, json={"detail": f"Unexpected {req.method} {path}"})


def _open(page: Page, api: FakeApi, path: str) -> None:
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}{path}")


def test_faculty_upload_a_syllabus_for_their_course(page: Page) -> None:
    api = FakeApi()
    _open(page, api, "/admin/courses")
    page.get_by_role("button", name="Open CS301").click()
    expect(page.get_by_text("Syllabus: CS301")).to_be_visible()
    expect(page.get_by_text("No syllabus yet.")).to_be_visible()
    page.get_by_label("Syllabus title").fill("CS301 syllabus")
    assert_accessible(page, "course syllabus card")
    page.get_by_label("Syllabus file").set_input_files(
        files=[{"name": "cs301.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-1.4 test"}])
    expect(page.get_by_text("CS301 syllabus uploaded: 3 sections ready for AI generation.")).to_be_visible()
    expect(page.get_by_text("3 sections · 15,000 characters")).to_be_visible()
    method, path, body = next(c for c in api.calls if c[1].endswith("/syllabus"))
    assert method == "POST" and b"cs301.pdf" in body and b"CS301 syllabus" in body


def test_long_syllabus_needs_pages_picked_before_generating(page: Page) -> None:
    api = FakeApi()
    api.docs.append(LONG)
    _open(page, api, "/admin/ai")
    page.get_by_label("Course", exact=True).select_option(label="CS301 - Operating Systems")
    page.get_by_label("Syllabus", exact=True).select_option(label="CS301 syllabus")
    expect(page.get_by_text("This syllabus is too long to send at once.")).to_be_visible()
    expect(page.get_by_label("Page 1 (5,000 characters)")).not_to_be_checked()
    page.get_by_role("button", name="Generate", exact=True).click()
    expect(page.get_by_text("Tick the pages or sections to generate from")).to_be_visible()
    assert not any(p.endswith("/ai/generate") for _, p, _ in api.calls)  # nothing sent

    page.get_by_label("Page 1 (5,000 characters)").check()
    page.get_by_label("Page 2 (6,000 characters)").check()
    page.get_by_label("Page 3 (4,000 characters)").check()
    expect(page.get_by_test_id("syllabus-chars")).to_have_text("Selected: 15,000 of 12,000 characters")
    page.get_by_role("button", name="Generate", exact=True).click()
    expect(page.get_by_text("Choose pages or sections that add up to 12,000 characters or less")).to_be_visible()
    page.get_by_label("Page 2 (6,000 characters)").uncheck()
    expect(page.get_by_test_id("syllabus-chars")).to_have_text("Selected: 9,000 of 12,000 characters")
    assert_accessible(page, "syllabus section picker")
    page.get_by_role("button", name="Generate", exact=True).click()
    expect(page.get_by_test_id("job-sources")).to_have_text("By syllabus section: 2 from Page 1, 2 from Page 3")
    post = next(b for _, p, b in api.calls if p.endswith("/ai/generate"))
    assert post["document_id"] == 61 and sorted(post["section_ids"]) == [1, 3] and post["course_id"] == COURSE


def test_questions_from_whole_chapters(page: Page) -> None:
    """US-136: up to 200 questions from ticked chapters."""
    api = FakeApi()
    part = {**CHAPTER, "text_status": "ready", "total_chars": 5000, "sections": [_section(9, 1, 5000)], "unread_pages": [2]}
    api.docs = [part, LONG, {**CHAPTER, "id": 72, "title": "Chapter 2: Scan", "chapter_no": 2}]
    page.set_viewport_size({"width": 375, "height": 900})
    _open(page, api, "/admin/ai")
    page.get_by_label("Course", exact=True).select_option(label="CS301 - Operating Systems")
    count = page.get_by_label("Count", exact=True)
    page.get_by_label("Make questions from whole chapters").check()
    expect(count).to_have_value("100")
    expect(page.get_by_label("Syllabus", exact=True)).to_have_count(0)
    expect(page.get_by_text("Chapter 2: Scan")).to_have_count(0)  # its text is not read yet
    page.get_by_role("button", name="Generate", exact=True).click()
    expect(page.get_by_text("Tick at least one chapter")).to_be_visible()
    page.get_by_label("Chapter 1: Processes").check()
    expect(page.get_by_text("Some scanned pages are not read yet and are left out: Chapter 1: Processes")).to_be_visible()
    page.get_by_label("CS301 syllabus").check()
    count.fill("200")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert_accessible(page, "questions from chapters")
    page.get_by_role("button", name="Generate", exact=True).click()
    expect(page.get_by_text("Your request is in the queue.")).to_be_visible()
    post = next(b for _, p, b in api.calls if p.endswith("/ai/generate"))
    assert (post["document_ids"], post["count"]) == ([71, 61], 200) and "document_id" not in post
    page.get_by_label("Make questions from whole chapters").uncheck()
    expect(count).to_have_value("50")


def test_a_textbook_chapter_by_chapter(page: Page) -> None:
    """US-134"""
    api = FakeApi()
    api.docs.append(LONG)
    _open(page, api, "/admin/courses")
    page.get_by_role("button", name="Open CS301").click()
    page.get_by_role("button", name="Add a chapter").click()
    dialog = page.get_by_role("dialog", name="Add a chapter")
    save = dialog.get_by_role("button", name="Add a chapter")
    expect(dialog.get_by_label("Chapter number")).to_have_value("1")
    dialog.get_by_label("Title (optional)").fill("Processes")
    pdf = {"name": "ch1.pdf", "mimeType": "application/pdf"}
    dialog.get_by_label("Chapter file").set_input_files(files=[{**pdf, "buffer": b"0" * (10 * 1024 * 1024 + 1)}])
    expect(save).to_be_disabled()
    dialog.get_by_label("My college may use this book").check()
    save.click()
    expect(dialog.get_by_text("The file is larger than 10 MB.")).to_be_visible()
    assert not any(p.endswith("/syllabus") for _, p, _ in api.calls)  # not sent
    assert_accessible(page, "add a chapter")
    dialog.get_by_label("Chapter file").set_input_files(files=[{**pdf, "buffer": b"%PDF-1.4 scan"}])
    save.click()
    expect(page.get_by_text("Chapter 1: Processes uploaded, but no text could be read from it.")).to_be_visible()
    sent = next(b for m, p, b in api.calls if p.endswith("/syllabus"))
    assert b'name="chapter_no"\r\n\r\n1\r\n' in sent and b'name="rights_confirmed"\r\n\r\ntrue\r\n' in sent

    # Only a chapter can be replaced; the next chapter gets the next number.
    page.get_by_role("button", name="Add a chapter").click()
    expect(dialog.get_by_label("Chapter number")).to_have_value("2")
    dialog.get_by_role("button", name="Cancel").click()
    replace = page.get_by_role("button", name="Replace file:")
    expect(replace).to_have_count(1)
    replace.click()
    dialog = page.get_by_role("dialog", name="Replace the file of Chapter 1: Processes")
    expect(dialog.get_by_text("Questions made from it are kept.")).to_be_visible()
    dialog.get_by_label("Chapter file").set_input_files(files=[{**pdf, "buffer": b"%PDF-1.4 new"}])
    dialog.get_by_label("My college may use this book").check()
    dialog.get_by_role("button", name="Replace file").click()
    expect(page.get_by_text("clearer.pdf")).to_be_visible()
    assert api.calls[-1][:2] == ("PUT", f"/institutions/{INST}/courses/{COURSE}/syllabus/71/file")


def test_scanned_pages_are_read_and_checked(page: Page) -> None:
    """US-135"""
    api = FakeApi()
    api.docs = [{**CHAPTER, "text_status": "reading", "unread_pages": [1, 2, 3], "scan_error": None}, LONG]
    _open(page, api, "/admin/courses")
    page.get_by_role("button", name="Open CS301").click()
    expect(page.get_by_text("Reading", exact=True)).to_be_visible()
    read = page.get_by_role("button", name="Read scanned pages: Chapter 1: Processes")
    expect(read).to_have_count(0)
    # The page asks again by itself.
    api.docs[0] = {**CHAPTER, "text_status": "ready", "total_chars": 100, "unread_pages": [2, 3, 5],
                   "scan_error": "These pages could not be read.", "sections": [_section(1, 1, 50), _section(4, 4, 50)]}
    expect(page.get_by_text("Pages without text: 2-3, 5")).to_be_visible(timeout=10_000)
    expect(page.get_by_text("These pages could not be read.")).to_be_visible()
    assert_accessible(page, "a chapter with unread pages")

    page.get_by_role("button", name="Check text: Chapter 1: Processes").click()
    dialog = page.get_by_role("dialog", name="Check the text of Chapter 1: Processes")
    expect(dialog.get_by_role("region", name="Page 1")).to_contain_text("Whole text of page 1")
    expect(dialog.get_by_role("button", name="Previous")).to_be_disabled()
    dialog.get_by_role("button", name="Next").click()
    expect(dialog.get_by_role("region", name="Page 4")).to_contain_text("Whole text of page 4")
    expect(dialog.get_by_role("button", name="Next")).to_be_disabled()
    assert_accessible(page, "check the text of a chapter")
    dialog.get_by_label("Page or section").select_option(label="Page 1")
    expect(dialog.get_by_role("region", name="Page 1")).to_be_visible()
    if os.getenv("SHOT"):
        page.screenshot(path=os.environ["SHOT"])
    page.keyboard.press("Escape")

    read.click()
    dialog = page.get_by_role("dialog", name="Read the scanned pages of Chapter 1: Processes")
    start = dialog.get_by_role("button", name="Read scanned pages")
    expect(start).to_be_disabled()
    expect(dialog.get_by_text("reads their text: 2-3, 5.")).to_be_visible()
    dialog.get_by_label("My college may use this file").check()
    start.click()
    expect(page.get_by_text("Chapter 1: Processes: reading 2 scanned pages")).to_be_visible()
    assert next(b for _, p, b in api.calls if p.endswith("/scan")) == {"rights_confirmed": True}
    expect(page.get_by_text("Reading", exact=True)).to_be_visible()

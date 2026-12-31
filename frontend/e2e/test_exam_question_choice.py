"""US-114 and US-115: the course of a question, and choosing exam questions by hand. The API is a test double at /api."""
from __future__ import annotations

import json
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_retire_questions import API_ORIGIN, BASE_URL, INST, FakeApi, _q

OFFERINGS = [
    {"id": 7, "name": "CS301 Operating Systems", "course_id": 5, "course_code": "CS301", "course_name": "Operating Systems",
     "term_name": "Odd", "registered_count": 60, "sections": []},
    {"id": 8, "name": "CS351 Machine Learning", "course_id": 6, "course_code": "CS351", "course_name": "Machine Learning",
     "term_name": "Odd", "registered_count": 30, "sections": []},
]


def _row(i: int, **extra) -> dict:
    return {**_q(i, f"Question number {i}"), "status": "approved", "course_id": 5, "used_in": [], "shared": False, **extra}


class ChoiceApi(FakeApi):
    def __init__(self) -> None:
        super().__init__(["institution_admin"])
        self.rows = [_row(i) for i in range(1, 26)]
        self.rows[1].update(used_in=["CIA-1 last year"])
        self.rows[2].update(course_id=None)
        self.asked: list[dict] = []
        self.saved: list[dict] = []
        self.course_set: list[dict] = []
        self.adopted: list[dict] = []
        self.exam = {
            "id": 9, "title": "CIA-1", "status": "draft", "num_questions": 0, "duration_minutes": 30, "attempt_limit": 1,
            "randomize": True, "negative_marking": False, "result_release_rule": "manual", "frozen": False,
            "start_at": None, "end_at": None, "timezone": "UTC", "class_group_id": None, "course_offering_id": 7,
            "offering_name": "CS301", "exam_type": "CIA-1", "weightage": 20, "distribution": [], "chosen_question_ids": [],
        }

    def handle(self, route) -> None:
        req = route.request
        path, base = urlparse(req.url).path.removeprefix("/api"), f"/institutions/{INST}"
        body = json.loads(req.post_data) if req.post_data else {}
        if path == f"{base}/offerings":
            return route.fulfill(json=OFFERINGS)
        if path.startswith(f"{base}/courses/"):
            return route.fulfill(json={"outcomes": [], "can_manage": False})
        if path == f"{base}/exams/question-choices":
            self.asked.append(body)
            rows = [r for r in self.rows if body.get("text", "").lower() in r["text"].lower()
                    and not (body.get("unused") and r["used_in"])]
            start = (body["page"] - 1) * 20
            return route.fulfill(json={"total": len(rows), "page_size": 20, "questions": rows[start:start + 20]})
        if path == f"{base}/exams" and req.method == "GET":
            return route.fulfill(json=[])
        if path == f"{base}/exams" or (path == f"{base}/exams/9" and req.method == "PUT"):
            self.saved.append(body)
            self.exam.update(body)
            return route.fulfill(status=201, json=self.exam)
        if path == f"{base}/exams/9":
            return route.fulfill(json=self.exam)
        if path == f"{base}/exams/9/preview":
            rows = {r["question_id"]: r for r in self.rows}
            return route.fulfill(json=[{**rows[i], "unavailable": i == self.rows[4]["question_id"]}
                                       for i in self.exam["chosen_question_ids"]])
        if path == f"{base}/exams/9/coverage":
            return route.fulfill(json={"questions": 0, "marks": 0, "by_co": [], "by_bloom": []})
        if path == f"{base}/versions/set-course":
            self.course_set.append(body)
            return route.fulfill(json={"done": body["version_ids"], "refused": []})
        if path == "/global/library/search":
            return route.fulfill(json=[_row(1, course_id=None)])
        if path == f"{base}/library/adopted":
            return route.fulfill(json=[_row(1, course_id=a["course_id"]) for a in self.adopted[-1:]])
        if path == f"{base}/library/adopt":
            self.adopted.append(body)
            return route.fulfill(json={"adopted": 1, "already_adopted": 0})
        return super().handle(route)


def _open(page: Page, api: ChoiceApi, path: str) -> None:
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}{path}")


def _tick(page: Page, i: int):
    return page.get_by_role("checkbox", name=f"Select question: Question number {i}", exact=True)


def test_choose_questions_for_a_new_exam(page: Page) -> None:
    api = ChoiceApi()
    _open(page, api, "/admin/exams")
    page.get_by_role("button", name="Create exam").first.click()
    choose = page.get_by_role("button", name="Choose questions")
    expect(choose).to_be_disabled()
    page.get_by_label("Exam title").fill("CIA-1")
    page.get_by_label("Course offering").select_option("7")
    page.get_by_label("Exam type").select_option("CIA-1")
    page.get_by_label("Weightage").fill("20")
    choose.click()

    dialog = page.get_by_role("dialog", name="Choose questions")
    expect(dialog.get_by_text("25 approved questions")).to_be_visible()
    expect(dialog.get_by_text("Used in: CIA-1 last year")).to_be_visible()
    expect(dialog.get_by_text("No course set")).to_be_visible()
    assert_accessible(page, "choosing exam questions")
    _tick(page, 3).check()
    dialog.get_by_role("button", name="Next").click()
    _tick(page, 21).check()
    dialog.get_by_label("Words in the question").fill("number 1")
    dialog.get_by_role("button", name="Search").click()
    _tick(page, 1).check()  # the ticks of other pages are kept
    expect(dialog.get_by_text("3 questions chosen · 3 marks")).to_be_visible()
    dialog.get_by_label("Not used in any exam yet").check()
    expect(_tick(page, 12)).to_be_visible()
    assert api.asked[-1] == {"course_offering_id": 7, "practice": False, "page": 1, "text": "number 1", "unused": True}
    dialog.get_by_role("button", name="Use these questions").click()

    # Back on the form with its entries; the rule nobody asked for is gone.
    expect(page.get_by_label("Exam title")).to_have_value("CIA-1")
    chosen = page.get_by_role("list", name="Questions chosen by hand").get_by_role("listitem")
    expect(chosen).to_have_count(3)
    expect(chosen.first).to_contain_text("Question number 3")
    expect(page.get_by_label("Rule 1 count")).to_have_count(0)
    page.get_by_role("button", name="Remove question 2").click()
    page.get_by_role("button", name="Add rule").click()
    expect(page.get_by_text("Total: 7 questions (2 chosen by hand, 5 by rule).")).to_be_visible()
    assert_accessible(page, "exam form with chosen questions")
    page.get_by_role("button", name="Create draft").click()
    expect(page.get_by_role("heading", name="CIA-1")).to_be_visible()
    assert api.saved[0]["chosen_question_ids"] == [api.rows[2]["question_id"], api.rows[0]["question_id"]]
    assert api.saved[0]["distribution"] == [{"count": 5}]


def test_edit_keeps_the_choice_and_shows_a_lost_question(page: Page) -> None:
    api = ChoiceApi()
    api.exam["chosen_question_ids"] = [api.rows[0]["question_id"], api.rows[4]["question_id"]]
    _open(page, api, "/admin/exams/9")
    page.get_by_role("button", name="Load preview").click()
    expect(page.get_by_text("These questions were chosen by hand.")).to_be_visible()
    expect(page.get_by_text("This question can no longer be used in this exam.")).to_be_visible()
    page.get_by_role("button", name="Edit").first.click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_text("Not available")).to_be_visible()
    dialog.get_by_role("button", name="Remove question 2").click()
    # Escape closes the list of questions, not the form behind it.
    dialog.get_by_role("button", name="Change choice").click()
    expect(_tick(page, 1)).to_be_checked()
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Save changes").click()
    expect(page.get_by_text("Draft saved")).to_be_visible()
    assert api.saved[0]["chosen_question_ids"] == [api.rows[0]["question_id"]]
    assert api.saved[0]["distribution"] == []


def test_a_practice_question_has_to_leave_a_marked_exam(page: Page) -> None:
    """US-132: it was chosen before somebody kept it for practice."""
    api = ChoiceApi()
    api.rows[4].update(allowed_in_practice=True)
    api.exam["chosen_question_ids"] = [api.rows[0]["question_id"], api.rows[4]["question_id"]]
    _open(page, api, "/admin/exams/9")
    page.get_by_role("button", name="Edit").first.click()
    dialog = page.get_by_role("dialog")
    warning = dialog.get_by_text("1 chosen question is kept for practice only.")
    expect(warning).to_be_visible()
    expect(dialog.get_by_role("listitem").nth(1)).to_contain_text("Practice only")
    assert_accessible(page, "exam form with a practice question")
    dialog.get_by_role("button", name="Remove question 2").click()
    expect(warning).to_have_count(0)


def test_another_course_clears_the_choice(page: Page) -> None:
    api = ChoiceApi()
    api.exam["chosen_question_ids"] = [api.rows[0]["question_id"]]
    _open(page, api, "/admin/exams/9")
    page.get_by_role("button", name="Edit").first.click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("listitem")).to_have_count(1)
    dialog.get_by_label("Course offering").select_option("8")
    expect(dialog.get_by_role("listitem")).to_have_count(0)
    dialog.get_by_role("button", name="Save changes").click()
    expect(dialog.get_by_text("Choose questions or add a rule.")).to_be_visible()
    assert api.saved == []


def test_choosing_fits_a_phone(page: Page) -> None:
    page.set_viewport_size({"width": 360, "height": 740})
    api = ChoiceApi()
    _open(page, api, "/admin/exams/9")
    page.get_by_role("button", name="Edit").first.click()
    page.get_by_role("button", name="Choose questions").click()
    _tick(page, 1).check()
    expect(page.get_by_role("button", name="Use these questions")).to_be_in_viewport()
    assert page.evaluate("document.documentElement.scrollWidth") <= 360
    assert page.get_by_role("dialog").evaluate("e => e.scrollWidth <= e.clientWidth")


def test_set_the_course_of_older_questions(page: Page) -> None:
    api = ChoiceApi()
    api.questions = {1: {**_q(1, "Old question"), "status": "approved", "course_id": None}}
    _open(page, api, "/admin/questions")
    page.get_by_label("Course filter").select_option("none")
    page.get_by_role("button", name="Search", exact=True).click()
    assert api.searches[-1]["no_course"] is True
    expect(page.get_by_text("No course: exam rules skip it")).to_be_visible()
    page.get_by_role("checkbox", name="Select question: Old question").check()
    page.get_by_role("button", name="Set course (1)").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Course").select_option("5")
    dialog.get_by_role("button", name="Set course (1)").click()
    expect(page.get_by_text("Course set for 1 question")).to_be_visible()
    assert api.course_set == [{"version_ids": [10], "course_id": 5}]


def test_a_shared_question_is_added_for_a_course(page: Page) -> None:
    api = ChoiceApi()
    _open(page, api, "/admin/global")
    page.get_by_role("button", name="Search", exact=True).click()
    page.get_by_role("button", name="Add to my exam pool").click()
    dialog = page.get_by_role("dialog", name="Which course is this question for?")
    expect(dialog.get_by_role("button", name="Add to my exam pool")).to_be_disabled()
    dialog.get_by_label("Course").select_option("5")
    dialog.get_by_role("button", name="Add to my exam pool").click()
    expect(page.get_by_text("CS301 - Operating Systems").first).to_be_visible()
    assert api.adopted == [{"version_ids": [10], "course_id": 5}]

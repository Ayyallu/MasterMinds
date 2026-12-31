"""Gap #4: item analysis and CO attainment card on the results screen.
API is a test double at /api."""
from __future__ import annotations

import os
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import Page, expect

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
INST = 91
EXAM = 12


def _analysis(target: int) -> dict:
    co1 = 50.0 if target <= 60 else 25.0
    return {
        "exam_id": EXAM, "exam_title": "OS CIA-1", "students": 12, "target_percent": target,
        "average_percent": 62.5, "discrimination_available": True, "min_students_for_discrimination": 5,
        "thresholds": {}, "items": [
            {"no": 1, "version_id": 301, "question_id": 30, "type": "single_mcq", "text": "Which scheduler is preemptive?",
             "marks": 10, "co_id": 1, "co_code": "CO1", "bloom_level": "apply", "students": 12, "answered": 12,
             "correct": 6, "omitted": 0, "facility": 0.5, "discrimination": 1.0, "flags": ["unused_distractor"],
             "options": [
                 {"option_id": 1, "text": "Round robin", "is_correct": True, "chosen": 6, "percent": 50.0},
                 {"option_id": 2, "text": "FCFS", "is_correct": False, "chosen": 6, "percent": 50.0},
                 {"option_id": 3, "text": "SJF", "is_correct": False, "chosen": 0, "percent": 0.0}]},
            {"no": 2, "version_id": 302, "question_id": 31, "type": "single_mcq", "text": "What is a page fault?",
             "marks": 1, "co_id": None, "co_code": None, "bloom_level": None, "students": 12, "answered": 10,
             "correct": 6, "omitted": 2, "facility": 0.5, "discrimination": -1.0,
             "flags": ["negative_discrimination"], "options": []},
        ],
        "by_co": [
            {"co_id": 1, "code": "CO1", "description": "Explain scheduling", "questions": 1, "marks": 10,
             "students": 12, "average_percent": 50.0, "students_at_target": int(12 * co1 / 100),
             "attainment_percent": co1},
            {"co_id": None, "code": None, "description": "Not tagged with a course outcome", "questions": 1,
             "marks": 1, "students": 12, "average_percent": 50.0, "students_at_target": 6, "attainment_percent": 50.0},
        ],
        "by_bloom": [
            {"level": "apply", "label": "Apply", "questions": 1, "marks": 10, "students": 12, "average_percent": 50.0,
             "students_at_target": 6, "attainment_percent": 50.0},
        ],
        "by_topic": [
            {"topic": "paging", "questions": 1, "marks": 1, "students": 12, "average_percent": 40.0,
             "students_at_target": 5, "attainment_percent": 41.7},
            {"topic": "scheduling", "questions": 1, "marks": 10, "students": 12, "average_percent": 50.0,
             "students_at_target": 6, "attainment_percent": 50.0},
        ],
    }


class FakeApi:
    def __init__(self, status: str = "closed") -> None:
        self.status = status
        self.targets: list[int] = []

    def handle(self, route) -> None:
        req = route.request
        url = urlparse(req.url)
        path = url.path.removeprefix("/api")
        if path == "/auth/me":
            return route.fulfill(json={
                "id": 5, "full_name": "Asha Admin", "email": "staff@demo.example.com", "is_super_admin": False,
                "roles": ["institution_admin"], "institution_ids": [INST], "mfa_enabled": False,
                "mfa_setup_required": False,
            })
        if path == f"/institutions/{INST}/exams":
            return route.fulfill(json=[{"id": EXAM, "title": "OS CIA-1", "status": self.status,
                                        "class_group_name": None, "results_published": False}])
        if path == f"/institutions/{INST}/exams/{EXAM}/report":
            return route.fulfill(json={
                "exam_id": EXAM, "exam_title": "OS CIA-1", "exam_status": self.status, "results_published": False,
                "participants": 0, "completed": 0, "score_distribution": [], "rows": [],
            })
        if path == f"/institutions/{INST}/exams/{EXAM}/analysis":
            target = int(parse_qs(url.query).get("target", ["60"])[0])
            self.targets.append(target)
            return route.fulfill(json=_analysis(target))
        route.fulfill(status=404, json={"detail": f"Unexpected {req.method} {path}"})


def _open(page: Page, api: FakeApi) -> None:
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}/admin/results?exam={EXAM}")
    expect(page.get_by_text("Per-student results")).to_be_visible()


def test_item_analysis_shows_attainment_and_flags(page: Page) -> None:
    api = FakeApi()
    _open(page, api)
    card = page.get_by_test_id("item-analysis")
    expect(card).to_contain_text("12 students, average 62.5%")
    co_row = card.get_by_role("row").filter(has_text="CO1").first
    expect(co_row).to_contain_text("6 / 12")
    expect(co_row).to_contain_text("50%")
    q2 = card.get_by_role("row").filter(has_text="What is a page fault?")
    expect(q2).to_contain_text("Check this question")
    expect(q2).to_contain_text("2 left blank")

    # US-10: the weakest topic comes first.
    expect(card.get_by_text("Score by topic, weakest first")).to_be_visible()
    topics = card.get_by_role("table").filter(has_text="scheduling").get_by_role("row")
    expect(topics.nth(1)).to_contain_text("paging")
    expect(topics.nth(1)).to_contain_text("40%")

    q1 = card.get_by_role("row").filter(has_text="Which scheduler is preemptive?")
    expect(q1.get_by_text("Unused option")).to_be_visible()
    q1.get_by_role("button", name="Show options").click()
    expect(q1).to_contain_text("chosen by 6 (50%)")
    expect(q1.get_by_text("Correct answer")).to_be_visible()

    card.get_by_label("Target score (%)").fill("80")
    card.get_by_role("button", name="Recalculate").click()
    expect(card.get_by_role("row").filter(has_text="CO1").first).to_contain_text("3 / 12")
    assert api.targets == [60, 80]

    card.get_by_label("Target score (%)").fill("0")
    card.get_by_role("button", name="Recalculate").click()
    expect(card.get_by_text("Enter a target between 1 and 100")).to_be_visible()
    assert api.targets == [60, 80]


def test_no_analysis_before_the_exam_closes(page: Page) -> None:
    api = FakeApi(status="live")
    _open(page, api)
    expect(page.get_by_test_id("item-analysis")).to_have_count(0)
    assert api.targets == []

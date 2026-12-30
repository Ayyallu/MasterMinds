"""US-12: images in questions and options, in the question editor and on the
student result. The API is a test double at /api."""
from __future__ import annotations

import base64
import os
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

from a11y import assert_accessible
from test_course_outcomes import INST, FakeApi, _open
from test_dashboards import COLLEGE, PROFILE, _me

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")

# A 1x1 transparent PNG.
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)


class ImageApi(FakeApi):
    def handle(self, route) -> None:
        req = route.request
        path = urlparse(req.url).path.removeprefix("/api")
        if path == f"/institutions/{INST}/question-images" and req.method == "POST":
            self.calls.append(("POST", path, None))
            return route.fulfill(status=201, json={"id": 5, "url": "/question-images/5",
                                                   "content_type": "image/png", "size_bytes": len(PNG)})
        if path == "/question-images/5":
            return route.fulfill(body=PNG, content_type="image/png")
        return super().handle(route)


def test_question_editor_adds_image_with_alt_text(page: Page) -> None:
    api = ImageApi()
    _open(page, api, "/admin/questions")
    page.get_by_role("button", name="New question").click()
    page.get_by_label("Question text").fill("Which bulb lights first?")
    page.get_by_label("Option 1 text").fill("Bulb A")
    page.get_by_label("Option 2 text").fill("Bulb B")
    page.get_by_label("Question image: file").set_input_files(
        files=[{"name": "circuit.png", "mimeType": "image/png", "buffer": PNG}]
    )
    alt = page.get_by_label("Question image: alt text")
    expect(alt).to_be_visible()
    # Saving without alt text is refused in the form.
    page.get_by_role("button", name="Create question").click()
    expect(page.get_by_text("Describe the image for screen-reader users").first).to_be_visible()
    alt.fill("Circuit with two bulbs in series")
    expect(page.locator('img[alt="Circuit with two bulbs in series"]')).to_be_visible()
    assert_accessible(page, "question form with an image")
    page.get_by_role("button", name="Create question").click()
    expect(page.get_by_text("Question created as draft.")).to_be_visible()
    post = next(b for m, p, b in api.calls if p == f"/institutions/{INST}/questions")
    assert post["image"] == {"id": 5, "alt": "Circuit with two bulbs in series"}
    assert [o["image"] for o in post["options"]] == [None, None]


def test_student_result_shows_images_with_alt_text(page: Page) -> None:
    img = {"id": 5, "url": "/question-images/5", "alt": "Velocity-time graph"}
    result = {
        "attempt_id": 78, "exam_id": 5, "exam_title": "Physics Quiz", "attempt_no": 1,
        "total_marks": 2, "awarded_marks": 2,
        "questions": [
            {"version_id": 1, "type": "single_mcq", "text": "Read the graph.", "image": img,
             "options": [{"id": 11, "text": "Constant speed", "selected": True,
                          "image": {**img, "alt": "Flat line"}},
                         {"id": 12, "text": "Speeding up", "selected": False}],
             "your_answer": None, "answered": True, "marks": 2, "awarded": 2, "correct": True},
        ],
    }

    def handle(route) -> None:
        path = urlparse(route.request.url).path.removeprefix("/api")
        if path == "/auth/me":
            return route.fulfill(json=_me(["student"]))
        if path == "/institutions/7/profile":
            return route.fulfill(json=COLLEGE)
        if path == "/student/profile":
            return route.fulfill(json=PROFILE)
        if path == "/attempts/78/result":
            return route.fulfill(json=result)
        if path == "/question-images/5":
            return route.fulfill(body=PNG, content_type="image/png")
        route.fulfill(status=404, json={"detail": f"Unexpected {path}"})

    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", handle)
    page.goto(f"{BASE_URL}/student/results/78")
    answers = page.get_by_role("region", name="Your answers")
    expect(answers.get_by_role("img", name="Velocity-time graph")).to_be_visible()
    expect(answers.get_by_role("img", name="Flat line")).to_be_visible()
    assert_accessible(page, "student result with images")

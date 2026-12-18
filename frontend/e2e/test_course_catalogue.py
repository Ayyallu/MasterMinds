"""US-29: College Admin places courses in programme semesters. API is a test double at /api."""
from __future__ import annotations

import json
import os
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import Page, expect

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
INST = 92

PROGS = [
    {"id": 1, "department_id": 7, "department_name": "CSE", "name": "B.Tech CSE", "code": "BTCSE", "level": "ug",
     "semesters": 8, "semester_list": list(range(1, 9)), "regulation": "R2023", "is_legacy": False,
     "batch_count": 0, "course_count": 0, "student_count": 0},
    {"id": 2, "department_id": 7, "department_name": "CSE", "name": "B.Tech ECE", "code": "BTECE", "level": "ug",
     "semesters": 8, "semester_list": list(range(1, 9)), "regulation": "R2023", "is_legacy": False,
     "batch_count": 0, "course_count": 1, "student_count": 0},
]


class FakeApi:
    def __init__(self) -> None:
        self.courses = [{"id": 50, "code": "MA101", "name": "Engineering Mathematics", "credits": 4.0,
                         "course_type": "theory", "regulation": None, "department_id": None}]
        self.placements: dict[int, list[dict]] = {1: [], 2: []}
        self.posts: list[dict] = []
        self.moves: list[dict] = []

    def _place(self, pid, course, semester):
        row = {"id": 100 + len(self.posts), "programme_id": pid, "semester": semester, "course_id": course["id"],
               **{k: course[k] for k in ("code", "name", "credits", "course_type", "regulation")}}
        self.placements[pid].append(row)
        return row

    def handle(self, route) -> None:
        req = route.request
        url = urlparse(req.url)
        path = url.path.removeprefix("/api")
        if path == "/auth/me":
            return route.fulfill(json={"id": 5, "full_name": "Asha Admin", "email": "asha@demo.example.com",
                                       "is_super_admin": False, "roles": ["institution_admin"], "institution_ids": [INST],
                                       "mfa_enabled": False, "mfa_setup_required": False})
        b = f"/institutions/{INST}"
        if path == f"{b}/departments":
            return route.fulfill(json=[{"id": 7, "name": "CSE", "code": "CSE"}])
        if path == f"{b}/programmes":
            return route.fulfill(json=PROGS)
        if path == f"{b}/courses":
            return route.fulfill(json=self.courses)
        for pid in (1, 2):
            if path == f"{b}/programmes/{pid}/courses":
                if req.method == "POST":
                    body = json.loads(req.post_data or "{}")
                    self.posts.append(body)
                    if "new_course" in body:
                        nc = body["new_course"]
                        if any(c["code"].upper() == nc["code"].upper() and c["regulation"] == nc["regulation"] for c in self.courses):
                            return route.fulfill(status=409, json={"detail": "This course code already exists for this regulation"})
                        course = {"id": 60 + len(self.courses), **nc, "department_id": None}
                        self.courses.append(course)
                    else:
                        course = next(c for c in self.courses if c["id"] == body["course_id"])
                    return route.fulfill(status=201, json=self._place(pid, course, body["semester"]))
                sem = parse_qs(url.query).get("semester")
                rows = [p for p in self.placements[pid] if not sem or p["semester"] == int(sem[0])]
                return route.fulfill(json=rows)
            if path.startswith(f"{b}/programmes/{pid}/courses/") and req.method == "PUT":
                body = json.loads(req.post_data or "{}")
                self.moves.append(body)
                pc = next(p for p in self.placements[pid] if p["id"] == int(path.rsplit("/", 1)[1]))
                pc["semester"] = body["semester"]
                return route.fulfill(json=pc)
        route.fulfill(status=404, json={"detail": f"Unexpected {path}"})


def test_add_new_and_shared_courses_to_semesters(page: Page) -> None:
    api = FakeApi()
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", api.handle)
    page.goto(f"{BASE_URL}/admin/academic")
    page.get_by_role("tab", name="Programmes").click()
    expect(page.get_by_text("No courses in this semester yet")).to_be_visible()

    # New course CS301 into semester 5 of B.Tech CSE.
    page.get_by_label("Create a new course").check()
    page.get_by_label("Semester", exact=True).select_option("5")
    page.get_by_label("Course code").fill("CS301")
    page.get_by_label("Course title").fill("Operating Systems")
    page.get_by_label("Credits", exact=True).fill("4")
    page.get_by_label("Type", exact=True).select_option("theory")
    page.get_by_label("Regulation", exact=True).fill("R2023")
    page.get_by_role("button", name="Add to semester").click()
    row = page.get_by_role("row").filter(has_text="CS301")
    expect(row).to_contain_text("Operating Systems")
    expect(row).to_contain_text("Theory")
    assert api.posts[0] == {"semester": 5, "new_course": {"code": "CS301", "name": "Operating Systems", "credits": 4,
                                                          "course_type": "theory", "regulation": "R2023"}}

    # Same code + regulation again is refused with the server's message.
    page.get_by_label("Course code").fill("cs301")
    page.get_by_label("Course title").fill("OS again")
    page.get_by_label("Regulation", exact=True).fill("R2023")
    page.get_by_role("button", name="Add to semester").click()
    expect(page.get_by_text("This course code already exists for this regulation")).to_be_visible()

    # Link the shared MA101 to semester 1, then move it to semester 2.
    page.get_by_label("Link an existing course").check()
    page.get_by_label("Semester", exact=True).select_option("1")
    page.get_by_label("Course", exact=True).select_option("50")
    page.get_by_role("button", name="Add to semester").click()
    expect(page.get_by_role("row").filter(has_text="MA101")).to_be_visible()
    assert api.posts[-1] == {"semester": 1, "course_id": 50}
    page.get_by_label("Move MA101 to semester").select_option("2")
    expect(page.get_by_text("MA101 moved to semester 2.")).to_be_visible()
    assert api.moves == [{"semester": 2}]

    # Filter by semester.
    page.get_by_label("Show semester").select_option("5")
    expect(page.get_by_role("row").filter(has_text="MA101")).to_have_count(0)
    expect(page.get_by_role("row").filter(has_text="CS301")).to_be_visible()

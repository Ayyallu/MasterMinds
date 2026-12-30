"""US-108: the internal marks sheet marks where a supplementary result counts.
The API is a test double at /api."""
from __future__ import annotations

import copy
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

from a11y import assert_accessible
import test_internal_marks as im

SHEET = copy.deepcopy(im.SHEET)
# Bala was absent from CIA-1's Unit 1 and sat its supplementary exam (out of 25).
SHEET["rows"][1]["exams"][0] = {"exam_id": 1, "state": "scored", "marks": 20, "weighted": "16.00",
                                "supplementary": {"exam_id": 9, "title": "Unit 1 supplementary", "out_of": 25}}


def handle(route) -> None:
    path = urlparse(route.request.url).path.removeprefix("/api")
    if path == f"/institutions/{im.INST}/offerings/50/internal-marks":
        return route.fulfill(json=SHEET)
    im.handle(route)


def test_supplementary_result_is_marked(page: Page) -> None:
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{im.API_ORIGIN}/**", handle)
    page.goto(f"{im.BASE_URL}/admin/courses")
    page.get_by_role("button", name="Open CS301").click()
    expect(page.get_by_text("Internal marks", exact=True)).to_be_visible()
    # The course page also lists registrations, so pick the internal marks rows by a mark.
    bala = page.get_by_role("row").filter(has_text="23CS002").filter(has_text="16.00")
    expect(bala).to_contain_text("Supplementary")
    asha = page.get_by_role("row").filter(has_text="23CS001").filter(has_text="28.00")
    expect(asha).not_to_contain_text("Supplementary")
    expect(page.get_by_text("Where marked Supplementary", exact=False)).to_be_visible()
    assert_accessible(page, "internal marks sheet with a supplementary result")

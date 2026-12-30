"""US-107: the printable internal marks sheet of a course offering.
The API is a test double at /api."""
from __future__ import annotations

import copy
import os
from urllib.parse import urlparse

from playwright.sync_api import Page, expect

from test_internal_marks import INST, OFFERING, SHEET, handle as marks_handle

BASE_URL = os.getenv("PLAYWRIGHT_BASE_URL", "http://127.0.0.1:3000")
API_ORIGIN = os.getenv("PLAYWRIGHT_API_ORIGIN", f"{BASE_URL}/api")
PRINTABLE = {
    **SHEET, "college_name": "Demo College", "has_logo": False, "logo_updated_at": None,
    "department_name": "CSE", "term_name": "Odd 2026 2026-27", "sections": ["BTCSE 2023-27 A"],
    "faculty": ["Dr. Rao"], "printed_at": "2026-12-29T10:15:00+05:30", "time_zone": "Asia/Kolkata",
    "provisional": True,
}


def handle(route) -> None:
    path = urlparse(route.request.url).path.removeprefix("/api")
    if path == f"/institutions/{INST}/offerings/{OFFERING['id']}/internal-marks/sheet":
        return route.fulfill(json=PRINTABLE)
    marks_handle(route)


def _open(page: Page, url: str) -> None:
    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", handle)
    page.goto(url)


def test_internal_marks_links_to_sheet(page: Page) -> None:
    _open(page, f"{BASE_URL}/admin/courses")
    page.get_by_role("button", name="Open CS301").click()
    expect(page.get_by_role("link", name="Mark sheet")).to_have_attribute(
        "href", f"/admin/courses/marksheet?offering={OFFERING['id']}")


def test_sheet_prints_contributions_and_provisional(page: Page) -> None:
    _open(page, f"{BASE_URL}/admin/courses/marksheet?offering={OFFERING['id']}")
    sheet = page.locator(".marksheet-sheet")
    expect(sheet).to_contain_text("Demo College")
    expect(sheet).to_contain_text("Internal marks sheet")
    expect(sheet).to_contain_text("Provisional")
    expect(sheet).to_contain_text("CS301 Operating Systems")
    expect(sheet).to_contain_text("29 Dec 2026")
    expect(page.get_by_role("columnheader", name="CIA-1 Unit 1 (/20.00)")).to_be_visible()
    expect(page.get_by_role("columnheader", name="Total (/40.00)")).to_be_visible()
    rows = sheet.locator("tbody tr")
    expect(rows).to_have_count(2)
    expect(rows.nth(0)).to_contain_text("123CS001Asha Rao16.0012.0028.00")
    expect(rows.nth(1)).to_contain_text("223CS002Bala K18.00AB18.00")
    expect(sheet).to_contain_text("Faculty's signature")
    expect(sheet).to_contain_text("Head of Department's signature")
    # Printing hides the app shell and the buttons.
    page.emulate_media(media="print")
    expect(page.locator(".sidebar")).to_be_hidden()
    expect(page.get_by_role("button", name="Print")).to_be_hidden()
    expect(sheet).to_be_visible()


def test_sheet_marks_a_supplementary_result(page: Page) -> None:
    """US-108: the cell where the better supplementary result counts is marked
    and a footnote names the supplementary exam; the number equals the CSV's."""
    printable = copy.deepcopy(PRINTABLE)
    printable["rows"][1]["exams"][1] = {
        "exam_id": printable["exams"][1]["exam_id"], "state": "scored", "marks": 20, "weighted": "16.00",
        "supplementary": {"exam_id": 9, "title": "Unit 2 supplementary", "out_of": 25}}
    printable["rows"][1]["internal_total"] = "34.00"

    def supp_handle(route) -> None:
        path = urlparse(route.request.url).path.removeprefix("/api")
        if path == f"/institutions/{INST}/offerings/{OFFERING['id']}/internal-marks/sheet":
            return route.fulfill(json=printable)
        marks_handle(route)

    page.add_init_script("localStorage.setItem('mm_access_token', 'automation-token');")
    page.route(f"{API_ORIGIN}/**", supp_handle)
    page.goto(f"{BASE_URL}/admin/courses/marksheet?offering={OFFERING['id']}")
    sheet = page.locator(".marksheet-sheet")
    rows = sheet.locator("tbody tr")
    expect(rows.nth(1)).to_contain_text("223CS002Bala K18.0016.00 Supp.34.00")
    expect(rows.nth(0)).not_to_contain_text("Supp.")
    expect(sheet).to_contain_text("Supp.: the student's better supplementary result counts")
    expect(sheet).to_contain_text("(Unit 2 supplementary)")

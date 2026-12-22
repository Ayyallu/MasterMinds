"""US-03: a new attempt may start only within the late-entry limit."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.services.attempt_service import _available
from app.services.auth_service import AuthError

START = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)


def _exam(late: int):
    return SimpleNamespace(status="live", start_at=START, end_at=START + timedelta(hours=3),
                           late_entry_minutes=late)


def test_no_limit_allows_start_any_time_in_window():
    _available(_exam(0), START + timedelta(hours=2))


def test_start_allowed_up_to_the_limit():
    _available(_exam(15), START + timedelta(minutes=15))


def test_start_refused_after_the_limit():
    with pytest.raises(AuthError) as exc:
        _available(_exam(15), START + timedelta(minutes=16))
    assert exc.value.status_code == 409
    assert "15 minutes" in exc.value.message


async def test_limit_is_returned_and_validated(client, factory):
    from tests.test_offerings import _college

    c = await _college(client, factory, "LTE")
    off = (await client.post(f"{c['base']}/offerings", json={
        "course_id": c["cs301"], "term_id": c["term"], "section_ids": [c["sec"]["A"]],
        "faculty_user_ids": [c["rao"].id]}, headers=c["h"])).json()
    body = {"title": "Quiz", "course_offering_id": off["id"], "exam_type": "Quiz", "weightage": 5,
            "duration_minutes": 30, "late_entry_minutes": 10,
            "distribution": [{"type": "single_mcq", "count": 1}]}
    r = await client.post(f"{c['base']}/exams", json=body, headers=c["h"])
    assert r.status_code == 201, r.text
    assert r.json()["late_entry_minutes"] == 10
    r = await client.post(f"{c['base']}/exams", json={**body, "late_entry_minutes": 2000}, headers=c["h"])
    assert r.status_code == 422

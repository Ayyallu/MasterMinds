"""US-112: the live view of an exam."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update

from app.models import AttemptAnswer, AttemptSignal, ExamAttempt, RoleName
from tests.test_descriptive_questions import _sit, env  # noqa: F401
from tests.test_scoring import _headers


def _row(view, roll):
    return next(r for r in view["rows"] if r["register_number"] == roll)


async def _live(client, env, headers=None):
    r = await client.get(f"{env['base']}/exams/{env['eid']}/live", headers=headers or env["admin"])
    assert r.status_code == 200, r.text
    return r.json()


async def test_states_of_a_student(client, env, sessionmaker):
    view = await _live(client, env)
    assert view["counts"] == {"not_started": 2, "writing": 0, "offline": 0, "submitted": 0}
    assert view["total_questions"] == 3

    aid, sh = await _sit(client, env, "dqa@example.com", submit=False)
    row = _row(await _live(client, env), "R1")
    # An app that sends no signal is writing, with the time of its last save, never offline.
    assert row["state"] == "writing" and row["last_heard_at"] is None and row["last_saved_at"]
    assert row["answered"] == 3 and 3500 < row["seconds_left"] <= 3600
    async with sessionmaker() as s:
        await s.execute(update(AttemptAnswer).values(updated_at=datetime.now(timezone.utc) - timedelta(hours=1)))
        await s.commit()
    assert _row(await _live(client, env), "R1")["state"] == "writing"

    # Clearing an answer lowers the count.
    async with sessionmaker() as s:
        vid = (await s.get(ExamAttempt, aid)).snapshot["questions"][0]["version_id"]
        q = next(q for q in (await s.get(ExamAttempt, aid)).snapshot["questions"] if q["type"] == "essay")
    assert (await client.put(f"/attempts/{aid}/answers/{q['version_id']}", json={"text": ""}, headers=sh)).status_code == 200
    assert vid and _row(await _live(client, env), "R1")["answered"] == 2

    for _ in range(2):  # the second one updates the same row
        assert (await client.post(f"/attempts/{aid}/signal", headers=sh)).status_code == 204
    assert _row(await _live(client, env), "R1")["last_heard_at"]
    old = datetime.now(timezone.utc) - timedelta(seconds=95)
    async with sessionmaker() as s:
        assert len((await s.scalars(select(AttemptSignal))).all()) == 1
        await s.execute(update(AttemptSignal).values(seen_at=old))
        await s.execute(update(AttemptAnswer).values(updated_at=old - timedelta(minutes=5)))
        await s.commit()
    view = await _live(client, env)
    assert view["rows"][0]["register_number"] == "R1" and view["rows"][0]["state"] == "offline"
    assert view["rows"][0]["last_heard_at"].startswith(old.isoformat()[:19])
    assert view["counts"]["offline"] == 1
    # Back again with the next signal.
    await client.post(f"/attempts/{aid}/signal", headers=sh)
    assert _row(await _live(client, env), "R1")["state"] == "writing"

    await client.post(f"/attempts/{aid}/submit", headers=sh)
    view = await _live(client, env)
    assert _row(view, "R1")["state"] == "submitted" and _row(view, "R1")["submitted_at"]
    assert (await client.post(f"/attempts/{aid}/signal", headers=sh)).status_code == 409


async def test_who_may_see_it_and_what_they_see(client, env, factory):
    await client.put(f"{env['base']}/accommodations", headers=env["admin"],
                     json={"student_user_id": env["a"].id, "exam_id": None, "extra_percent": 50})
    aid, sh = await _sit(client, env, "dqa@example.com", submit=False)
    admin_row = _row(await _live(client, env), "R1")
    assert admin_row["extra_minutes"] == 30 and admin_row["left_exam"] == 0
    faculty = await _headers(client, "dqfac@example.com")
    view = await _live(client, env, faculty)
    row = _row(view, "R1")
    # Extra time and leaving the exam stay with College Admins; the answers with nobody.
    assert "extra_minutes" not in row and "left_exam" not in row and view["admin"] is False
    assert row["seconds_left"] > 3600
    assert "Light to sugar" not in str(view) and "options" not in str(view)

    url = f"{env['base']}/exams/{env['eid']}/live"
    other = await _headers(client, "dqother@example.com")
    r = await client.get(url, headers=other)
    assert r.status_code == 404 and r.json()["detail"] == "Exam not found"
    assert (await client.get(url, headers=sh)).status_code == 403
    elsewhere = await factory.institution("ELSE")
    await factory.user(email="else@example.com", role=RoleName.institution_admin, institution=elsewhere)
    eh = await _headers(client, "else@example.com")
    assert (await client.get(url, headers=eh)).status_code == 403
    assert (await client.get(f"/institutions/{elsewhere.id}/exams/{env['eid']}/live", headers=eh)).status_code == 404
    # Only the student of the attempt sends its signal.
    bh = await _headers(client, "dqb@example.com")
    assert (await client.post(f"/attempts/{aid}/signal", headers=bh)).status_code == 404

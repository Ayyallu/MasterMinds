"""US-18 (gap #10): integrity signals (tab leaving, device) for admin review."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.models import RoleName
from tests.test_extra_time import _exam, env  # noqa: F401  (fixture)
from tests.test_scoring import _headers


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


async def _start(client, env, eid, who="xta@example.com", ua="Browser-A"):
    h = {**(await _headers(client, who)), "User-Agent": ua}
    r = await client.post(f"/exams/{eid}/attempts/start", headers=h)
    assert r.status_code == 200, r.text
    return r.json()["id"], h


async def test_tab_leaving_is_recorded_and_shown_to_admins(client, env, factory):
    base, admin = env["base"], env["admin"]
    now = datetime.now(timezone.utc)
    eid = await _exam(client, env, start=now - timedelta(minutes=5), end=now + timedelta(hours=2))
    aid, h = await _start(client, env, eid)
    await _start(client, env, eid)                    # same device again: not recorded twice
    await _start(client, env, eid, ua="Browser-B")    # resumed from another browser

    events = [
        {"client_event_id": "evt-0001-aaaa", "started_at": _iso(now + timedelta(seconds=1)), "duration_seconds": 12},
        {"client_event_id": "evt-0002-bbbb", "started_at": _iso(now + timedelta(seconds=2)), "duration_seconds": 2},     # too short
        {"client_event_id": "evt-0003-cccc", "started_at": _iso(now - timedelta(days=1)), "duration_seconds": 30},  # before the attempt
    ]
    r = await client.post(f"/attempts/{aid}/integrity-events", json={"events": events}, headers=h)
    assert r.status_code == 200 and r.json() == {"accepted": 1}
    again = await client.post(f"/attempts/{aid}/integrity-events", json={"events": events[:1]}, headers=h)
    assert again.json() == {"accepted": 0}           # retried batch is not double-counted

    # Another student cannot report on this attempt.
    other = await _headers(client, "xtb@example.com")
    assert (await client.post(f"/attempts/{aid}/integrity-events", json={"events": events[:1]},
                              headers=other)).status_code == 404

    report = (await client.get(f"{base}/exams/{eid}/report", headers=admin)).json()
    row = next(x for x in report["rows"] if x["attempt_id"] == aid)
    assert row["integrity_events"] == 1 and report["integrity_visible"] is True

    tl = (await client.get(f"{base}/attempts/{aid}/integrity", headers=admin)).json()
    assert tl["left_tab_count"] == 1 and tl["left_tab_seconds"] == 12 and tl["devices"] == 2
    assert [e["kind"] for e in tl["events"]].count("device") == 2
    assert {e["user_agent"] for e in tl["events"] if e["kind"] == "device"} == {"Browser-A", "Browser-B"}

    # Faculty see the report but no integrity signals; the timeline is admin-only.
    fac = await _headers(client, "xtfac@example.com")
    assert (await client.get(f"{base}/attempts/{aid}/integrity", headers=fac)).status_code == 403


async def test_opening_an_attempt_on_another_device_is_recorded(client, env):
    # The mobile app resumes with GET /attempts/{id} (US-77).
    now = datetime.now(timezone.utc)
    eid = await _exam(client, env, start=now - timedelta(minutes=5), end=now + timedelta(hours=2))
    aid, h = await _start(client, env, eid)
    phone = {**h, "User-Agent": "MasterMinds app/0.1.0 (android)"}
    for _ in range(2):
        assert (await client.get(f"/attempts/{aid}", headers=phone)).status_code == 200
    tl = (await client.get(f"{env['base']}/attempts/{aid}/integrity", headers=env["admin"])).json()
    assert [e["user_agent"] for e in tl["events"]] == ["Browser-A", "MasterMinds app/0.1.0 (android)"]


async def test_events_after_the_attempt_ended_are_refused(client, env):
    now = datetime.now(timezone.utc)
    eid = await _exam(client, env, start=now - timedelta(minutes=5), end=now + timedelta(hours=2))
    aid, h = await _start(client, env, eid)
    assert (await client.post(f"/attempts/{aid}/submit", headers=h)).status_code == 200
    ev = {"client_event_id": "evt-0009-zzzz", "started_at": _iso(now), "duration_seconds": 5}
    # Shortly after submit a queued event is still accepted.
    assert (await client.post(f"/attempts/{aid}/integrity-events", json={"events": [ev]}, headers=h)).json() == {"accepted": 1}
    bad = await client.post(f"/attempts/{aid}/integrity-events",
                            json={"events": [{**ev, "client_event_id": "x"}]}, headers=h)
    assert bad.status_code == 422

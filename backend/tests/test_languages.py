"""Owner decision 2026-12-22: the College Admin turns languages on; users choose."""
from __future__ import annotations

from sqlalchemy import select

from app.models import AuditEvent
from tests.test_offerings import _college, _headers


async def test_admin_turns_languages_on(client, factory, sessionmaker):
    c = await _college(client, factory, "LNG")
    base, h = c["base"], c["h"]
    prof = (await client.get(f"{base}/profile", headers=h)).json()
    assert prof["enabled_languages"] == ["en"] and prof["default_language"] == "en"

    url = f"{base}/languages"
    r = await client.put(url, json={"enabled_languages": ["en", "HI", "ur", "hi"], "default_language": "hi"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["enabled_languages"] == ["en", "hi", "ur"] and r.json()["default_language"] == "hi"

    for body, msg in [
        ({"enabled_languages": ["en", "fr"], "default_language": "en"}, "Choose supported languages"),
        ({"enabled_languages": [], "default_language": "en"}, "Turn on at least one language"),
        ({"enabled_languages": ["en"], "default_language": "es"},
         "The default language must be one of the languages turned on"),
    ]:
        r = await client.put(url, json=body, headers=h)
        assert r.status_code == 422 and r.json()["detail"] == msg

    # Faculty read the settings but cannot change them.
    fh = await _headers(client, "rao@LNG.edu")
    assert (await client.get(f"{base}/profile", headers=fh)).json()["default_language"] == "hi"
    assert (await client.put(url, json={"enabled_languages": ["en"], "default_language": "en"},
                             headers=fh)).status_code == 403

    pub = (await client.get("/public/colleges/LNG")).json()
    assert pub["default_language"] == "hi" and pub["enabled_languages"] == ["en", "hi", "ur"]

    async with sessionmaker() as s:
        ev = await s.scalar(select(AuditEvent).where(AuditEvent.event_type == "college.languages_changed"))
        assert ev.detail == {"previous": {"enabled": ["en"], "default": "en"},
                             "new": {"enabled": ["en", "hi", "ur"], "default": "hi"}}


async def test_user_chooses_language(client, factory):
    c = await _college(client, factory, "LNU")
    fh = await _headers(client, "rao@LNU.edu")
    assert (await client.get("/auth/me", headers=fh)).json()["language"] is None
    r = await client.put("/auth/me/language", json={"language": "UR"}, headers=fh)
    assert r.status_code == 200 and r.json()["language"] == "ur"
    assert (await client.get("/auth/me", headers=fh)).json()["language"] == "ur"
    r = await client.put("/auth/me/language", json={"language": "fr"}, headers=fh)
    assert r.status_code == 422 and r.json()["detail"] == "Choose a supported language"
    r = await client.put("/auth/me/language", json={"language": None}, headers=fh)
    assert r.json()["language"] is None

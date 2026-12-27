"""B4 / US-103: lowest supported version of the mobile app."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.config import Settings, get_settings


async def test_every_version_is_supported_by_default(client):
    r = await client.get("/public/app")
    assert r.status_code == 200
    assert r.json() == {"min_version": None, "android_url": None, "ios_url": None}


async def test_configured_version_is_public(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "mobile_min_version", "1.2.0")
    monkeypatch.setattr(get_settings(), "mobile_android_url", "https://store.example/app")
    assert (await client.get("/public/app")).json() == {
        "min_version": "1.2.0", "android_url": "https://store.example/app", "ios_url": None,
    }


@pytest.mark.parametrize("values", [
    {"mobile_min_version": "1.2"}, {"mobile_min_version": "v1.2.0"},
    {"mobile_android_url": "http://store.example/app"}, {"mobile_ios_url": "javascript:alert(1)"},
])
def test_wrong_values_stop_the_server_from_starting(values):
    with pytest.raises(ValidationError):
        Settings(**values)

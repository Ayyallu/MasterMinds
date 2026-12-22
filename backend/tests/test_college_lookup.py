"""US-48: public college lookup for the sign-in page."""
from __future__ import annotations

from sqlalchemy import update

from app.models import Institution

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


async def _setup(factory, sessionmaker):
    abc = await factory.institution("ABC")
    xyz = await factory.institution("XYZ")
    off = await factory.institution("OFF")
    async with sessionmaker() as s:
        await s.execute(update(Institution).where(Institution.id == abc.id).values(
            name="Anna Bharathi College", city="Coimbatore", logo_data=PNG, logo_content_type="image/png"))
        await s.execute(update(Institution).where(Institution.id == xyz.id).values(
            name="Xavier Institute of Technology", city="Chennai"))
        await s.execute(update(Institution).where(Institution.id == off.id).values(
            name="Annamalai Old College", city="Coimbatore", status="disabled"))
        await s.commit()


async def test_college_link_shows_name_and_logo(client, factory, sessionmaker):
    await _setup(factory, sessionmaker)
    r = await client.get("/public/colleges/abc")
    assert r.status_code == 200
    assert r.json() == {"code": "ABC", "name": "Anna Bharathi College", "city": "Coimbatore", "has_logo": True,
                        "default_language": "en", "enabled_languages": ["en"]}
    logo = await client.get("/public/colleges/ABC/logo")
    assert logo.status_code == 200 and logo.content == PNG and logo.headers["content-type"] == "image/png"
    assert (await client.get("/public/colleges/XYZ/logo")).status_code == 404
    # Disabled and unknown colleges look the same.
    for code in ("OFF", "NOPE"):
        assert (await client.get(f"/public/colleges/{code}")).status_code == 404
    assert (await client.get("/public/colleges/OFF/logo")).status_code == 404


async def test_find_your_college(client, factory, sessionmaker):
    await _setup(factory, sessionmaker)
    names = lambda r: [c["name"] for c in r.json()]  # noqa: E731
    assert (await client.get("/public/colleges", params={"q": "an"})).json() == []  # under 3 letters
    assert names(await client.get("/public/colleges", params={"q": "ANNA"})) == ["Anna Bharathi College"]
    assert names(await client.get("/public/colleges", params={"q": "coimbat"})) == ["Anna Bharathi College"]
    assert names(await client.get("/public/colleges", params={"q": " chen "})) == ["Xavier Institute of Technology"]
    assert names(await client.get("/public/colleges", params={"q": "xyz"})) == ["Xavier Institute of Technology"]
    assert (await client.get("/public/colleges", params={"q": "OFF"})).json() == []  # disabled
    # Wildcards are literal.
    assert (await client.get("/public/colleges", params={"q": "%%%"})).json() == []
    card = (await client.get("/public/colleges", params={"q": "anna"})).json()[0]
    assert set(card) == {"code", "name", "city", "has_logo", "default_language", "enabled_languages"}


async def test_search_is_rate_limited(client, factory, sessionmaker):
    await _setup(factory, sessionmaker)
    codes = [(await client.get("/public/colleges", params={"q": "anna"})).status_code for _ in range(61)]
    assert codes[:60] == [200] * 60 and codes[60] == 429

"""Database file storage (STORAGE_BACKEND=db) for deployments without object storage."""
from __future__ import annotations

from sqlalchemy import func, select

from app.config import get_settings
from app.models import Document, StoredFile
from app.storage import DB_FULL_MSG, DbStorage, StorageError, get_storage, set_storage
from tests.test_ai_generic_generation import _login, _setup
from tests.test_syllabus import PDF, _upload


async def test_deployed_server_with_db_storage_keeps_uploads_in_the_database(
    client, factory, sessionmaker, monkeypatch
):
    inst, _, course_id = await _setup(factory, sessionmaker, "DBS")
    s = get_settings()
    monkeypatch.setattr(s, "environment", "staging")
    monkeypatch.setattr(s, "storage_backend", "db")
    set_storage(None)
    try:
        assert get_storage().name == "db"
        # The settings-built backend uses the app's sessions; point it at the test DB.
        set_storage(DbStorage(sessionmaker, max_bytes=s.db_storage_max_mb * 1024 * 1024))
        h = await _login(client, "dbs_fac@example.com")
        r = await _upload(client, inst.id, course_id, h)
        assert r.status_code == 201, r.text
        doc_id = r.json()["id"]
        async with sessionmaker() as ses:
            key = (await ses.get(Document, doc_id)).storage_key
            row = await ses.get(StoredFile, key)
            assert row is not None and bytes(row.content) == PDF
            assert row.size_bytes == len(PDF) and row.content_type == "application/pdf"
            assert key.startswith(f"{inst.id}/")

        # A redeploy: a fresh backend over the same database still serves the file.
        set_storage(DbStorage(sessionmaker))
        base = f"/institutions/{inst.id}/courses/{course_id}/syllabus/{doc_id}"
        d = await client.get(f"{base}/download", headers=h)
        assert d.status_code == 200 and d.content == PDF

        assert (await client.delete(base, headers=h)).status_code == 204
        async with sessionmaker() as ses:
            assert await ses.scalar(select(func.count()).select_from(StoredFile)) == 0
    finally:
        set_storage(None)


async def test_db_storage_refuses_uploads_past_its_cap(client, factory, sessionmaker):
    inst, _, course_id = await _setup(factory, sessionmaker, "DBF")
    set_storage(DbStorage(sessionmaker, max_bytes=len(PDF) + 10))
    try:
        h = await _login(client, "dbf_fac@example.com")
        assert (await _upload(client, inst.id, course_id, h)).status_code == 201
        r = await _upload(client, inst.id, course_id, h, data=b"Unit 1 Another file\n" * 5,
                          name="notes.txt", title="Notes")
        assert r.status_code == 503
        assert DB_FULL_MSG in r.json()["detail"]
        async with sessionmaker() as ses:
            assert await ses.scalar(select(func.count()).select_from(Document)) == 1
            assert await ses.scalar(select(func.count()).select_from(StoredFile)) == 1
    finally:
        set_storage(None)


async def test_db_storage_missing_key_and_delete_are_safe(sessionmaker):
    store = DbStorage(sessionmaker)
    try:
        await store.get("1/nope")
    except StorageError as exc:
        assert str(exc) == "File is missing from storage"
    else:
        raise AssertionError("expected StorageError")
    await store.delete("1/nope")  # no error for a key that is already gone
    await store.put("1/abc", b"hello", "text/plain")
    assert await store.get("1/abc") == b"hello"

"""US-135: the AI provider reads the scanned pages of a course's file."""
from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone

import pytest
from PIL import Image, ImageDraw
from sqlalchemy import select, update

from app.ai import scans
from app.ai.base import ProviderAuthError, ProviderError
from app.ai.claude import _content as claude_content
from app.ai.chat import _content as chat_content
from app.ai.mock import MockProvider
from app.config import get_settings
from app.models import AiModelPrice, AiMonthlySpend, AuditEvent, Document, DocumentSection, GenerationJob, Institution
from app.services import ai_budget_service, generation_queue, scan_service, syllabus_service
from tests.test_ai_generic_generation import _login, _setup
from tests.test_syllabus import PDF, _chapter, _upload, make_pdf, storage_root  # noqa: F401


def scan(*pages: str) -> bytes:
    """A PDF of pictures. "" is an empty sheet."""
    sheets = []
    for text in pages:
        sheet = Image.new("RGB", (600, 800), "white")
        if text:
            ImageDraw.Draw(sheet).text((50, 50), text, fill="black")
        sheets.append(sheet)
    out = io.BytesIO()
    sheets[0].save(out, "PDF", save_all=True, append_images=sheets[1:])
    return out.getvalue()


class Reader(MockProvider):
    """Answers in the order of the pages; an exception is raised."""

    def __init__(self, *replies):
        self.replies, self.asked = list(replies), []

    async def ask_json(self, client, **request):
        self.asked.append(request)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        reply = reply if isinstance(reply, dict) else {"status": "read", "text": reply}
        return reply, {"prompt_tokens": 1000, "completion_tokens": 100}


@pytest.fixture
def ai(monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_retry_max", 0)
    monkeypatch.setattr("app.services.ai_job_service.AT_ONCE", 1)  # pages in order

    def use(*replies, billable=False):
        reader = Reader(*replies)
        reader.billable = billable
        monkeypatch.setattr(generation_queue, "get_provider", lambda: reader)
        return reader

    return use


@pytest.fixture
async def env(client, factory, sessionmaker, storage_root):  # noqa: F811
    inst, _, course_id = await _setup(factory, sessionmaker, "SCN")
    signed_in = await _login(client, "scn_fac@example.com")

    class Env:
        college = inst
        course = course_id
        base = f"/institutions/{inst.id}/courses/{course_id}/syllabus"
        h = signed_in

        async def chapter(self, data, no=1):
            r = await _chapter(client, self.base, self.h, no, data)
            assert r.status_code == 201, r.text
            return r.json()

        async def docs(self):
            return (await client.get(self.base, headers=self.h)).json()["documents"]

        async def read(self, doc, rights=True):
            return await client.post(f"{self.base}/{doc['id']}/scan", headers=self.h, json={"rights_confirmed": rights})

    return Env()


async def test_a_scanned_chapter_is_read_when_it_is_uploaded(client, env, ai, sessionmaker):
    reader = ai("Semaphores and  mutex locks", "Page two \\(a^2\\)")
    doc = await env.chapter(scan("one", "two", ""))
    assert (doc["text_status"], doc["sections"], doc["scan_error"]) == ("reading", [], None)
    [now] = await env.docs()
    assert (now["text_status"], now["unread_pages"], now["scan_error"]) == ("ready", [], None)
    assert [(s["label"], s["preview"]) for s in now["sections"]] == [
        ("Page 1", "Semaphores and mutex locks"), ("Page 2", "Page two \\(a^2\\)")]
    # One picture per page, the empty sheet is not sent, and nothing about people goes along.
    assert len(reader.asked) == 2
    for request in reader.asked:
        [picture] = request["images"]
        image = Image.open(io.BytesIO(picture))
        assert (image.format, image.mode, max(image.size)) == ("JPEG", "L", scan_service.LONG_SIDE)
        assert request["user"] == "Copy the text of this page." and request["system"] == scans.SYSTEM
    async with sessionmaker() as s:
        job = await s.scalar(select(GenerationJob))
        assert (job.kind, job.status, job.requested_count, job.course_id) == ("scan", "completed", 3, env.course)
        event = await s.scalar(select(AuditEvent).where(AuditEvent.event_type == "syllabus.pages_sent_to_ai"))
        assert event.detail == {"course_id": env.course, "pages": 3, "provider": "mock"}
    # The AI can now make questions from it.
    ai()
    r = await client.post(f"/institutions/{env.college.id}/ai/generate", headers=env.h, json={
        "question_type": "single_mcq", "count": 1, "course_id": env.course, "document_id": doc["id"]})
    assert r.status_code == 202, r.text
    assert (await env.read(doc)).status_code == 409  # nothing left


async def test_pages_that_could_not_be_read_are_named_and_read_again(client, env, ai):
    ai("First", {"status": "unreadable", "text": ""}, ProviderError("The demo AI server error"), "a [?] b [?] c")
    doc = await env.chapter(scan("1", "2", "3", "4"))
    [now] = await env.docs()
    assert (now["text_status"], now["unread_pages"]) == ("ready", [2, 3, 4])
    assert now["scan_error"] == "The demo AI server error"
    first = now["sections"][0]["id"]
    assert (await env.read(doc, rights=False)).status_code == 422
    reader = ai({"status": "blank", "text": ""}, "Third", {"status": "unreadable", "text": ""})
    r = await env.read(doc)
    assert r.status_code == 202 and r.json() == {"id": doc["id"], "text_status": "reading", "pages": 3}
    [now] = await env.docs()
    assert len(reader.asked) == 3 and now["unread_pages"] == [4]
    assert now["scan_error"] == scan_service.UNREADABLE_MSG
    assert [(s["label"], s["position"]) for s in now["sections"]] == [("Page 1", 1), ("Page 3", 2)]
    assert now["sections"][0]["id"] == first


async def test_a_wrong_model_stops_at_once_and_says_what_to_do(env, ai):
    reader = ai(ProviderAuthError("NVIDIA request was rejected (HTTP 400)"), "never asked")
    await env.chapter(scan("1", "2"))
    [now] = await env.docs()
    assert len(reader.asked) == 1 and (now["text_status"], now["unread_pages"]) == ("no_text", [1, 2])
    assert "must be able to see pictures" in now["scan_error"]


async def test_the_cost_is_held_and_charged(client, env, ai, sessionmaker):
    ai(billable=True)
    doc = await env.chapter(scan("1"))
    assert doc["text_status"] == "no_text" and doc["scan_error"] == ai_budget_service.MODEL_NOT_PRICED
    async with sessionmaker() as s:
        s.add(AiModelPrice(provider="mock", model="mock-1", input_inr_per_million=1000, output_inr_per_million=10000))
        await s.execute(update(Institution).values(ai_monthly_budget_inr=10))
        await s.commit()
    r = await env.read(doc)  # 5 + 40 rupees held
    assert r.status_code == 403 and "budget for this month is used up" in r.json()["detail"]
    async with sessionmaker() as s:
        await s.execute(update(Institution).values(ai_monthly_budget_inr=100))
        await s.commit()
    reader = ai("Text", billable=True)
    assert (await env.read(doc)).status_code == 202
    assert len(reader.asked) == 1
    async with sessionmaker() as s:
        month = await s.scalar(select(AiMonthlySpend))
        assert (float(month.spent_inr), float(month.reserved_inr)) == (2.0, 0.0)


async def test_who_may_and_which_files(client, factory, env, ai, sessionmaker, monkeypatch):
    # Another file of the course is read only when somebody asks, with the confirmation.
    reader = ai("Notes")
    r = await _upload(client, env.college.id, env.course, env.h, scan("1"))
    assert r.json()["text_status"] == "no_text" and r.json()["unread_pages"] == [1] and not reader.asked
    doc = r.json()
    await _setup(factory, sessionmaker, "SCX")
    other = await _login(client, "scx_fac@example.com")
    url = f"{env.base}/{doc['id']}/scan"
    assert (await client.post(url, headers=other, json={"rights_confirmed": True})).status_code == 403
    assert (await client.post(f"{env.base}/999/scan", headers=env.h,
                              json={"rights_confirmed": True})).status_code == 404
    monkeypatch.setattr(scan_service, "MAX_PAGES", 0)
    r = await env.read(doc)
    assert r.status_code == 422 and "chapter by chapter" in r.json()["detail"]
    monkeypatch.setattr(scan_service, "MAX_PAGES", 60)
    # A file stored before US-135 has no list of its pages.
    async with sessionmaker() as s:
        await s.execute(update(Document).values(scan_pages=None))
        await s.commit()
    assert (await env.docs())[0]["unread_pages"] == [1]
    assert (await env.read(doc)).status_code == 202
    assert (await env.docs())[0]["text_status"] == "ready"
    # A text PDF needs no reading.
    text = await env.chapter(PDF)
    assert text["text_status"] == "ready" and text["unread_pages"] == []


async def test_reading_twice_a_restart_and_a_new_file_meanwhile(client, env, ai, sessionmaker, monkeypatch):
    ai("Old text")
    later = []

    async def keep(maker, provider, document_id, job_id):
        later.append((maker, provider, document_id, job_id))

    read = scan_service.read
    monkeypatch.setattr(scan_service, "read", keep)
    doc = await env.chapter(scan("1"))
    assert (await env.docs())[0]["text_status"] == "reading"
    assert (await env.read(doc)).status_code == 409
    # A new file while the old one is read: the old text never gets into it.
    r = await client.put(f"{env.base}/{doc['id']}/file", headers=env.h, data={"rights_confirmed": "true"},
                         files={"file": ("new.pdf", PDF, "application/pdf")})
    assert r.status_code == 200 and r.json()["text_status"] == "ready"
    await read(*later[0])
    assert "Old text" not in [s["preview"] for s in (await env.docs())[0]["sections"]]
    # The server stops while reading: the scheduler ends the job and it can be started again.
    second = await env.chapter(scan("2"), no=2)
    async with sessionmaker() as s:
        await s.execute(update(GenerationJob).values(created_at=datetime.now(timezone.utc) - timedelta(minutes=16)))
        await s.commit()
    assert await ai_budget_service.release_stale_reservations(sessionmaker) == 1
    await read(*later[1])  # too late: nothing is stored
    now = (await env.docs())[1]
    assert (now["text_status"], now["unread_pages"]) == ("no_text", [1]) and "did not finish" in now["scan_error"]
    monkeypatch.setattr(scan_service, "read", read)
    ai("Second")
    assert (await env.read(second)).status_code == 202
    assert (await env.docs())[1]["text_status"] == "ready"


async def test_deleted_while_it_is_read(client, env, ai, sessionmaker, monkeypatch):
    ai("Text")
    later = []

    async def keep(*args):
        later.append(args)

    read = scan_service.read
    monkeypatch.setattr(scan_service, "read", keep)
    doc = await env.chapter(scan("1"))
    assert (await client.delete(f"{env.base}/{doc['id']}", headers=env.h)).status_code == 204
    await read(*later[0])
    async with sessionmaker() as s:
        assert (await s.scalar(select(GenerationJob))).status == "failed"
        assert await s.scalar(select(DocumentSection)) is None


def test_which_pages_are_scans():
    from pypdf import PdfReader, PdfWriter

    long = "A long page about semaphores. " * 5
    out = PdfWriter()
    for data in (make_pdf([long, "", "Short page"]), scan("a")):
        for page in PdfReader(io.BytesIO(data)).pages:
            out.add_page(page)
    def add_marked(writer):
        page = writer.add_page(PdfReader(io.BytesIO(scan("b"))).pages[0])
        page.merge_page(PdfReader(io.BytesIO(make_pdf(["Scanned by ExampleScanner"]))).pages[0])

    add_marked(out)
    file = io.BytesIO()
    out.write(file)
    sections, count, pages = syllabus_service.sections_from_pdf(file.getvalue())
    assert count == 5 and pages == [4, 5]  # an empty page and a short one are no scans
    assert [s["label"] for s in sections] == ["Page 1", "Page 3", "Page 5"]
    only = PdfWriter()
    add_marked(only)
    file = io.BytesIO()
    only.write(file)
    assert syllabus_service.sections_from_pdf(file.getvalue()) == ([], 1, [1])


@pytest.mark.parametrize("reply, text", [
    ({"status": "read", "text": "Two words"}, "Two words"), ({"status": "blank", "text": "x"}, ""),
    ({"status": "unreadable", "text": "x"}, None), ({"status": "read", "text": " "}, None),
    ({"status": "read", "text": "one [?] three"}, None),
])
def test_what_the_ai_says_about_a_page(reply, text):
    assert scans.parse(reply) == text


def test_answers_of_another_shape_are_errors():
    for reply in ({}, {"status": "read"}, {"status": "ok", "text": "x"}):
        with pytest.raises(ProviderError):
            scans.parse(reply)


async def test_the_model_for_scans(client, factory, sessionmaker, storage_root, monkeypatch):  # noqa: F811
    from app.services import ai_key_service

    inst, _, course_id = await _setup(factory, sessionmaker, "SCM")
    admin, fac = await _login(client, "scm_admin@example.com"), await _login(client, "scm_fac@example.com")
    monkeypatch.setattr(get_settings(), "ai_keys_secret", "k" * 40)
    used = []

    class Own(MockProvider):
        async def ask_json(self, client, **request):
            used.append(("read", self.model))
            return {"status": "read", "text": "Text"}, {}

        async def check(self, image=None):
            used.append((image is not None, self.model))

    def build(name, key, model):
        own = Own()
        own.model = model
        return own

    monkeypatch.setattr(ai_key_service, "build_provider", build)
    url, body = f"/institutions/{inst.id}/ai/keys/claude", {"model": "text-model", "in_use": True}
    r = await client.put(url, headers=admin, json={
        **body, "api_key": "sk-example-only-000000", "scan_model": "seeing-model"})
    assert r.status_code == 200 and r.json()["scan_model"] == "seeing-model"
    assert (await client.post(f"{url}/test", headers=admin)).json()["ok"] is True
    assert used == [(False, "text-model"), (True, "seeing-model")]
    base = f"/institutions/{inst.id}/courses/{course_id}/syllabus"
    assert (await _chapter(client, base, fac, 1, scan("1"))).json()["text_status"] == "reading"
    assert used[-1] == ("read", "seeing-model")
    # Clients that do not know the field keep it; "" means the same model.
    r = await client.put(url, headers=admin, json=body)
    assert r.json()["scan_model"] == "seeing-model" and r.json()["test_ok"] is True
    r = await client.put(url, headers=admin, json={**body, "scan_model": ""})
    assert r.json()["scan_model"] is None and r.json()["test_ok"] is None
    assert (await client.put(url, headers=admin, json={**body, "scan_model": "no spaces"})).status_code == 422
    root = await client.get("/admin/ai/keys", headers=admin)
    assert root.status_code == 403


def test_pictures_in_the_request_of_each_provider():
    assert chat_content("Hi", ()) == claude_content("Hi", ()) == "Hi"
    assert chat_content("Hi", [b"abc"]) == [
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,YWJj"}}, {"type": "text", "text": "Hi"}]
    assert claude_content("Hi", [b"abc"])[0]["source"] == {"type": "base64", "media_type": "image/jpeg", "data": "YWJj"}

"""US-43: syllabus uploads in object storage, and AI generation grounded in them."""
from __future__ import annotations

import io
import json
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.services import generation_queue
from app.ai import nvidia
from app.ai.base import GenerationResult
from app.ai.mock import MockProvider
from app.config import get_settings
from app.models import AiModelPrice, Document, GenerationJob, QuestionVersion, RoleName
from app.services import outcome_service, question_service, syllabus_service
from app.storage import LocalStorage, S3Storage, set_storage
from tests.test_ai_generic_generation import _login, _setup
from tests.test_ai_nvidia import _reply, nim  # noqa: F401  (fixture)

UNIT3 = "Unit 3 Process Synchronisation. Semaphores, mutex locks, monitors and the dining philosophers problem."


def make_pdf(pages: list[str]) -> bytes:
    """A minimal text PDF (one Helvetica line per page) built by hand."""
    objs: list[bytes] = []
    kids = " ".join(f"{3 + 2 * i} 0 R" for i in range(len(pages)))
    objs.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objs.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode())
    font_id = 3 + 2 * len(pages)
    for i, text in enumerate(pages):
        content_id = 4 + 2 * i
        objs.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {content_id} 0 R "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> >>".encode()
        )
        safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream = f"BT /F1 10 Tf 40 700 Td ({safe}) Tj ET".encode()
        objs.append(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for n, body in enumerate(objs, 1):
        offsets.append(out.tell())
        out.write(f"{n} 0 obj\n".encode() + body + b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        out.write(f"{off:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return out.getvalue()


PDF = make_pdf([
    "Unit 1 Introduction to operating systems and system calls.",
    "Unit 2 Processes, threads and CPU scheduling algorithms.",
    UNIT3,
])


async def _upload(client, inst_id, course_id, h, data=PDF, name="cs301-syllabus.pdf", title="CS301 syllabus"):
    return await client.post(
        f"/institutions/{inst_id}/courses/{course_id}/syllabus",
        files={"file": (name, data, "application/octet-stream")},
        data={"title": title} if title else None,
        headers=h,
    )


@pytest.fixture
def storage_root(tmp_path):
    root = tmp_path / "objects"
    set_storage(LocalStorage(str(root)))
    yield root
    set_storage(None)


async def test_pdf_upload_extracts_pages_and_survives_a_restart(client, factory, sessionmaker, storage_root):
    inst, _, course_id = await _setup(factory, sessionmaker, "SYL")
    h = await _login(client, "syl_fac@example.com")
    r = await _upload(client, inst.id, course_id, h)
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["text_status"] == "ready" and doc["page_count"] == 3
    assert [s["label"] for s in doc["sections"]] == ["Page 1", "Page 2", "Page 3"]
    assert "dining philosophers" in doc["sections"][2]["preview"]
    assert doc["content_type"] == "application/pdf"
    async with sessionmaker() as s:
        row = await s.get(Document, doc["id"])
        assert row.storage_path is None and row.storage_key.startswith(f"{inst.id}/")
        key = row.storage_key
    assert (storage_root / key).read_bytes() == PDF  # stored under a generated key, not the file name

    # A redeploy: a fresh storage client over the same bucket still serves the file.
    set_storage(LocalStorage(str(storage_root)))
    d = await client.get(f"/institutions/{inst.id}/courses/{course_id}/syllabus/{doc['id']}/download", headers=h)
    assert d.status_code == 200 and d.content == PDF
    assert d.headers["content-type"] == "application/pdf"

    listing = await client.get(f"/institutions/{inst.id}/courses/{course_id}/syllabus", headers=h)
    body = listing.json()
    assert body["can_manage"] is True and body["max_chars"] == get_settings().ai_source_max_chars
    assert [d["id"] for d in body["documents"]] == [doc["id"]]
    sec = doc["sections"][2]
    full = await client.get(
        f"/institutions/{inst.id}/courses/{course_id}/syllabus/{doc['id']}/sections/{sec['id']}", headers=h)
    assert UNIT3 in full.json()["text"]


async def test_text_file_is_split_by_unit_headings(client, factory, sessionmaker, storage_root):
    inst, _, course_id = await _setup(factory, sessionmaker, "SYT")
    text = ("Course objectives\nLearn how an OS works.\n\nUNIT I Introduction\nSystem calls.\n\n"
            "Unit 2: Processes\nThreads and scheduling.\n\n## Unit 3 Synchronisation\nSemaphores.\n")
    r = await _upload(client, inst.id, course_id, await _login(client, "syt_fac@example.com"),
                      data=text.encode(), name="units.md", title=None)
    assert r.status_code == 201, r.text
    labels = [s["label"] for s in r.json()["sections"]]
    assert labels == ["Introduction", "UNIT I Introduction", "Unit 2: Processes", "Unit 3 Synchronisation"]
    assert r.json()["title"] == "units.md"
    assert r.json()["content_type"] == "text/markdown"


def test_long_sections_and_plain_text_are_split_into_parts():
    para = ("word " * 300).strip()
    secs = syllabus_service.sections_from_text("\n\n".join([para] * 10))
    assert [s["label"] for s in secs] == ["Part 1", "Part 2", "Part 3", "Part 4"]  # 3 paragraphs each
    assert all(len(s["text"]) <= syllabus_service.SECTION_SPLIT_CHARS for s in secs)
    secs = syllabus_service.sections_from_text("Unit 4 Memory\n\n" + "\n\n".join([para] * 6))
    assert [s["label"] for s in secs] == ["Unit 4 Memory (1/2)", "Unit 4 Memory (2/2)"]


@pytest.mark.parametrize("data,name,msg", [
    (b"PK\x03\x04 a word file", "notes.docx", syllabus_service.TYPE_MSG),
    (b"not really a pdf", "fake.pdf", syllabus_service.UNREADABLE_PDF_MSG),
    (b"%PDF-1.4 garbage", "broken.pdf", syllabus_service.UNREADABLE_PDF_MSG),
    (b"\xff\xfe\x00b\x00a\x00d", "utf16.txt", syllabus_service.TYPE_MSG),
    (b"", "empty.txt", syllabus_service.EMPTY_MSG),
])
async def test_bad_files_are_refused(client, factory, sessionmaker, storage_root, data, name, msg):
    inst, _, course_id = await _setup(factory, sessionmaker, "SYB")
    r = await _upload(client, inst.id, course_id, await _login(client, "syb_fac@example.com"), data=data, name=name)
    assert r.status_code == 400 and r.json()["detail"] == msg
    assert not list(storage_root.rglob("*")) or all(p.is_dir() for p in storage_root.rglob("*"))


async def test_size_limit_duplicates_and_who_may_upload(client, factory, sessionmaker, storage_root, monkeypatch):
    inst, _, course_id = await _setup(factory, sessionmaker, "SYP")
    fac = await _login(client, "syp_fac@example.com")
    assert (await _upload(client, inst.id, course_id, fac)).status_code == 201
    dup = await _upload(client, inst.id, course_id, fac, title="again")
    assert dup.status_code == 409 and dup.json()["detail"] == syllabus_service.DUPLICATE_MSG
    other = await _upload(client, inst.id, course_id, await _login(client, "syp_other@example.com"),
                          data=b"Unit 1 x", name="u.txt")
    assert other.status_code == 403  # faculty who do not teach the course
    admin = await _upload(client, inst.id, course_id, await _login(client, "syp_admin@example.com"),
                          data=b"Unit 1 x", name="u.txt")
    assert admin.status_code == 201
    await factory.user(email="syp_stu@example.com", role=RoleName.student, institution=inst)
    stu = await _upload(client, inst.id, course_id, await _login(client, "syp_stu@example.com"),
                        data=b"Unit 9 y", name="v.txt")
    assert stu.status_code == 403
    monkeypatch.setattr(get_settings(), "upload_max_bytes", 1024)
    big = await _upload(client, inst.id, course_id, fac, data=b"a" * 2048, name="big.txt")
    assert big.status_code == 400 and big.json()["detail"] == "The file is larger than 0 MB"


async def test_deployed_server_without_object_storage_refuses_uploads(client, factory, sessionmaker, monkeypatch):
    inst, _, course_id = await _setup(factory, sessionmaker, "SYS")
    s = get_settings()
    set_storage(None)
    monkeypatch.setattr(s, "environment", "staging")
    monkeypatch.setattr(s, "storage_backend", "local")
    monkeypatch.setattr(s, "storage_allow_local", False)
    try:
        r = await _upload(client, inst.id, course_id, await _login(client, "sys_fac@example.com"))
    finally:
        set_storage(None)
    assert r.status_code == 503
    assert "File storage is not set up" in r.json()["detail"]
    async with sessionmaker() as ses:
        assert (await ses.scalars(select(Document))).all() == []


def test_s3_storage_sends_private_objects_under_the_prefix():
    from botocore.stub import Stubber
    from botocore.response import StreamingBody

    st = S3Storage(bucket="mm-files", prefix="staging/", endpoint_url="https://r2.example.invalid",
                   region="auto", access_key_id="AKIDEXAMPLE", secret_access_key="secret")
    stub = Stubber(st._client)
    stub.add_response("put_object", {}, {"Bucket": "mm-files", "Key": "staging/5/abc", "Body": b"hello",
                                         "ContentType": "application/pdf"})
    stub.add_response("get_object", {"Body": StreamingBody(io.BytesIO(b"hello"), 5)},
                      {"Bucket": "mm-files", "Key": "staging/5/abc"})
    stub.add_client_error("get_object", service_error_code="NoSuchKey", http_status_code=404)
    stub.add_response("delete_object", {}, {"Bucket": "mm-files", "Key": "staging/5/abc"})
    import asyncio

    async def run():
        from app.storage import StorageError

        await st.put("5/abc", b"hello", "application/pdf")
        assert await st.get("5/abc") == b"hello"
        with pytest.raises(StorageError, match="missing"):
            await st.get("5/gone")
        await st.delete("5/abc")

    with stub:
        asyncio.run(run())
        stub.assert_no_pending_responses()


# --- generation ----------------------------------------------------------------

async def _uploaded(client, factory, sessionmaker, code):
    inst, fac, course_id = await _setup(factory, sessionmaker, code)
    h = await _login(client, f"{code.lower()}_fac@example.com")
    r = await _upload(client, inst.id, course_id, h)
    assert r.status_code == 201, r.text
    return inst, course_id, h, r.json()


class Recording(MockProvider):
    def __init__(self, source=None):
        self.specs = []
        self.source = source

    async def generate(self, spec):
        self.specs.append(spec)
        result = await super().generate(spec)
        if self.source is not None:
            for c in result.candidates:
                c["source"] = self.source
        return result


async def test_generate_from_chosen_sections_tags_each_question(client, factory, sessionmaker, storage_root, monkeypatch):
    inst, course_id, h, doc = await _uploaded(client, factory, sessionmaker, "SYG")
    rec = Recording()
    monkeypatch.setattr(generation_queue, "get_provider", lambda: rec)
    secs = doc["sections"]
    r = await client.post(f"/institutions/{inst.id}/ai/generate", headers=h, json={
        "question_type": "single_mcq", "count": 4, "document_id": doc["id"],
        "section_ids": [secs[1]["id"], secs[2]["id"]]})
    assert r.status_code == 202, r.text
    job = r.json()
    assert job["stored_count"] == 4
    assert job["breakdown"]["by_source"] == {"Page 2": 2, "Page 3": 2}
    sent = rec.specs[0].sources
    assert [s["code"] for s in sent] == ["S1", "S2"] and [s["label"] for s in sent] == ["Page 2", "Page 3"]
    assert sent[1]["text"] == UNIT3
    async with sessionmaker() as s:
        versions = (await s.scalars(select(QuestionVersion).where(QuestionVersion.generation_job_id == job["id"]))).all()
        jobrow = await s.get(GenerationJob, job["id"])
    assert {v.source_document_id for v in versions} == {doc["id"]}
    assert sorted(v.source_section for v in versions) == ["Page 2", "Page 2", "Page 3", "Page 3"]
    assert {v.course_id for v in versions} == {course_id}  # the syllabus's course
    assert jobrow.params["sections"] == ["Page 2", "Page 3"] and jobrow.params["document_id"] == doc["id"]
    assert "text" not in json.dumps(jobrow.params["sections"])
    staff = question_service.serialize(versions[0], [], include_keys=True)
    student = question_service.serialize(versions[0], [], include_keys=False)
    assert staff["source_section"] in ("Page 2", "Page 3") and staff["source_document_id"] == doc["id"]
    assert student["source_section"] is None and student["source_document_id"] is None


async def test_too_long_document_asks_for_sections_and_sends_nothing(client, factory, sessionmaker, storage_root, monkeypatch):
    inst, course_id, h, doc = await _uploaded(client, factory, sessionmaker, "SYL2")
    rec = Recording()
    monkeypatch.setattr(generation_queue, "get_provider", lambda: rec)
    monkeypatch.setattr(get_settings(), "ai_source_max_chars", 120)
    total = doc["total_chars"]
    url = f"/institutions/{inst.id}/ai/generate"
    r = await client.post(url, headers=h, json={"question_type": "single_mcq", "count": 2, "document_id": doc["id"]})
    assert r.status_code == 422
    assert r.json()["detail"] == syllabus_service.too_long_msg(total, 120)
    assert "Choose pages or sections" in r.json()["detail"]
    assert rec.specs == []
    async with sessionmaker() as s:
        assert (await s.scalars(select(GenerationJob))).all() == []
    one = await client.post(url, headers=h, json={"question_type": "single_mcq", "count": 2,
                                                  "document_id": doc["id"], "section_ids": [doc["sections"][2]["id"]]})
    assert one.status_code == 202, one.text
    assert len(rec.specs) == 1


async def test_sources_must_belong_to_the_course_and_college(client, factory, sessionmaker, storage_root, monkeypatch):
    inst, course_id, h, doc = await _uploaded(client, factory, sessionmaker, "SYC")
    inst2, course2, h2, doc2 = await _uploaded(client, factory, sessionmaker, "SYD")
    url = f"/institutions/{inst.id}/ai/generate"
    base = {"question_type": "single_mcq", "count": 1}
    r = await client.post(url, headers=h, json={**base, "document_id": doc2["id"]})
    assert r.status_code == 422 and r.json()["detail"] == syllabus_service.NOT_FOUND_MSG
    r = await client.post(url, headers=h, json={**base, "document_id": doc["id"], "section_ids": [doc2["sections"][0]["id"]]})
    assert r.status_code == 422 and r.json()["detail"] == syllabus_service.SECTIONS_MSG
    # a course of the college that the syllabus is not for
    async with sessionmaker() as s:
        from app.models import Course
        c = Course(institution_id=inst.id, code="CS999", name="Other")
        s.add(c)
        await s.commit()
        other_course = c.id
    admin = await _login(client, "syc_admin@example.com")
    r = await client.post(url, headers=admin, json={**base, "document_id": doc["id"], "course_id": other_course})
    assert r.status_code == 422 and r.json()["detail"] == syllabus_service.WRONG_COURSE_MSG
    # faculty who do not teach the syllabus's course
    r = await client.post(url, headers=await _login(client, "syc_other@example.com"), json={**base, "document_id": doc["id"]})
    assert r.status_code == 422 and r.json()["detail"] == outcome_service.NOT_TAUGHT_MSG


async def test_candidates_without_a_valid_source_are_rejected(client, factory, sessionmaker, storage_root, monkeypatch):
    inst, course_id, h, doc = await _uploaded(client, factory, sessionmaker, "SYR")
    monkeypatch.setattr(generation_queue, "get_provider", lambda: Recording(source="S9"))
    r = await client.post(f"/institutions/{inst.id}/ai/generate", headers=h, json={
        "question_type": "single_mcq", "count": 3, "document_id": doc["id"]})
    assert r.status_code == 202
    assert r.json()["stored_count"] == 0 and r.json()["rejected_count"] == 3
    # With one section the source is implied; labels and bare numbers are understood.
    monkeypatch.setattr(generation_queue, "get_provider", lambda: Recording(source=None))
    r = await client.post(f"/institutions/{inst.id}/ai/generate", headers=h, json={
        "question_type": "true_false", "count": 2, "document_id": doc["id"], "section_ids": [doc["sections"][0]["id"]]})
    assert r.json()["stored_count"] == 2
    from app.services.generation_service import _tag_source
    srcs = [{"code": "S1", "label": "Page 2", "text": "a"}, {"code": "S2", "label": "Page 3", "text": "b"}]
    assert _tag_source({"source": "2"}, srcs)["_source"]["label"] == "Page 3"
    assert _tag_source({"source": "page 2"}, srcs)["_source"]["label"] == "Page 2"
    assert _tag_source({"source": "s 1"}, srcs)["_source"]["label"] == "Page 2"
    assert _tag_source({}, srcs) is None


async def test_global_generation_cannot_use_a_syllabus(client, factory, sessionmaker, storage_root):
    inst, course_id, h, doc = await _uploaded(client, factory, sessionmaker, "SYQ")
    await factory.user(email="syq_rev@example.com", role=RoleName.central_academic_reviewer)
    r = await client.post("/global/ai/generate", headers=await _login(client, "syq_rev@example.com"),
                          json={"question_type": "single_mcq", "count": 1, "document_id": doc["id"]})
    assert r.status_code == 422


async def test_prompt_has_only_syllabus_text_and_no_student_data(
        client, factory, sessionmaker, storage_root, monkeypatch, nim):  # noqa: F811
    state, calls = nim
    inst, course_id, h, doc = await _uploaded(client, factory, sessionmaker, "SYN")
    await factory.user(email="ann.student@example.com", role=RoleName.student, institution=inst,
                       register_number="21CS777", full_name="Ann Pupilname")
    async with sessionmaker() as s:
        s.add(AiModelPrice(provider="nvidia", model="test/model", input_inr_per_million=Decimal("1"),
                           output_inr_per_million=Decimal("1")))
        await s.commit()
    question = {"questions": [{"text": "Which tool solves the dining philosophers problem?", "source": "S1",
                               "options": [{"text": "Semaphores", "is_correct": True},
                                           {"text": "Paging", "is_correct": False}]}]}
    state["handler"] = lambda req, body: _reply(json.dumps(question))
    monkeypatch.setattr(generation_queue, "get_provider", lambda: nvidia.NvidiaNimProvider())
    r = await client.post(f"/institutions/{inst.id}/ai/generate", headers=h, json={
        "question_type": "single_mcq", "count": 1, "document_id": doc["id"],
        "section_ids": [doc["sections"][2]["id"]]})
    assert r.status_code == 202, r.text
    assert r.json()["stored_count"] == 1
    sent = json.dumps(calls)
    assert f"[S1] Page 3: <<<{UNIT3}>>>" in calls[0]["messages"][1]["content"]
    assert "Unit 1 Introduction" not in sent  # unchosen pages are not sent
    for private in ("Ann", "Pupilname", "21CS777", "ann.student", "syn_fac@example.com", "cs301-syllabus.pdf"):
        assert private not in sent


async def test_delete_keeps_questions_and_removes_the_file(client, factory, sessionmaker, storage_root, monkeypatch):
    inst, course_id, h, doc = await _uploaded(client, factory, sessionmaker, "SYX")
    monkeypatch.setattr(generation_queue, "get_provider", lambda: Recording())
    job = (await client.post(f"/institutions/{inst.id}/ai/generate", headers=h, json={
        "question_type": "single_mcq", "count": 2, "document_id": doc["id"]})).json()
    async with sessionmaker() as s:
        key = (await s.get(Document, doc["id"])).storage_key
    assert (storage_root / key).exists()
    other = await client.delete(f"/institutions/{inst.id}/courses/{course_id}/syllabus/{doc['id']}",
                                headers=await _login(client, "syx_other@example.com"))
    assert other.status_code == 403
    d = await client.delete(f"/institutions/{inst.id}/courses/{course_id}/syllabus/{doc['id']}", headers=h)
    assert d.status_code == 204
    assert not (storage_root / key).exists()
    async with sessionmaker() as s:
        versions = (await s.scalars(select(QuestionVersion).where(QuestionVersion.generation_job_id == job["id"]))).all()
    assert len(versions) == 2 and {v.source_document_id for v in versions} == {None}
    assert {v.source_section for v in versions} != {None}  # the label stays as history


async def test_other_college_cannot_read_a_syllabus(client, factory, sessionmaker, storage_root):
    inst, course_id, h, doc = await _uploaded(client, factory, sessionmaker, "SYO")
    inst2, course2, h2, _ = await _uploaded(client, factory, sessionmaker, "SYO2")
    r = await client.get(f"/institutions/{inst.id}/courses/{course_id}/syllabus/{doc['id']}/download", headers=h2)
    assert r.status_code == 403
    r = await client.get(f"/institutions/{inst2.id}/courses/{course2}/syllabus/{doc['id']}/download", headers=h2)
    assert r.status_code == 404


def test_syllabus_text_is_counted_in_the_budget_estimate():
    from app.ai.base import GenerationSpec
    from app.services.generation_service import source_tokens

    src = [{"code": "S1", "label": "Page 3", "text": "x" * 3994}]
    assert source_tokens([GenerationSpec(question_type="single_mcq", count=10, sources=src)]) == 1002 * 2
    assert source_tokens([GenerationSpec(question_type="single_mcq", count=10)]) == 0


# --- US-134: a textbook, chapter by chapter ---
async def _chapter(client, base, h, no, data=PDF, *, title=None, rights=True):
    return await client.post(base, headers=h, files={"file": (f"ch{no}.pdf", data, "application/pdf")}, data={
        "chapter_no": str(no), "rights_confirmed": str(rights).lower(), **({"title": title} if title else {})})


async def test_chapters_are_listed_in_order(client, factory, sessionmaker, storage_root):
    inst, _, course_id = await _setup(factory, sessionmaker, "CHP")
    h, base = await _login(client, "chp_fac@example.com"), f"/institutions/{inst.id}/courses/{course_id}/syllabus"
    r = await _chapter(client, base, h, 2, rights=False)
    assert r.status_code == 422 and "may use this book" in r.json()["detail"]
    for no in (0, 101):
        assert (await _chapter(client, base, h, no)).status_code == 422
    assert (await _upload(client, inst.id, course_id, h, make_pdf(["The syllabus"]))).status_code == 201
    scan = make_pdf(["", ""])  # pages without text, as a scan
    for no, data, title in ((10, make_pdf(["Ten"]), None), (2, scan, "Processes"), (1, make_pdf(["One"]), None)):
        r = await _chapter(client, base, h, no, data, title=title)
        assert r.status_code == 201, r.text
    r = await _chapter(client, base, h, 2, make_pdf(["Other"]))
    assert r.status_code == 409 and "already has chapter 2" in r.json()["detail"]
    docs = (await client.get(base, headers=h)).json()["documents"]
    assert [(d["chapter_no"], d["title"], d["text_status"]) for d in docs] == [
        (1, "Chapter 1", "ready"), (2, "Chapter 2: Processes", "no_text"), (10, "Chapter 10", "ready"),
        (None, "CS301 syllabus", "ready")]
    assert not any(d["readable_by_students"] or d["shared_with_students"] for d in docs)


async def test_a_new_scan_replaces_the_old_one_and_keeps_the_questions(client, factory, sessionmaker, storage_root):
    inst, _, course_id = await _setup(factory, sessionmaker, "CHR")
    h, base = await _login(client, "chr_fac@example.com"), f"/institutions/{inst.id}/courses/{course_id}/syllabus"
    doc = (await _chapter(client, base, h, 1)).json()
    other = (await _upload(client, inst.id, course_id, h, make_pdf(["The syllabus"]))).json()
    r = await client.post(f"/institutions/{inst.id}/ai/generate", headers=h, json={
        "question_type": "single_mcq", "count": 2, "course_id": course_id, "document_id": doc["id"],
        "section_ids": [doc["sections"][2]["id"]]})
    assert r.status_code == 202, r.text
    r = await client.put(f"{base}/{doc['id']}/reading", headers=h, json={"readable": True, "no_exam_questions": True})
    assert r.status_code == 200, r.text
    async with sessionmaker() as s:
        old = await s.get(Document, doc["id"])
        old_file = storage_root / old.storage_key
    assert old_file.exists()

    async def replace(document_id, data, rights="true", headers=h):
        return await client.put(f"{base}/{document_id}/file", headers=headers, data={"rights_confirmed": rights},
                                files={"file": ("new.pdf", data, "application/pdf")})

    new = make_pdf(["A clearer scan of semaphores"])
    assert (await replace(doc["id"], new, "false")).status_code == 422
    assert (await replace(other["id"], new)).status_code == 409  # not a chapter
    assert (await replace(doc["id"], PDF)).status_code == 409  # the same file
    assert (await replace(doc["id"], b"no pdf \x00")).status_code in (400, 422)
    assert old_file.exists()
    r = await replace(doc["id"], new)
    assert r.status_code == 200, r.text
    now = r.json()
    assert (now["id"], now["chapter_no"], now["filename"], now["questions"]) == (doc["id"], 1, "new.pdf", 2)
    assert now["readable_by_students"] is False and len(now["sections"]) == 1
    assert not old_file.exists()
    got = await client.get(f"{base}/{doc['id']}/download", headers=h)
    assert got.content == new
    async with sessionmaker() as s:
        assert set((await s.scalars(select(QuestionVersion.source_document_id))).all()) == {doc["id"]}
    foreign, _, _ = await _setup(factory, sessionmaker, "CHX")
    hx = await _login(client, "chx_fac@example.com")
    assert (await replace(doc["id"], PDF, headers=hx)).status_code == 403
    assert foreign.id != inst.id

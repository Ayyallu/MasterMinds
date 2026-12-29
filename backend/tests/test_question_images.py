"""US-12 (revised): images in questions and answer options."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from app.config import get_settings
from app.models import (
    ClassGroup,
    Enrollment,
    EnrollmentStatus,
    QuestionImage,
    QuestionStatus,
    QuestionVersion,
    RoleName,
)
from app.services import question_image_service as qis
from app.storage import set_storage

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 40
WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"\x00" * 40
SVG = b'<svg xmlns="http://www.w3.org/2000/svg"></svg>'


async def _headers(client, email, password="Password123!"):
    r = await client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def _upload(client, inst_id, h, data=PNG, ctype="image/png", name="circuit.png"):
    return await client.post(
        f"/institutions/{inst_id}/question-images",
        files={"file": (name, data, ctype)}, headers=h,
    )


def _mcq(text, image=None, option_images=None):
    body = {
        "type": "single_mcq",
        "text": text,
        "options": [
            {"text": "a", "is_correct": True},
            {"text": "b", "is_correct": False},
        ],
    }
    if image is not None:
        body["image"] = image
    for i, img in (option_images or {}).items():
        body["options"][i]["image"] = img
    return body


@pytest.fixture
async def env(client, factory, sessionmaker):
    a = await factory.institution("IMGA")
    b = await factory.institution("IMGB")
    await factory.user(email="ia_admin@example.com", role=RoleName.institution_admin, institution=a)
    await factory.user(email="ia_fac@example.com", role=RoleName.teacher, institution=a)
    stu = await factory.user(email="ia_stu@example.com", role=RoleName.student, institution=a)
    other = await factory.user(email="ia_stu2@example.com", role=RoleName.student, institution=a)
    await factory.user(email="ib_admin@example.com", role=RoleName.institution_admin, institution=b)
    async with sessionmaker() as s:
        cg = ClassGroup(institution_id=a.id, name="C1", kind="class")
        s.add(cg)
        await s.flush()
        s.add(Enrollment(institution_id=a.id, student_user_id=stu.id,
                         class_group_id=cg.id, status=EnrollmentStatus.active.value))
        cg2 = ClassGroup(institution_id=a.id, name="C2", kind="class")
        s.add(cg2)
        await s.flush()
        s.add(Enrollment(institution_id=a.id, student_user_id=other.id,
                         class_group_id=cg2.id, status=EnrollmentStatus.active.value))
        await s.commit()
        cg_id = cg.id
    h = {
        "admin": await _headers(client, "ia_admin@example.com"),
        "fac": await _headers(client, "ia_fac@example.com"),
        "stu": await _headers(client, "ia_stu@example.com"),
        "stu2": await _headers(client, "ia_stu2@example.com"),
        "b_admin": await _headers(client, "ib_admin@example.com"),
    }
    return a, b, cg_id, h


async def _approve(sessionmaker, version_id):
    async with sessionmaker() as s:
        v = await s.get(QuestionVersion, version_id)
        v.status = QuestionStatus.approved.value
        await s.commit()


async def _exam(client, inst_id, cg_id, admin, count):
    created = await client.post(
        f"/institutions/{inst_id}/exams",
        json={"title": "Diagrams", "class_group_id": cg_id, "duration_minutes": 60,
              "attempt_limit": 1, "distribution": [{"type": "single_mcq", "count": count}]},
        headers=admin,
    )
    assert created.status_code == 201, created.text
    eid = created.json()["id"]
    for step in ("submit", "approve"):
        r = await client.post(f"/institutions/{inst_id}/exams/{eid}/{step}", headers=admin)
        assert r.status_code == 200, r.text
    r = await client.post(
        f"/institutions/{inst_id}/exams/{eid}/schedule",
        json={"start_at": "2020-01-01T00:00:00Z", "end_at": "2035-01-01T00:00:00Z"},
        headers=admin,
    )
    assert r.status_code == 200, r.text
    return eid


async def test_upload_checks_type_bytes_size_and_role(client, env, monkeypatch):
    a, _, _, h = env
    for data, ctype in ((PNG, "image/png"), (JPEG, "image/jpeg"), (WEBP, "image/webp"),
                        (PNG, "application/octet-stream")):
        r = await _upload(client, a.id, h["fac"], data, ctype)
        assert r.status_code == 201, r.text
        assert r.json()["url"] == f"/question-images/{r.json()['id']}"
    assert r.json()["content_type"] == "image/png"
    bad = [
        (SVG, "image/svg+xml"),            # SVG is refused
        (SVG, "image/png"),                # content does not match the type
        (JPEG, "image/png"),               # another image type than declared
        (b"", "image/png"),                # empty
        (b"GIF89a" + b"\x00" * 10, "image/gif"),
        (PNG + b"\x00" * qis.MAX_BYTES, "image/png"),  # over 2 MB
    ]
    for data, ctype in bad:
        r = await _upload(client, a.id, h["fac"], data, ctype)
        assert r.status_code == 400, (ctype, r.text)
        assert r.json()["detail"] == "Use a PNG, JPEG or WebP image up to 2 MB"
    # Students and other colleges cannot upload here.
    assert (await _upload(client, a.id, h["stu"])).status_code == 403
    assert (await _upload(client, a.id, h["b_admin"])).status_code == 403


async def test_upload_refused_without_lasting_storage(client, env, sessionmaker, monkeypatch):
    a, _, _, h = env
    s = get_settings()
    set_storage(None)
    monkeypatch.setattr(s, "environment", "staging")
    monkeypatch.setattr(s, "storage_backend", "local")
    monkeypatch.setattr(s, "storage_allow_local", False)
    try:
        r = await _upload(client, a.id, h["fac"])
    finally:
        set_storage(None)
    assert r.status_code == 503
    assert "File storage is not set up" in r.json()["detail"]
    async with sessionmaker() as ses:
        assert (await ses.scalars(select(QuestionImage))).all() == []


async def test_alt_text_required_and_image_of_this_college_only(client, env):
    a, b, _, h = env
    img = (await _upload(client, a.id, h["fac"])).json()["id"]
    for alt in ("", "   ", "x" * 301):
        r = await client.post(f"/institutions/{a.id}/questions",
                              json=_mcq("Q", {"id": img, "alt": alt}), headers=h["fac"])
        assert r.status_code == 422 and r.json()["detail"] == "Describe the image for screen-reader users"
        r = await client.post(f"/institutions/{a.id}/questions",
                              json=_mcq("Q", option_images={1: {"id": img, "alt": alt}}), headers=h["fac"])
        assert r.status_code == 422 and r.json()["detail"] == "Describe the image for screen-reader users"
    # College B cannot attach college A's image.
    r = await client.post(f"/institutions/{b.id}/questions",
                          json=_mcq("Q", {"id": img, "alt": "A circuit"}), headers=h["b_admin"])
    assert r.status_code == 404
    ok = await client.post(f"/institutions/{a.id}/questions",
                           json=_mcq("Q", {"id": img, "alt": " A  circuit "},
                                     {0: {"id": img, "alt": "x" * 300}}), headers=h["fac"])
    assert ok.status_code == 201, ok.text


async def test_versions_keep_replace_and_remove_images(client, env):
    a, _, _, h = env
    first = (await _upload(client, a.id, h["fac"])).json()["id"]
    second = (await _upload(client, a.id, h["fac"], JPEG, "image/jpeg")).json()["id"]
    opt_img = (await _upload(client, a.id, h["fac"], WEBP, "image/webp")).json()["id"]
    created = await client.post(
        f"/institutions/{a.id}/questions",
        json=_mcq("Which bulb lights?", {"id": first, "alt": "Circuit with two bulbs"},
                  {1: {"id": opt_img, "alt": "Bulb B"}}),
        headers=h["fac"],
    )
    qid = created.json()["question_id"]
    base = f"/institutions/{a.id}/questions/{qid}/versions"
    # A client that does not know images keeps them (question and same-text option).
    r = await client.post(base, json=_mcq("Which bulb lights first?"), headers=h["fac"])
    assert r.status_code == 201
    # Replace the question image; remove the option image.
    body = _mcq("Which bulb lights first?", {"id": second, "alt": "New circuit"},
                {1: None})
    assert (await client.post(base, json=body, headers=h["fac"])).status_code == 201
    # Remove the question image.
    body = _mcq("Which bulb lights first?")
    body["image"] = None
    assert (await client.post(base, json=body, headers=h["fac"])).status_code == 201

    versions = (await client.get(base, headers=h["fac"])).json()
    imgs = [(v["image"] and v["image"]["id"], v["options"][1]["image"] and v["options"][1]["image"]["id"])
            for v in versions]
    assert imgs == [(first, opt_img), (first, opt_img), (second, None), (None, None)]
    assert versions[0]["image"] == {"id": first, "url": f"/question-images/{first}",
                                    "alt": "Circuit with two bulbs"}
    assert versions[0]["options"][0]["image"] is None


async def test_student_sees_images_of_own_attempt_and_frozen_exam_keeps_them(client, env, sessionmaker):
    a, b, cg_id, h = env
    q_img = (await _upload(client, a.id, h["fac"])).json()["id"]
    o_img = (await _upload(client, a.id, h["fac"], JPEG, "image/jpeg")).json()["id"]
    unused = (await _upload(client, a.id, h["fac"], WEBP, "image/webp")).json()["id"]
    created = await client.post(
        f"/institutions/{a.id}/questions",
        json=_mcq("Read the graph", {"id": q_img, "alt": "Velocity-time graph"},
                  {0: {"id": o_img, "alt": "Option graph"}}),
        headers=h["fac"],
    )
    qid, v1 = created.json()["question_id"], created.json()["version_id"]
    await _approve(sessionmaker, v1)
    eid = await _exam(client, a.id, cg_id, h["admin"], 1)

    # Before the student starts, the image is staff-only.
    url = f"/question-images/{q_img}"
    assert (await client.get(url, headers=h["stu"])).status_code == 404
    staff = await client.get(url, headers=h["fac"])
    assert staff.status_code == 200 and staff.content == PNG
    assert staff.headers["content-type"] == "image/png"
    assert staff.headers["x-content-type-options"] == "nosniff"

    # Faculty replaces the image: version 2 is approved later, the exam keeps v1.
    new_img = (await _upload(client, a.id, h["fac"], WEBP, "image/webp")).json()["id"]
    v2 = await client.post(
        f"/institutions/{a.id}/questions/{qid}/versions",
        json=_mcq("Read the graph", {"id": new_img, "alt": "Newer graph"}), headers=h["fac"],
    )
    await _approve(sessionmaker, v2.json()["version_id"])

    start = await client.post(f"/exams/{eid}/attempts/start", headers=h["stu"])
    assert start.status_code == 200, start.text
    [q] = start.json()["questions"]
    assert q["question_version_id"] == v1
    assert q["image"] == {"id": q_img, "url": url, "alt": "Velocity-time graph"}
    by_text = {o["text"]: o for o in q["options"]}
    assert by_text["a"]["image"]["alt"] == "Option graph"
    assert set(by_text["b"]) == {"id", "text"}  # nothing new without an image
    assert "is_correct" not in start.text

    got = await client.get(url, headers=h["stu"])
    assert got.status_code == 200 and got.content == PNG
    assert (await client.get(f"/question-images/{o_img}", headers=h["stu"])).status_code == 200
    # Not in the attempt: refused; another student, another college: refused.
    assert (await client.get(f"/question-images/{new_img}", headers=h["stu"])).status_code == 404
    assert (await client.get(f"/question-images/{unused}", headers=h["stu"])).status_code == 404
    assert (await client.get(url, headers=h["stu2"])).status_code == 404
    assert (await client.get(url, headers=h["b_admin"])).status_code == 404
    assert (await client.get("/question-images/999999", headers=h["fac"])).status_code == 404

    # After submit the image is hidden until the result is released.
    aid = start.json()["id"]
    await client.post(f"/attempts/{aid}/submit", headers=h["stu"])
    assert (await client.get(url, headers=h["stu"])).status_code == 404
    await client.post(f"/institutions/{a.id}/exams/{eid}/score", headers=h["admin"])
    await client.post(f"/institutions/{a.id}/exams/{eid}/close", headers=h["admin"])
    pub = await client.post(f"/institutions/{a.id}/exams/{eid}/publish-results", headers=h["admin"])
    assert pub.status_code == 200, pub.text
    result = await client.get(f"/attempts/{aid}/result", headers=h["stu"])
    assert result.status_code == 200
    [rq] = result.json()["questions"]
    assert rq["image"]["url"] == url and rq["image"]["alt"] == "Velocity-time graph"
    assert {o["text"]: o.get("image") for o in rq["options"]}["a"]["id"] == o_img
    assert (await client.get(url, headers=h["stu"])).status_code == 200

    # Staff preview of the frozen exam still shows the version 1 image.
    prev = await client.get(f"/institutions/{a.id}/exams/{eid}/preview", headers=h["admin"])
    assert prev.status_code == 200, prev.text
    assert prev.json()[0]["image"]["id"] == q_img


async def test_question_with_image_is_not_shared_to_global_library(client, factory, sessionmaker):
    from tests.test_library_reuse import _generate_and_approve

    a = await factory.institution("IMGL")
    await factory.user(email="il_admin@example.com", role=RoleName.institution_admin, institution=a)
    await factory.user(email="il_fac@example.com", role=RoleName.teacher, institution=a)
    admin = await _headers(client, "il_admin@example.com")
    fac = await _headers(client, "il_fac@example.com")
    ids = await _generate_and_approve(client, a.id, fac, admin)
    img = (await _upload(client, a.id, fac)).json()["id"]
    async with sessionmaker() as s:
        v = await s.get(QuestionVersion, ids[0])
        v.image_id, v.image_alt = img, "A diagram"
        await s.commit()
    r = await client.post(f"/institutions/{a.id}/versions/{ids[0]}/share-global", headers=admin)
    assert r.status_code == 409
    assert r.json()["detail"] == qis.SHARE_MSG
    # Without images sharing still works.
    ok = await client.post(f"/institutions/{a.id}/versions/{ids[1]}/share-global", headers=admin)
    assert ok.status_code == 201, ok.text



async def test_essay_question_image_with_model_answer_kept_from_students(client, env, sessionmaker):
    """US-11 + US-12: a written question carries its own image; staff see the
    image and the model answer, students only the image (never the model
    answer) and only through their own attempt."""
    a, _, cg_id, h = env
    img = (await _upload(client, a.id, h["fac"])).json()["id"]
    url = f"/question-images/{img}"
    model = "Mention the load line and both bulbs."
    created = await client.post(
        f"/institutions/{a.id}/questions",
        json={"type": "essay", "text": "Explain the circuit", "marks": 5,
              "model_answer": model, "image": {"id": img, "alt": "Circuit diagram"}},
        headers=h["fac"],
    )
    assert created.status_code == 201, created.text
    qid, vid = created.json()["question_id"], created.json()["version_id"]
    base = f"/institutions/{a.id}/questions/{qid}/versions"
    # A new version without the image key keeps the image (older app builds).
    again = await client.post(base, json={"type": "essay", "text": "Explain the circuit",
                                          "marks": 5, "model_answer": model}, headers=h["fac"])
    assert again.status_code == 201, again.text
    for v in (await client.get(base, headers=h["fac"])).json():
        assert v["image"] == {"id": img, "url": url, "alt": "Circuit diagram"}
        assert v["model_answer"] == model and v["options"] == []

    await _approve(sessionmaker, vid)
    r = await client.post(
        f"/institutions/{a.id}/exams",
        json={"title": "Written", "class_group_id": cg_id, "duration_minutes": 60,
              "attempt_limit": 1, "distribution": [{"type": "essay", "count": 1}]},
        headers=h["admin"],
    )
    assert r.status_code == 201, r.text
    eid = r.json()["id"]
    for step in ("submit", "approve"):
        assert (await client.post(f"/institutions/{a.id}/exams/{eid}/{step}",
                                  headers=h["admin"])).status_code == 200
    r = await client.post(f"/institutions/{a.id}/exams/{eid}/schedule",
                          json={"start_at": "2020-01-01T00:00:00Z", "end_at": "2035-01-01T00:00:00Z"},
                          headers=h["admin"])
    assert r.status_code == 200, r.text

    assert (await client.get(url, headers=h["stu"])).status_code == 404
    start = await client.post(f"/exams/{eid}/attempts/start", headers=h["stu"])
    assert start.status_code == 200, start.text
    [q] = start.json()["questions"]
    assert q["type"] == "essay" and q["options"] == []
    assert q["image"] == {"id": img, "url": url, "alt": "Circuit diagram"}
    assert "model_answer" not in q and model not in start.text
    assert (await client.get(url, headers=h["stu"])).status_code == 200
    assert (await client.get(url, headers=h["stu2"])).status_code == 404
    aid = start.json()["id"]
    r = await client.put(f"/attempts/{aid}/answers/{vid}", json={"text": "Bulb A lights"},
                         headers=h["stu"])
    assert r.status_code == 200, r.text
    await client.post(f"/attempts/{aid}/submit", headers=h["stu"])
    assert (await client.get(url, headers=h["stu"])).status_code == 404
    await client.post(f"/institutions/{a.id}/exams/{eid}/score", headers=h["admin"])

    # The marking screen shows staff the image with the model answer.
    marking = await client.get(f"/institutions/{a.id}/exams/{eid}/marking", headers=h["admin"])
    assert marking.status_code == 200, marking.text
    [mq] = marking.json()["questions"]
    assert mq["image"] == {"id": img, "url": url, "alt": "Circuit diagram"}
    assert mq["model_answer"] == model
    r = await client.put(f"/institutions/{a.id}/attempts/{aid}/marks/{vid}",
                         json={"marks": 4, "comment": "Good"}, headers=h["admin"])
    assert r.status_code == 200, r.text
    await client.post(f"/institutions/{a.id}/exams/{eid}/close", headers=h["admin"])
    pub = await client.post(f"/institutions/{a.id}/exams/{eid}/publish-results", headers=h["admin"])
    assert pub.status_code == 200, pub.text

    result = await client.get(f"/attempts/{aid}/result", headers=h["stu"])
    assert result.status_code == 200, result.text
    [rq] = result.json()["questions"]
    assert rq["image"] == {"id": img, "url": url, "alt": "Circuit diagram"}
    assert rq["your_answer"] == "Bulb A lights" and rq["comment"] == "Good"
    assert "model_answer" not in rq and model not in result.text
    assert (await client.get(url, headers=h["stu"])).status_code == 200
    assert (await client.get(url, headers=h["stu2"])).status_code == 404

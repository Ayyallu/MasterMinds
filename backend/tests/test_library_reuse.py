"""Cross-institution question reuse via the global library.

College A generates with AI -> approves -> opts in to share; the Central
Academic Reviewer approves; College B finds the same-subject questions before
generating, adopts them and only generates the shortfall.
"""
from __future__ import annotations

import pytest
from sqlalchemy import select

from app.models import ClassGroup, Question, QuestionVersion, RoleName

GEN = {
    "question_type": "single_mcq",
    "count": 3,
    "difficulty": "easy",
    "subject": "Physics",
    "grade": "Grade 10",
    "topics": ["Kinematics"],
}


async def _headers(client, email, password="Password123!"):
    r = await client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
async def env(client, factory):
    a = await factory.institution("COLA")
    b = await factory.institution("COLB")
    await factory.user(email="a-admin@example.com", role=RoleName.institution_admin, institution=a)
    await factory.user(email="a-teacher@example.com", role=RoleName.teacher, institution=a)
    await factory.user(email="b-admin@example.com", role=RoleName.institution_admin, institution=b)
    await factory.user(email="b-teacher@example.com", role=RoleName.teacher, institution=b)
    await factory.user(email="central@example.com", role=RoleName.central_academic_reviewer)
    h = {
        "a_admin": await _headers(client, "a-admin@example.com"),
        "a_teacher": await _headers(client, "a-teacher@example.com"),
        "b_admin": await _headers(client, "b-admin@example.com"),
        "b_teacher": await _headers(client, "b-teacher@example.com"),
        "central": await _headers(client, "central@example.com"),
    }
    return a, b, h


async def _generate_and_approve(client, inst_id, teacher, admin, gen=GEN):
    r = await client.post(f"/institutions/{inst_id}/ai/generate", json=gen, headers=teacher)
    assert r.status_code == 201 and r.json()["stored_count"] == gen["count"], r.text
    found = await client.post(
        f"/institutions/{inst_id}/questions/search",
        json={"status": "in_review"},
        headers=teacher,
    )
    ids = [q["version_id"] for q in found.json()]
    for vid in ids:
        ok = await client.post(
            f"/institutions/{inst_id}/versions/{vid}/review?approve=true", headers=admin
        )
        assert ok.status_code == 200, ok.text
    return ids


async def _share_and_central_approve(client, inst_id, version_ids, admin, central):
    out = []
    for vid in version_ids:
        s = await client.post(
            f"/institutions/{inst_id}/versions/{vid}/share-global", headers=admin
        )
        assert s.status_code == 201, s.text
        assert s.json()["status"] == "in_review"
        gid = s.json()["global_version_id"]
        r = await client.post(
            f"/global/questions/versions/{gid}/review?approve=true", headers=central
        )
        assert r.status_code == 200, r.text
        out.append(gid)
    return out


def _match_body(count=5, **extra):
    body = {
        "subject": "physics",  # case-insensitive match
        "question_type": "single_mcq",
        "grade": "grade 10",
        "topics": ["kinematics"],
        "count": count,
    }
    body.update(extra)
    return body


async def test_ai_questions_are_tagged_with_subject(client, env):
    a, _, h = env
    await _generate_and_approve(client, a.id, h["a_teacher"], h["a_admin"])
    rows = await client.post(
        f"/institutions/{a.id}/questions/search",
        json={"subject": "PHYSICS", "topic": "kinematics"},
        headers=h["a_teacher"],
    )
    assert len(rows.json()) == 3
    q = rows.json()[0]
    assert q["subject"] == "physics"
    assert q["grade"] == "grade 10"
    assert q["topics"] == ["kinematics"]
    assert q["ai_generated"] is True


async def test_end_to_end_share_review_match_adopt(client, env, sessionmaker):
    a, b, h = env
    a_ids = await _generate_and_approve(client, a.id, h["a_teacher"], h["a_admin"])

    # Shared but not yet centrally approved -> invisible to College B.
    s = await client.post(
        f"/institutions/{a.id}/versions/{a_ids[0]}/share-global", headers=h["a_admin"]
    )
    assert s.status_code == 201
    m = await client.post(
        f"/institutions/{b.id}/library/matches", json=_match_body(), headers=h["b_teacher"]
    )
    assert m.json()["available"] == 0 and m.json()["ai_needed"] == 5

    # Central reviewer approves; share the remaining two as well.
    await client.post(
        f"/global/questions/versions/{s.json()['global_version_id']}/review?approve=true",
        headers=h["central"],
    )
    await _share_and_central_approve(client, a.id, a_ids[1:], h["a_admin"], h["central"])

    # College B: library-first check finds 3 of the 5 it wants.
    m = await client.post(
        f"/institutions/{b.id}/library/matches", json=_match_body(5), headers=h["b_teacher"]
    )
    body = m.json()
    assert body["available"] == 3 and body["ai_needed"] == 2
    assert body["already_adopted"] == 0
    gids = [q["version_id"] for q in body["questions"]]

    ad = await client.post(
        f"/institutions/{b.id}/library/adopt",
        json={"version_ids": gids},
        headers=h["b_teacher"],
    )
    assert ad.status_code == 200 and ad.json() == {"adopted": 3, "already_adopted": 0}

    # Re-adopting is idempotent; adopted ones no longer show as available.
    again = await client.post(
        f"/institutions/{b.id}/library/adopt", json={"version_ids": gids}, headers=h["b_admin"]
    )
    assert again.json() == {"adopted": 0, "already_adopted": 3}
    m = await client.post(
        f"/institutions/{b.id}/library/matches", json=_match_body(5), headers=h["b_teacher"]
    )
    assert m.json()["available"] == 0 and m.json()["already_adopted"] == 3

    adopted = await client.get(f"/institutions/{b.id}/library/adopted", headers=h["b_teacher"])
    assert sorted(q["version_id"] for q in adopted.json()) == sorted(gids)

    b_stats = await client.get(f"/institutions/{b.id}/library/stats", headers=h["b_admin"])
    assert b_stats.json()["reused_from_library"] == 3
    a_stats = await client.get(f"/institutions/{a.id}/library/stats", headers=h["a_admin"])
    assert a_stats.json()["shared_to_library"] == 3
    assert a_stats.json()["ai_generated"] == 3

    # College B generating the same spec now skips what it already adopted.
    gen = await client.post(f"/institutions/{b.id}/ai/generate", json=GEN, headers=h["b_teacher"])
    assert gen.json()["duplicate_count"] == 3 and gen.json()["stored_count"] == 0


async def test_global_copy_is_anonymous_and_detached(client, env, sessionmaker):
    a, b, h = env
    a_ids = await _generate_and_approve(client, a.id, h["a_teacher"], h["a_admin"])
    [gid] = await _share_and_central_approve(
        client, a.id, a_ids[:1], h["a_admin"], h["central"]
    )
    async with sessionmaker() as s:
        gv = await s.get(QuestionVersion, gid)
        gq = await s.get(Question, gv.question_id)
        assert gq.is_global and gq.institution_id is None
        assert gq.created_by_user_id is None
        assert gv.created_by_user_id is None and gv.generation_job_id is None
        assert gv.course_id is None and gv.topic_id is None and gv.grade_level_id is None
        # The private original is untouched and still belongs to College A.
        orig = await s.get(QuestionVersion, a_ids[0])
        oq = await s.get(Question, orig.question_id)
        assert oq.institution_id == a.id and not oq.is_global

    # What College B sees carries no institution identity.
    res = await client.post(
        "/global/library/search", json={"subject": "physics"}, headers=h["b_teacher"]
    )
    [row] = res.json()
    assert row["version_id"] == gid
    assert not {"institution_id", "created_by_user_id", "source"} & set(row)

    # College A's private bank is still not reachable by College B.
    leak = await client.post(
        f"/institutions/{a.id}/questions/search", json={}, headers=h["b_admin"]
    )
    assert leak.status_code == 403


async def test_share_guards(client, env):
    a, b, h = env
    a_ids = await _generate_and_approve(client, a.id, h["a_teacher"], h["a_admin"])
    url = f"/institutions/{a.id}/versions/{a_ids[0]}/share-global"

    # Only the Institution Admin may contribute; never another institution.
    assert (await client.post(url, headers=h["a_teacher"])).status_code == 403
    assert (await client.post(url, headers=h["b_admin"])).status_code == 403
    assert (
        await client.post(
            f"/institutions/{b.id}/versions/{a_ids[0]}/share-global", headers=h["b_admin"]
        )
    ).status_code == 404

    # Second share of the same version is refused.
    assert (await client.post(url, headers=h["a_admin"])).status_code == 201
    assert (await client.post(url, headers=h["a_admin"])).status_code == 409

    # Manually-authored questions are never shared.
    manual = await client.post(
        f"/institutions/{a.id}/questions",
        json={
            "type": "true_false",
            "text": "Manual statement",
            "subject": "Physics",
            "options": [
                {"text": "True", "is_correct": True},
                {"text": "False", "is_correct": False},
            ],
        },
        headers=h["a_admin"],
    )
    assert manual.status_code == 201, manual.text
    mv = manual.json()["version_id"]
    await client.post(f"/institutions/{a.id}/versions/{mv}/submit", headers=h["a_admin"])
    await client.post(f"/institutions/{a.id}/versions/{mv}/review?approve=true", headers=h["a_admin"])
    r = await client.post(f"/institutions/{a.id}/versions/{mv}/share-global", headers=h["a_admin"])
    assert r.status_code == 400 and "AI-generated" in r.text


async def test_share_requires_approval_and_subject(client, env):
    a, _, h = env
    gen = {**GEN, "subject": None, "topics": ["Optics"], "count": 2}
    r = await client.post(f"/institutions/{a.id}/ai/generate", json=gen, headers=h["a_teacher"])
    assert r.status_code == 201
    found = await client.post(
        f"/institutions/{a.id}/questions/search", json={"status": "in_review"}, headers=h["a_admin"]
    )
    v1, v2 = [q["version_id"] for q in found.json()]

    # In review (not approved) -> refused.
    r = await client.post(f"/institutions/{a.id}/versions/{v1}/share-global", headers=h["a_admin"])
    assert r.status_code == 400 and "approved" in r.text

    await client.post(f"/institutions/{a.id}/versions/{v1}/review?approve=true", headers=h["a_admin"])
    # No subject on the question and none supplied -> refused.
    r = await client.post(f"/institutions/{a.id}/versions/{v1}/share-global", headers=h["a_admin"])
    assert r.status_code == 400 and "subject" in r.text
    # Subject supplied at share time -> accepted and normalized.
    r = await client.post(
        f"/institutions/{a.id}/versions/{v1}/share-global",
        json={"subject": "  Physics ", "topics": ["Optics"]},
        headers=h["a_admin"],
    )
    assert r.status_code == 201, r.text
    lib = await client.post(
        "/global/library/search", json={"status": "in_review"}, headers=h["central"]
    )
    assert lib.json()[0]["subject"] == "physics"
    assert lib.json()[0]["topics"] == ["optics"]


async def test_identical_question_not_duplicated_in_library(client, env):
    a, b, h = env
    a_ids = await _generate_and_approve(client, a.id, h["a_teacher"], h["a_admin"])
    # College B independently generated the same (deterministic mock) text.
    b_ids = await _generate_and_approve(client, b.id, h["b_teacher"], h["b_admin"])
    await _share_and_central_approve(client, a.id, a_ids[:1], h["a_admin"], h["central"])
    r = await client.post(
        f"/institutions/{b.id}/versions/{b_ids[0]}/share-global", headers=h["b_admin"]
    )
    assert r.status_code == 409 and "identical" in r.text


async def test_matches_respect_subject_grade_topic_type(client, env):
    a, b, h = env
    a_ids = await _generate_and_approve(client, a.id, h["a_teacher"], h["a_admin"])
    await _share_and_central_approve(client, a.id, a_ids, h["a_admin"], h["central"])
    url = f"/institutions/{b.id}/library/matches"

    async def avail(**kw):
        r = await client.post(url, json=_match_body(**kw), headers=h["b_teacher"])
        assert r.status_code == 200, r.text
        return r.json()["available"]

    assert await avail() == 3
    assert await avail(subject="Chemistry") == 0
    assert await avail(grade="Grade 12") == 0
    assert await avail(topics=["Optics"]) == 0
    assert await avail(topics=["Optics", "Kinematics"]) == 3  # any topic matches
    assert await avail(topics=[]) == 3
    assert await avail(question_type="true_false") == 0
    assert await avail(difficulty="hard") == 0

    # Questions College B already holds itself are not offered again.
    await _generate_and_approve(client, b.id, h["b_teacher"], h["b_admin"])
    assert await avail() == 0


async def test_adopt_guards_and_roles(client, env, factory, sessionmaker):
    a, b, h = env
    a_ids = await _generate_and_approve(client, a.id, h["a_teacher"], h["a_admin"])
    url = f"/institutions/{b.id}/library/adopt"

    # Another institution's PRIVATE question cannot be adopted.
    r = await client.post(url, json={"version_ids": [a_ids[0]]}, headers=h["b_admin"])
    assert r.status_code == 400

    # A global question still in review cannot be adopted.
    s = await client.post(
        f"/institutions/{a.id}/versions/{a_ids[0]}/share-global", headers=h["a_admin"]
    )
    gid = s.json()["global_version_id"]
    r = await client.post(url, json={"version_ids": [gid]}, headers=h["b_admin"])
    assert r.status_code == 400

    # Topic mapping must be one of College B's own topics.
    await client.post(f"/global/questions/versions/{gid}/review?approve=true", headers=h["central"])
    a_topic = await client.post(f"/institutions/{a.id}/topics", json={"name": "Kin"}, headers=h["a_admin"])
    r = await client.post(
        url, json={"version_ids": [gid], "topic_id": a_topic.json()["id"]}, headers=h["b_admin"]
    )
    assert r.status_code == 404

    # Students have no access to library endpoints.
    await factory.user(full_name="S", role=RoleName.student, institution=b, register_number="B-S1")
    st = await client.post(
        "/auth/login",
        json={"institution_code": "COLB", "register_number": "B-S1", "password": "Password123!"},
    )
    sh = {"Authorization": f"Bearer {st.json()['access_token']}"}
    assert (await client.post(url, json={"version_ids": [gid]}, headers=sh)).status_code == 403
    assert (
        await client.post(f"/institutions/{b.id}/library/matches", json=_match_body(), headers=sh)
    ).status_code == 403

    # College A staff cannot adopt on College B's behalf.
    r = await client.post(url, json={"version_ids": [gid]}, headers=h["a_admin"])
    assert r.status_code == 403

    # Unadopt of something never adopted -> 404.
    r = await client.delete(f"/institutions/{b.id}/library/adopted/{gid}", headers=h["b_admin"])
    assert r.status_code == 404


async def _class_group(sessionmaker, inst_id, name="C1"):
    async with sessionmaker() as s:
        cg = ClassGroup(institution_id=inst_id, name=name, kind="class")
        s.add(cg)
        await s.commit()
        return cg.id


async def _exam(client, inst_id, cg_id, headers, rule, count):
    created = await client.post(
        f"/institutions/{inst_id}/exams",
        json={
            "title": "Unit test",
            "class_group_id": cg_id,
            "duration_minutes": 30,
            "distribution": [{**rule, "count": count}],
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    eid = created.json()["id"]
    await client.post(f"/institutions/{inst_id}/exams/{eid}/submit", headers=headers)
    return eid


async def test_adopted_questions_fill_exam_pool_with_topic_mapping(client, env, sessionmaker):
    a, b, h = env
    a_ids = await _generate_and_approve(client, a.id, h["a_teacher"], h["a_admin"])
    gids = await _share_and_central_approve(client, a.id, a_ids, h["a_admin"], h["central"])

    topic = await client.post(f"/institutions/{b.id}/topics", json={"name": "Motion"}, headers=h["b_admin"])
    topic_id = topic.json()["id"]
    cg = await _class_group(sessionmaker, b.id)

    # Before adoption, a topic rule finds nothing.
    eid = await _exam(client, b.id, cg, h["b_admin"], {"type": "single_mcq", "topic_id": topic_id}, 2)
    r = await client.post(f"/institutions/{b.id}/exams/{eid}/approve", headers=h["b_admin"])
    assert r.status_code == 400

    # Adopt two, mapped onto College B's own "Motion" topic.
    await client.post(
        f"/institutions/{b.id}/library/adopt",
        json={"version_ids": gids[:2], "topic_id": topic_id},
        headers=h["b_teacher"],
    )
    r = await client.post(f"/institutions/{b.id}/exams/{eid}/approve", headers=h["b_admin"])
    assert r.status_code == 200 and r.json()["num_questions"] == 2, r.text

    # Unadopting removes it from FUTURE pools only.
    d = await client.delete(f"/institutions/{b.id}/library/adopted/{gids[0]}", headers=h["b_admin"])
    assert d.status_code == 204
    eid2 = await _exam(client, b.id, cg, h["b_admin"], {"type": "single_mcq"}, 2)
    r = await client.post(f"/institutions/{b.id}/exams/{eid2}/approve", headers=h["b_admin"])
    assert r.status_code == 400  # only one adopted question left
    still = await client.get(f"/institutions/{b.id}/exams/{eid}", headers=h["b_admin"])
    assert still.json()["num_questions"] == 2


async def test_share_blocked_while_question_is_in_active_exam(client, env, sessionmaker):
    a, _, h = env
    a_ids = await _generate_and_approve(client, a.id, h["a_teacher"], h["a_admin"])
    cg = await _class_group(sessionmaker, a.id)
    eid = await _exam(client, a.id, cg, h["a_admin"], {"type": "single_mcq"}, 3)
    r = await client.post(f"/institutions/{a.id}/exams/{eid}/approve", headers=h["a_admin"])
    assert r.status_code == 200, r.text
    r = await client.post(
        f"/institutions/{a.id}/versions/{a_ids[0]}/share-global", headers=h["a_admin"]
    )
    assert r.status_code == 409 and "exam" in r.text

    async with sessionmaker() as s:
        globals_ = (await s.execute(select(Question).where(Question.is_global.is_(True)))).all()
        assert globals_ == []

"""US-41: a mix of question types and a difficulty split in one request."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from app.services import generation_queue
from app.ai.base import GenerationResult, GenerationSpec, ProviderError, QuestionProvider
from app.ai.mock import MockProvider
from app.models import GenerationJob, QuestionVersion, RoleName
from app.services.generation_mix import allocate, describe, difficulty_totals
from tests.test_ai_budget_limits import MeteredProvider, _college

MIX = {"mix": [{"question_type": "single_mcq", "count": 10}, {"question_type": "numerical", "count": 5}],
       "difficulty_split": {"easy": 40, "medium": 40, "hard": 20}}


async def _login(client, email: str) -> dict:
    r = await client.post("/auth/login", json={"email": email, "password": "Password123!"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def _versions(sessionmaker, job_id: int) -> list[QuestionVersion]:
    async with sessionmaker() as s:
        return list((await s.scalars(select(QuestionVersion).where(QuestionVersion.generation_job_id == job_id))).all())


@pytest.mark.parametrize("parts,split", [
    ([("single_mcq", 10), ("numerical", 5)], {"easy": 40, "medium": 40, "hard": 20}),
    ([("single_mcq", 7), ("numerical", 3), ("true_false", 1)], {"easy": 33, "medium": 33, "hard": 34}),
    ([("multi_mcq", 1)], {"easy": 50, "medium": 0, "hard": 50}),
    ([("single_mcq", 13), ("true_false", 4)], {"easy": 0, "medium": 100, "hard": 0}),
])
def test_allocation_keeps_type_counts_and_the_split(parts, split):
    cells = allocate(parts, split, "medium")
    total = sum(n for _, n in parts)
    for qtype, n in parts:
        assert sum(c for t, _, c in cells if t == qtype) == n
    for d, pct in split.items():
        got = sum(c for _, dd, c in cells if dd == d)
        assert abs(got - total * pct / 100) <= 1
    assert sum(difficulty_totals(total, split).values()) == total


def test_describe():
    assert describe([("single_mcq", 10), ("numerical", 5)]) == "10 single-answer MCQ + 5 numerical (15 questions)"


async def test_mixed_request_matches_counts_and_split(client, factory, sessionmaker):
    inst, _ = await _college(factory, sessionmaker, "MIX", "100")
    h = await _login(client, "mix_fac@example.com")
    r = await client.post(f"/institutions/{inst.id}/ai/generate", headers=h,
                          json={**MIX, "subject": "Thermodynamics", "topics": ["Entropy"]})
    assert r.status_code == 202, r.text
    job = r.json()
    assert job["requested_count"] == 15 and job["stored_count"] == 15 and job["duplicate_count"] == 0
    assert {k: job["breakdown"][k] for k in ("by_type", "by_difficulty")} == {"by_type": {"single_mcq": 10, "numerical": 5},
                                "by_difficulty": {"easy": 6, "medium": 6, "hard": 3}}
    versions = await _versions(sessionmaker, job["id"])
    assert sorted(v.type for v in versions).count("single_mcq") == 10
    assert sorted(v.type for v in versions).count("numerical") == 5
    assert {d: [v.difficulty for v in versions].count(d) for d in ("easy", "medium", "hard")} == \
        {"easy": 6, "medium": 6, "hard": 3}
    async with sessionmaker() as s:
        row = await s.get(GenerationJob, job["id"])
    assert row.params["mix"] == MIX["mix"] and row.params["difficulty_split"] == MIX["difficulty_split"]


async def test_split_on_a_single_type_and_plain_requests_are_unchanged(client, factory, sessionmaker):
    inst, _ = await _college(factory, sessionmaker, "SPL", "100")
    h = await _login(client, "spl_fac@example.com")
    url = f"/institutions/{inst.id}/ai/generate"
    r = await client.post(url, headers=h, json={"question_type": "true_false", "count": 5,
                                                "difficulty_split": {"easy": 0, "medium": 60, "hard": 40}})
    assert r.json()["breakdown"]["by_difficulty"] == {"medium": 3, "hard": 2}
    r = await client.post(url, headers=h, json={"question_type": "single_mcq", "count": 3, "difficulty": "hard"})
    assert r.status_code == 202 and {k: r.json()["breakdown"][k] for k in ("by_type", "by_difficulty")} == {
        "by_type": {"single_mcq": 3}, "by_difficulty": {"hard": 3}}


async def test_request_validation(client, factory, sessionmaker):
    inst, _ = await _college(factory, sessionmaker, "VLD", "100")
    h = await _login(client, "vld_fac@example.com")
    url = f"/institutions/{inst.id}/ai/generate"
    cases = [
        ({}, "Choose a question type and how many questions"),
        ({"mix": [{"question_type": "numerical", "count": 2}, {"question_type": "numerical", "count": 1}]},
         "Each question type can appear once in the mix"),
        ({"mix": [{"question_type": "numerical", "count": 150}, {"question_type": "single_mcq", "count": 60}]},
         "A request can have up to 200 questions"),
        ({**MIX, "difficulty_split": {"easy": 50, "medium": 40, "hard": 20}}, "The difficulty split must add up to 100%"),
    ]
    for body, msg in cases:
        r = await client.post(url, headers=h, json=body)
        assert r.status_code == 422 and msg in r.text, (body, r.text)
    r = await client.post(url, headers=h, json={"mix": [{"question_type": "numerical", "count": 40},
                                                        {"question_type": "single_mcq", "count": 20}]})
    assert r.status_code == 400 and "Pool size must be between 1 and" in r.text  # pool cap covers the total


async def test_estimate_covers_the_whole_mix_and_refusal_names_it(client, factory, sessionmaker, monkeypatch):
    # Rs 30 a question is estimated with no history: 15 questions = Rs 450.
    inst, _ = await _college(factory, sessionmaker, "EST", "400")
    provider = MeteredProvider()
    monkeypatch.setattr(generation_queue, "get_provider", lambda: provider)
    h = await _login(client, "est_fac@example.com")
    url = f"/institutions/{inst.id}/ai/generate"
    r = await client.post(url, headers=h, json=MIX)
    assert r.status_code == 403
    assert r.json()["detail"] == ("Your college's AI budget for this month cannot cover this request "
                                  "(10 single-answer MCQ + 5 numerical (15 questions)). Ask your College Admin.")
    assert provider.calls == 0  # no part was generated
    # Each part alone (Rs 300 / Rs 150) would have fitted.
    r = await client.post(url, headers=h, json={"question_type": "single_mcq", "count": 10})
    assert r.status_code == 202


class FlakyNumerical(QuestionProvider):
    """Mock output, but numerical parts always fail."""

    name = "mock"
    model = "mock-1"
    billable = False

    async def generate(self, spec: GenerationSpec) -> GenerationResult:
        if spec.question_type == "numerical":
            raise ProviderError("provider down")
        return await MockProvider().generate(spec)


async def test_a_failed_part_keeps_the_others_and_says_what_is_missing(client, factory, sessionmaker, monkeypatch):
    inst, _ = await _college(factory, sessionmaker, "FLK", "100")
    monkeypatch.setattr(generation_queue, "get_provider", lambda: FlakyNumerical())
    monkeypatch.setattr(generation_queue.generation_service._settings, "ai_retry_max", 0)
    h = await _login(client, "flk_fac@example.com")
    r = await client.post(f"/institutions/{inst.id}/ai/generate", headers=h, json=MIX)
    job = r.json()
    assert job["status"] == "completed" and job["stored_count"] == 10
    assert job["error"].startswith("Some parts could not be generated: 2 numerical (easy)")

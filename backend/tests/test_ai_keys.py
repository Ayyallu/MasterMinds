"""US-59: AI provider keys saved in the portal, and a college's own key."""
from __future__ import annotations

import json
from decimal import Decimal

import httpx
import httpx2
import pytest
from sqlalchemy import select, update

from app import ai_key_crypto
from app.ai import batched, claude
from app.ai.base import (
    GenerationResult, GenerationSpec, ProviderAuthError, ProviderError, ProviderRefused, QuestionProvider,
)
from app.ai.factory import build_provider
from app.config import get_settings
from app.models import (
    AiModelPrice, AiMonthlySpend, AiProviderKey, AuditEvent, GenerationJob, Institution, RoleName,
)
from app.routers import ai as ai_router
from app.services import ai_key_service

PLATFORM_KEY = "sk-platform-0000000000-PLAT"
COLLEGE_KEY = "sk-college-1111111111-COLL"
PASSWORD = "Password123!"


@pytest.fixture(autouse=True)
def _secret(monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_keys_secret", "test-only-secret-" + "x" * 32)


class FakeProvider(QuestionProvider):
    """Stands in for a real provider and records what it was built with."""

    built: list["FakeProvider"] = []
    fail: Exception | None = None

    def __init__(self, name, key, model):
        self.name, self.key, self.model, self.calls = name, key, model, 0
        FakeProvider.built.append(self)

    async def generate(self, spec):
        self.calls += 1
        if FakeProvider.fail:
            raise FakeProvider.fail
        return GenerationResult(
            candidates=[{"type": "single_mcq", "text": f"{self.key[-4:]} question {i}?", "difficulty": "easy", "marks": 1,
                         "options": [{"text": "a", "is_correct": True}, {"text": "b", "is_correct": False}]}
                        for i in range(spec.count)],
            model=self.model, usage={"prompt_tokens": 100, "completion_tokens": 200})

    async def check(self):
        if FakeProvider.fail:
            raise FakeProvider.fail

    async def list_models(self):
        return ["m-2", "m-1", "m-2"]


@pytest.fixture
def fake(monkeypatch):
    FakeProvider.built, FakeProvider.fail = [], None
    monkeypatch.setattr(ai_key_service, "build_provider", FakeProvider)
    return FakeProvider


async def _login(client, email):
    r = await client.post("/auth/login", json={"email": email, "password": PASSWORD})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
async def world(client, factory):
    a, b = await factory.institution("KEYA"), await factory.institution("KEYB")
    await factory.user(email="root@example.com", is_super_admin=True)
    await factory.user(email="a_admin@example.com", role=RoleName.institution_admin, institution=a)
    await factory.user(email="a_fac@example.com", role=RoleName.teacher, institution=a)
    await factory.user(email="b_admin@example.com", role=RoleName.institution_admin, institution=b)
    await factory.user(email="stu@example.com", role=RoleName.student, institution=a)
    h = {n: await _login(client, f"{n}@example.com") for n in ("root", "a_admin", "a_fac", "b_admin", "stu")}
    return a, b, h


def _body(key=PLATFORM_KEY, model="m-1", in_use=True):
    return {"api_key": key, "model": model, "in_use": in_use}


async def _generate(client, inst, headers, count=2):
    return await client.post(f"/institutions/{inst.id}/ai/generate",
                             json={"question_type": "single_mcq", "count": count}, headers=headers)


# --- Storage ---


async def test_key_is_encrypted_and_never_returned(client, world, sessionmaker, fake):
    _, _, h = world
    r = await client.put("/admin/ai/keys/openai", json=_body(), headers=h["root"])
    assert r.status_code == 200 and r.json()["last4"] == "PLAT" and r.json()["in_use"] is True
    listed = await client.get("/admin/ai/keys", headers=h["root"])
    assert listed.json()["active"] == {"provider": "openai", "model": "m-1", "configured": True, "source": "platform"}
    assert listed.json()["active_priced"] is False
    async with sessionmaker() as s:
        row = await s.scalar(select(AiProviderKey))
        events = (await s.execute(select(AuditEvent).where(AuditEvent.event_type.like("ai.provider%")))).scalars().all()
        assert len(events) == 1
        stored = row.encrypted_key + json.dumps([e.detail for e in events])
    for text in (r.text, listed.text, stored):
        assert PLATFORM_KEY not in text and "sk-platform" not in text
    assert ai_key_crypto.decrypt(row.encrypted_key, None, "openai") == PLATFORM_KEY


async def test_ciphertext_is_bound_to_its_college_and_provider():
    sealed = ai_key_crypto.encrypt(COLLEGE_KEY, 7, "openai")
    assert ai_key_crypto.decrypt(sealed, 7, "openai") == COLLEGE_KEY
    for owner, provider in ((8, "openai"), (None, "openai"), (7, "claude")):
        with pytest.raises(ai_key_crypto.KeyStoreError):
            ai_key_crypto.decrypt(sealed, owner, provider)


async def test_saving_needs_the_server_secret(client, world, monkeypatch):
    _, _, h = world
    monkeypatch.setattr(get_settings(), "ai_keys_secret", "")
    r = await client.put("/admin/ai/keys/openai", json=_body(), headers=h["root"])
    assert r.status_code == 503 and "AI_KEYS_SECRET" in r.json()["detail"]
    assert (await client.get("/admin/ai/keys", headers=h["root"])).json()["can_save"] is False


def test_short_secret_is_refused_at_start(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "ai_keys_secret", "short")
    with pytest.raises(RuntimeError, match="ai_keys_secret"):
        s.validate_production_secrets()


async def test_changed_secret_stops_generation_instead_of_falling_back(client, world, fake, monkeypatch):
    a, _, h = world
    await client.put("/admin/ai/keys/openai", json=_body(), headers=h["root"])
    monkeypatch.setattr(get_settings(), "ai_keys_secret", "another-secret-" + "y" * 32)
    r = await _generate(client, a, h["a_fac"])
    assert r.status_code == 503 and "enter it again" in r.json()["detail"]


@pytest.mark.parametrize("body,detail", [
    (_body(key="short"), "Enter a valid API key"),
    (_body(key="has a space in the middle"), "Enter a valid API key"),
    (_body(key=None), "Enter an API key first"),
    (_body(model="  "), "Enter a model name"),
    (_body(model="bad model\n"), "Enter a model name"),
])
async def test_bad_input_is_refused_without_echoing_the_key(client, world, body, detail):
    _, _, h = world
    r = await client.put("/admin/ai/keys/openai", json=body, headers=h["root"])
    assert r.status_code == 422 and r.json()["detail"] == detail


async def test_edit_switch_and_remove(client, world, sessionmaker, fake):
    _, _, h = world
    root = h["root"]
    await client.put("/admin/ai/keys/openai", json=_body(), headers=root)
    # Another provider takes over; a model change keeps the saved key.
    await client.put("/admin/ai/keys/claude", json=_body(key=COLLEGE_KEY, model="c-1"), headers=root)
    r = await client.put("/admin/ai/keys/claude", json=_body(key=None, model="c-2"), headers=root)
    assert r.json()["last4"] == "COLL" and r.json()["model"] == "c-2"
    keys = {k["provider"]: k for k in (await client.get("/admin/ai/keys", headers=root)).json()["keys"]}
    assert keys["claude"]["in_use"] and not keys["openai"]["in_use"] and not keys["nvidia"]["saved"]
    assert (await client.delete("/admin/ai/keys/claude", headers=root)).status_code == 204
    assert (await client.delete("/admin/ai/keys/claude", headers=root)).status_code == 404
    # Nothing in use: back to the server's settings.
    assert (await client.get("/admin/ai/keys", headers=root)).json()["active"]["source"] == "server"
    assert (await client.put("/admin/ai/keys/other", json=_body(), headers=root)).status_code == 404


# --- Access ---


async def test_access(client, world, fake):
    a, b, h = world
    for who in ("a_admin", "a_fac", "stu"):
        assert (await client.get("/admin/ai/keys", headers=h[who])).status_code == 403
        assert (await client.put("/admin/ai/keys/openai", json=_body(), headers=h[who])).status_code == 403
        assert (await client.put(f"/admin/ai/keys/colleges/{a.id}", json={"allowed": True}, headers=h[who])).status_code == 403
    path = f"/institutions/{a.id}/ai/keys"
    for who in ("a_fac", "stu", "b_admin"):
        assert (await client.get(path, headers=h[who])).status_code == 403
        assert (await client.put(f"{path}/openai", json=_body(), headers=h[who])).status_code == 403
        assert (await client.post(f"{path}/openai/test", headers=h[who])).status_code == 403
        assert (await client.post(f"{path}/openai/models", json={}, headers=h[who])).status_code == 403
        assert (await client.delete(f"{path}/openai", headers=h[who])).status_code == 403
    assert (await client.get(f"/ai/status?institution_id={a.id}", headers=h["b_admin"])).status_code == 403


# --- Which key is used ---


async def test_college_key_is_used_for_that_college_only(client, world, sessionmaker, fake):
    a, b, h = world
    async with sessionmaker() as s:
        s.add(AiModelPrice(provider="openai", model="m-1", input_inr_per_million=Decimal(0),
                           output_inr_per_million=Decimal(1000)))
        await s.commit()
    await client.put("/admin/ai/keys/openai", json=_body(), headers=h["root"])
    r = await client.put(f"/institutions/{a.id}/ai/keys/claude", json=_body(key=COLLEGE_KEY, model="own-1"), headers=h["a_admin"])
    assert r.status_code == 200
    assert (await client.get(f"/ai/status?institution_id={a.id}", headers=h["a_fac"])).json()["source"] == "college"
    assert (await client.get("/ai/status", headers=h["a_fac"])).json()["source"] == "platform"

    assert (await _generate(client, a, h["a_fac"])).status_code == 202
    assert (await _generate(client, b, h["b_admin"])).status_code == 202
    # The key is read twice: when asking, and when the request is worked on.
    assert [(p.name, p.key) for p in fake.built if p.calls] == [("claude", COLLEGE_KEY), ("openai", PLATFORM_KEY)]

    # The Super Admin turns own keys off: the platform key takes over.
    r = await client.put(f"/admin/ai/keys/colleges/{a.id}", json={"allowed": False}, headers=h["root"])
    assert r.json() == {"institution_id": a.id, "allowed": False}
    assert (await client.get(f"/ai/status?institution_id={a.id}", headers=h["a_fac"])).json()["source"] == "platform"
    path = f"/institutions/{a.id}/ai/keys"
    assert (await client.put(f"{path}/openai", json=_body(), headers=h["a_admin"])).status_code == 403
    assert (await client.post(f"{path}/claude/test", headers=h["a_admin"])).status_code == 403
    assert (await client.delete(f"{path}/claude", headers=h["a_admin"])).status_code == 204  # may always take it back


async def test_global_library_uses_the_platform_key(client, world, factory, fake):
    a, _, h = world
    await factory.user(email="rev@example.com", role=RoleName.central_academic_reviewer)
    await client.put("/admin/ai/keys/openai", json=_body(), headers=h["root"])
    await client.put(f"/institutions/{a.id}/ai/keys/openai", json=_body(key=COLLEGE_KEY), headers=h["a_admin"])
    r = await client.post("/global/ai/generate", json={"question_type": "single_mcq", "count": 1},
                          headers=await _login(client, "rev@example.com"))
    assert r.status_code == 202 and {p.key for p in fake.built} == {PLATFORM_KEY}


async def test_own_key_is_not_limited_by_or_charged_to_the_platform_budget(client, world, sessionmaker, fake):
    a, _, h = world
    async with sessionmaker() as s:
        await s.execute(update(Institution).where(Institution.id == a.id).values(ai_monthly_budget_inr=0))
        await s.commit()
    await client.put(f"/institutions/{a.id}/ai/keys/openai", json=_body(key=COLLEGE_KEY), headers=h["a_admin"])
    # No budget and no price, but the college pays the provider itself.
    assert (await _generate(client, a, h["a_fac"])).status_code == 202
    async with sessionmaker() as s:
        job = await s.scalar(select(GenerationJob))
        assert job.own_key and job.cost_inr is None and job.reserved_inr is None
        assert (job.input_tokens, job.output_tokens, job.stored_count) == (100, 200, 2)
        row = await s.get(AiMonthlySpend, (a.id, job.spend_month))
        assert (row.spent_inr, row.reserved_inr, row.job_count, row.warned_at) == (0, 0, 1, None)
    usage = (await client.get(f"/institutions/{a.id}/ai/usage", headers=h["a_admin"])).json()
    assert usage["unpriced_jobs"] == 0 and usage["by_faculty"][0]["job_count"] == 1
    budget = f"/institutions/{a.id}/ai/budget"
    assert (await client.get(budget, headers=h["a_fac"])).json()["own_key"] is True
    # Without its own key the empty budget applies again.
    await client.put("/admin/ai/keys/openai", json=_body(), headers=h["root"])
    await client.delete(f"/institutions/{a.id}/ai/keys/openai", headers=h["a_admin"])
    assert (await client.get(budget, headers=h["a_fac"])).json()["own_key"] is False
    assert (await _generate(client, a, h["a_fac"])).status_code == 503  # platform model has no price


async def test_failing_college_key_is_reported_not_replaced(client, world, fake):
    a, _, h = world
    await client.put("/admin/ai/keys/openai", json=_body(), headers=h["root"])
    await client.put(f"/institutions/{a.id}/ai/keys/openai", json=_body(key=COLLEGE_KEY), headers=h["a_admin"])
    fake.fail = ProviderAuthError("OpenAI rejected the API key (HTTP 401).")
    r = await _generate(client, a, h["a_fac"])
    assert r.json()["status"] == "failed" and "rejected the API key" in r.json()["error"]
    assert {p.key for p in fake.built} == {COLLEGE_KEY}


async def test_budget_page_shows_the_portal_model(client, world, fake):
    _, _, h = world
    await client.put("/admin/ai/keys/claude", json=_body(model="c-9"), headers=h["root"])
    o = (await client.get("/admin/ai/budgets", headers=h["root"])).json()
    assert (o["active_provider"], o["active_model"], o["active_model_priced"]) == ("claude", "c-9", False)


# --- Test and list models ---


async def test_check_and_models(client, world, fake):
    _, _, h = world
    root = h["root"]
    assert (await client.post("/admin/ai/keys/openai/test", headers=root)).json()["detail"] == "Enter an API key first"
    r = await client.post("/admin/ai/keys/openai/models", json={"api_key": PLATFORM_KEY}, headers=root)
    assert r.json() == {"models": ["m-1", "m-2"]}
    await client.put("/admin/ai/keys/openai", json=_body(), headers=root)
    assert (await client.post("/admin/ai/keys/openai/test", headers=root)).json()["ok"] is True
    fake.fail = ProviderError("OpenAI rate limit reached (HTTP 429). Try again shortly.")
    r = (await client.post("/admin/ai/keys/openai/test", headers=root)).json()
    assert r["ok"] is False and "rate limit" in r["message"]
    key = (await client.get("/admin/ai/keys", headers=root)).json()["keys"][1]
    assert key["test_ok"] is False
    # A new model has not been tested yet.
    r = await client.put("/admin/ai/keys/openai", json=_body(key=None, model="m-2"), headers=root)
    assert r.json()["test_ok"] is None


# --- Adapters (no network) ---

QUESTIONS = json.dumps({"questions": [{
    "type": "single_mcq", "text": "2 + 2?", "explanation": "Sum", "difficulty": "easy", "marks": 1, "bloom": "Remember",
    "options": [{"text": "4", "is_correct": True}, {"text": "5", "is_correct": False}]}]})
SPEC = GenerationSpec(question_type="single_mcq", count=1)


def _openai(monkeypatch, handler):
    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(**kw, transport=httpx.MockTransport(handler)))
    return build_provider("openai", PLATFORM_KEY, "gpt-test")


async def test_openai_request_and_reply(monkeypatch):
    seen = []

    def handler(req):
        seen.append((str(req.url), req.headers["authorization"], json.loads(req.content)))
        return httpx.Response(200, json={"choices": [{"message": {"content": QUESTIONS}}],
                                         "usage": {"prompt_tokens": 5, "completion_tokens": 7, "total_tokens": 12}})

    result = await _openai(monkeypatch, handler).generate(SPEC)
    url, auth, body = seen[0]
    assert url == "https://api.openai.com/v1/chat/completions" and auth == f"Bearer {PLATFORM_KEY}"
    assert "max_completion_tokens" in body and "max_tokens" not in body and "temperature" not in body
    assert result.candidates[0]["text"] == "2 + 2?" and result.usage["completion_tokens"] == 7


@pytest.mark.parametrize("status,code,needle", [
    (401, "invalid_api_key", "rejected the API key"), (404, "model_not_found", "not available"),
    (429, "insufficient_quota", "no credit left"), (400, "bad", "request was rejected"),
])
async def test_openai_permanent_errors_hide_the_key(monkeypatch, status, code, needle):
    provider = _openai(monkeypatch, lambda req: httpx.Response(
        status, json={"error": {"message": f"Problem with {PLATFORM_KEY}", "code": code}}))
    with pytest.raises(ProviderAuthError) as exc:
        await provider.check()
    assert needle in str(exc.value) and PLATFORM_KEY not in str(exc.value)


def _claude(monkeypatch, handler):
    real = claude.anthropic.AsyncAnthropic
    monkeypatch.setattr(claude.anthropic, "AsyncAnthropic", lambda **kw: real(
        **kw, http_client=claude.anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(handler))))
    return build_provider("claude", COLLEGE_KEY, "claude-test")


def _message(stop="end_turn", text=QUESTIONS, usage=None):
    return httpx2.Response(200, json={
        "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-test", "stop_reason": stop,
        "stop_sequence": None, "content": [{"type": "text", "text": text}] if text else [],
        "usage": usage or {"input_tokens": 11, "output_tokens": 22}})


async def test_claude_request_and_reply(monkeypatch):
    seen = []

    def handler(req):
        seen.append((req, json.loads(req.content)))
        return _message()

    spec = GenerationSpec(question_type="single_mcq", count=1, outcomes=["CO1: Add"], topics=["Sums"])
    result = await _claude(monkeypatch, handler).generate(spec)
    req, body = seen[0]
    assert req.url.host == "api.anthropic.com" and req.headers["authorization"] == f"Bearer {COLLEGE_KEY}"
    assert not {"temperature", "top_p", "top_k", "thinking"} & set(body)
    assert body["fallbacks"] == "default" and body["system"].startswith("You are an expert teacher")
    item = body["output_config"]["format"]["schema"]["properties"]["questions"]["items"]
    assert {"co", "topic", "options"} <= set(item["required"]) and "source" not in item["required"]
    assert result.candidates[0]["options"][0] == {"text": "4", "is_correct": True}
    assert result.usage["prompt_tokens"] == 11 and result.usage["completion_tokens"] == 22


async def test_claude_counts_every_attempt_when_a_fallback_answers(monkeypatch):
    attempt = {"cache_creation_input_tokens": 0, "cache_read_input_tokens": 0, "cache_creation": None}
    usage = {"input_tokens": 10, "output_tokens": 20, "iterations": [
        {"type": "message", "model": "claude-test", "input_tokens": 10, "output_tokens": 3, **attempt},
        {"type": "fallback_message", "model": "claude-other", "input_tokens": 10, "output_tokens": 20, **attempt}]}
    result = await _claude(monkeypatch, lambda r: _message(usage=usage)).generate(SPEC)
    assert (result.usage["prompt_tokens"], result.usage["completion_tokens"]) == (20, 23)


@pytest.mark.parametrize("stop,kind", [
    ("refusal", ProviderRefused), ("max_tokens", ProviderError), ("schema_enforcement_failed", ProviderError),
])
async def test_claude_unfinished_answers_are_discarded(monkeypatch, stop, kind):
    with pytest.raises(kind) as exc:
        await _claude(monkeypatch, lambda r: _message(stop=stop)).generate(SPEC)
    assert type(exc.value) is kind


@pytest.mark.parametrize("status,kind,needle", [
    (401, ProviderAuthError, "rejected the API key"), (404, ProviderAuthError, "not available"),
    (403, ProviderAuthError, "refused the request for model 'claude-test' (HTTP 403: bad [key])"),
    (429, ProviderError, "rate limit"), (529, ProviderError, "server error"), (400, ProviderAuthError, "was rejected"),
])
async def test_claude_errors_are_clear_and_hide_the_key(monkeypatch, status, kind, needle):
    calls = []

    def handler(req):
        calls.append(1)
        return httpx2.Response(status, json={"type": "error", "error": {"type": "x", "message": f"bad {COLLEGE_KEY}"}})

    with pytest.raises(kind) as exc:
        await _claude(monkeypatch, handler).check()
    assert needle in str(exc.value) and COLLEGE_KEY not in str(exc.value) and len(calls) == 1


async def test_claude_lists_models(monkeypatch):
    def handler(req):
        assert req.url.path == "/v1/models"
        return httpx2.Response(200, json={"data": [{"id": "claude-a", "type": "model", "display_name": "A",
                                                    "created_at": "2026-01-01T00:00:00Z"}],
                                          "has_more": False, "first_id": "claude-a", "last_id": "claude-a"})

    assert await _claude(monkeypatch, handler).list_models() == ["claude-a"]


def test_all_providers_share_the_batching():
    for name in ("nvidia", "openai", "claude"):
        assert isinstance(build_provider(name, PLATFORM_KEY, "m"), batched.BatchedProvider)


# --- One question to the model (chatbot, US-60) ---

SCHEMA = {"type": "object", "properties": {"found": {"type": "boolean"}}, "required": ["found"], "additionalProperties": False}


async def _ask(provider):
    async with provider._client() as client:
        return await provider.ask_json(client, system="Rules", user="Question", schema=SCHEMA, max_tokens=900)


async def test_claude_ask_json(monkeypatch):
    seen = []

    def handler(req):
        seen.append((json.loads(req.content), req.headers.get("anthropic-beta", "")))
        return _message(text='{"found": true}', stop="end_turn" if len(seen) == 1 else "refusal")

    provider = _claude(monkeypatch, handler)
    reply, usage = await _ask(provider)
    body, _ = seen[0]
    assert reply == {"found": True} and usage["completion_tokens"] == 22
    assert (body["system"], body["max_tokens"], body["output_config"]["effort"]) == ("Rules", 900, "low")
    assert body["output_config"]["format"]["schema"] == SCHEMA and body["fallbacks"] == "default"
    with pytest.raises(ProviderRefused):
        await _ask(provider)


async def test_haiku_is_called_without_a_fallback(monkeypatch):
    seen = []

    def handler(req):
        seen.append((json.loads(req.content), req.headers.get("anthropic-beta", "")))
        return _message(text='{"found": true}')

    provider = _claude(monkeypatch, handler)
    provider.model = "claude-haiku-5-5"
    await _ask(provider)
    body, beta = seen[0]
    assert "fallbacks" not in body and "fallback" not in beta


@pytest.mark.parametrize("name", ["openai", "nvidia"])
async def test_chat_completions_ask_json(monkeypatch, name):
    seen = []

    def handler(req):
        body = json.loads(req.content)
        seen.append(body)
        if "response_format" in body:  # a model without JSON mode
            return httpx.Response(400, json={"error": {"message": "response_format is not supported"}})
        content = 'Sure: ```json\n{"found": false}\n```' if len(seen) == 2 else "no idea"
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}],
                                         "usage": {"prompt_tokens": 3, "completion_tokens": 4}})

    _openai(monkeypatch, handler)
    provider = build_provider(name, PLATFORM_KEY, "m")
    reply, usage = await _ask(provider)
    assert reply == {"found": False} and usage["prompt_tokens"] == 3 and len(seen) == 2
    assert [m["role"] for m in seen[1]["messages"]] == ["system", "user"]
    assert seen[1].get("temperature") == (0.2 if name == "nvidia" else None)
    with pytest.raises(ProviderError, match="not valid JSON"):
        await _ask(provider)

"""Claude provider adapter (official Anthropic SDK)."""
from __future__ import annotations

import base64
from collections.abc import Sequence

import anthropic

from app.ai.base import GenerationSpec, ProviderAuthError, ProviderError, ProviderRefused, ProviderTimeout
from app.ai.batched import BatchedProvider

_TEXT = {"type": "string"}
_BASE = {
    "type": {"type": "string", "enum": ["single_mcq", "multi_mcq", "true_false", "numerical"]},
    "text": _TEXT,
    "explanation": _TEXT,
    "difficulty": {"type": "string", "enum": ["easy", "medium", "hard"]},
    "marks": {"type": "integer"},
    "bloom": _TEXT,
}
_OPTIONS = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {"text": _TEXT, "is_correct": {"type": "boolean"}},
        "required": ["text", "is_correct"],
        "additionalProperties": False,
    },
}


def question_schema(spec: GenerationSpec) -> dict:
    """The JSON the prompt asks for, for this question type and request."""
    props = dict(_BASE)
    if spec.question_type == "numerical":
        props |= {"numerical_answer": _TEXT, "numerical_tolerance": _TEXT}
    else:
        props["options"] = _OPTIONS
    if spec.topics:
        props["topic"] = _TEXT
    if spec.outcomes:
        props["co"] = _TEXT
    if spec.sources:
        props["source"] = _TEXT
    question = {
        "type": "object", "properties": props, "required": list(props), "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {"questions": {"type": "array", "items": question}},
        "required": ["questions"],
        "additionalProperties": False,
    }


def _content(text: str, images: Sequence[bytes]) -> str | list[dict]:
    if not images:
        return text
    return [
        *({"type": "image", "source": {
            "type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(i).decode(),
        }} for i in images),
        {"type": "text", "text": text},
    ]


def _usage(message) -> dict:
    """Tokens of every attempt: when a fallback model answered, the top-level
    usage covers only that attempt."""
    u = message.usage
    entries = getattr(u, "iterations", None) or [u]
    total_in = total_out = 0
    for e in entries:
        total_in += (
            (e.input_tokens or 0)
            + (getattr(e, "cache_creation_input_tokens", 0) or 0)
            + (getattr(e, "cache_read_input_tokens", 0) or 0)
        )
        total_out += e.output_tokens or 0
    return {"prompt_tokens": total_in, "completion_tokens": total_out, "total_tokens": total_in + total_out}


class ClaudeProvider(BatchedProvider):
    name = "claude"
    label = "Claude"

    def _client(self) -> anthropic.AsyncAnthropic:
        # generation_service already retries, so the SDK does not. The base URL
        # is fixed so that nothing in the environment can redirect a saved key.
        return anthropic.AsyncAnthropic(
            api_key=self._key,
            base_url="https://api.anthropic.com",
            timeout=self._settings.ai_request_timeout_seconds,
            max_retries=0,
        )

    def _error(self, exc: anthropic.AnthropicError) -> ProviderError:
        if isinstance(exc, anthropic.APITimeoutError):
            return ProviderTimeout(
                f"{self.label} did not respond within {self._settings.ai_request_timeout_seconds:.0f}s"
            )
        if isinstance(exc, (anthropic.AuthenticationError, anthropic.PermissionDeniedError)):
            error = exc.body.get("error") if isinstance(exc.body, dict) else None
            return self._bad_key(exc.status_code, error.get("message") if isinstance(error, dict) else "")
        if isinstance(exc, anthropic.NotFoundError):
            return self._no_model(exc.status_code)
        if isinstance(exc, anthropic.RateLimitError):
            return ProviderError(f"{self.label} rate limit reached (HTTP 429). Try again shortly.")
        if isinstance(exc, anthropic.APIStatusError):
            if exc.status_code >= 500:
                return ProviderError(f"{self.label} server error (HTTP {exc.status_code}). Try again shortly.")
            return ProviderAuthError(
                f"{self.label} request was rejected (HTTP {exc.status_code}: {self._safe(exc.message)})"
            )
        return ProviderError(f"Could not reach {self.label} ({type(exc).__name__})")

    async def _create(self, client: anthropic.AsyncAnthropic, **kwargs):
        if "haiku" not in self.model:
            # If a safety check declines the request, the API retries it on
            # another Claude model inside the same call. Haiku has no fallback.
            kwargs |= {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
        try:
            return await client.beta.messages.create(model=self.model, **kwargs)
        except anthropic.AnthropicError as exc:
            raise self._error(exc) from exc

    async def _batch(self, client, spec: GenerationSpec, count: int, batch_no: int, batches: int):
        system, user = self._messages(spec, count, batch_no, batches)
        message = await self._create(
            client,
            max_tokens=16000,
            system=system["content"],
            messages=[user],
            output_config={
                "effort": "medium",
                "format": {"type": "json_schema", "schema": question_schema(spec)},
            },
        )
        text = self._text(message, "to write these questions. Change the topic or instructions.")
        return self._candidates(text, spec, count), _usage(message)

    def _text(self, message, declined: str) -> str:
        if message.stop_reason == "refusal":
            raise ProviderRefused(f"{self.label} declined {declined}")
        if message.stop_reason != "end_turn":
            raise ProviderError(f"{self.label} did not finish its answer ({message.stop_reason}). Try again.")
        return next((b.text for b in reversed(message.content) if b.type == "text"), "")

    async def ask_json(
        self, client, *, system: str, user: str, schema: dict, max_tokens: int, images: Sequence[bytes] = (),
    ) -> tuple[dict, dict]:
        message = await self._create(
            client,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": _content(user, images)}],
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}},
        )
        return self._object(self._text(message, "to answer this question.")), _usage(message)

    async def check(self, image: bytes | None = None) -> None:
        async with self._client() as client:
            await self._create(
                client,
                max_tokens=1000,
                messages=[{"role": "user", "content": _content("Reply with the word OK.", [image] if image else [])}],
            )

    async def list_models(self) -> list[str]:
        try:
            async with self._client() as client:
                return [m.id async for m in client.models.list(limit=100)]
        except anthropic.AnthropicError as exc:
            raise self._error(exc) from exc

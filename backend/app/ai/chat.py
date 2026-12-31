"""Providers with the chat-completions API shape (NVIDIA NIM and OpenAI)."""
from __future__ import annotations

import base64
from collections.abc import Sequence

import httpx

from app.ai.base import GenerationSpec, ProviderAuthError, ProviderError, ProviderTimeout
from app.ai.batched import BatchedProvider


class _JsonModeUnsupported(ProviderError):
    pass


def _error_body(resp: httpx.Response) -> tuple[str, str]:
    """(message, code) from the provider's error body."""
    try:
        body = resp.json()
    except ValueError:
        text = resp.text.strip()
        return ("" if text.startswith("<") else text), ""  # an HTML page is not a reason
    if not isinstance(body, dict):
        return "", ""
    msg = body.get("detail") or body.get("title") or body.get("error") or ""
    if isinstance(msg, dict):
        return str(msg.get("message") or ""), str(msg.get("code") or "")
    return str(msg), ""


def _content(text: str, images: Sequence[bytes]) -> str | list[dict]:
    if not images:
        return text
    return [
        *({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{base64.b64encode(i).decode()}"}}
          for i in images),
        {"type": "text", "text": text},
    ]


class ChatCompletionsProvider(BatchedProvider):
    base_url: str = ""

    def _options(self, max_tokens: int) -> dict:
        """Model options for one request."""
        raise NotImplementedError

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=self._settings.ai_request_timeout_seconds)

    async def _send(self, client: httpx.AsyncClient, method: str, path: str, payload: dict | None = None) -> dict:
        try:
            resp = await client.request(
                method,
                f"{self.base_url.rstrip('/')}{path}",
                json=payload,
                headers={"Authorization": f"Bearer {self._key}"},
            )
        except httpx.TimeoutException as exc:
            raise ProviderTimeout(
                f"{self.label} did not respond within {self._settings.ai_request_timeout_seconds:.0f}s"
            ) from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise ProviderError(f"Could not reach {self.label} ({type(exc).__name__})") from exc
        if resp.status_code != 200:
            raise self._http_error(resp)
        try:
            data = resp.json()
        except ValueError as exc:
            raise ProviderError(f"{self.label} returned an unexpected response shape") from exc
        if not isinstance(data, dict):
            raise ProviderError(f"{self.label} returned an unexpected response shape")
        return data

    def _http_error(self, resp: httpx.Response) -> ProviderError:
        status = resp.status_code
        message, code = _error_body(resp)
        detail = self._safe(message)
        if status in (401, 403):
            return self._bad_key(status, message)
        if status in (404, 410):
            return self._no_model(status)
        lowered = detail.lower()
        if status in (400, 422) and ("response_format" in lowered or "json" in lowered):
            return _JsonModeUnsupported(f"Model rejected JSON mode (HTTP {status})")
        if status == 402 or code == "insufficient_quota":
            return ProviderAuthError(
                f"The {self.label} account has no credit left (HTTP {status}). Check its plan and billing."
            )
        if status == 429:
            return ProviderError(f"{self.label} rate limit reached (HTTP 429). Try again shortly.")
        if status >= 500:
            return ProviderError(f"{self.label} server error (HTTP {status}). Try again shortly.")
        return ProviderAuthError(
            f"{self.label} request was rejected (HTTP {status}{': ' + detail if detail else ''})"
        )

    async def _complete(self, client, messages: list[dict], options: dict) -> tuple[str, dict]:
        """One JSON-mode completion: (text, usage)."""
        payload = {"model": self.model, "messages": messages, **options}
        try:
            data = await self._send(
                client, "POST", "/chat/completions", {**payload, "response_format": {"type": "json_object"}}
            )
        except _JsonModeUnsupported:
            # Some models reject response_format; the prompt already demands JSON.
            data = await self._send(client, "POST", "/chat/completions", payload)
        try:
            content = data["choices"][0]["message"].get("content") or ""
        except (KeyError, IndexError, TypeError, AttributeError) as exc:
            raise ProviderError(f"{self.label} returned an unexpected response shape") from exc
        return content, data.get("usage") or {}

    async def _batch(self, client, spec: GenerationSpec, count: int, batch_no: int, batches: int):
        content, usage = await self._complete(
            client, self._messages(spec, count, batch_no, batches), self._options(6000)
        )
        return self._candidates(content, spec, count), usage

    async def ask_json(
        self, client, *, system: str, user: str, schema: dict, max_tokens: int, images: Sequence[bytes] = (),
    ) -> tuple[dict, dict]:
        options = self._options(max_tokens)
        if "temperature" in options:
            options["temperature"] = 0.2  # facts, not variety
        content, usage = await self._complete(
            client,
            [{"role": "system", "content": system}, {"role": "user", "content": _content(user, images)}],
            options,
        )
        return self._object(content), usage

    async def check(self, image: bytes | None = None) -> None:
        async with self._client() as client:
            await self._send(client, "POST", "/chat/completions", {
                "model": self.model,
                "messages": [{"role": "user", "content": _content("Reply with the word OK.", [image] if image else [])}],
                **self._options(1000),
            })

    async def list_models(self) -> list[str]:
        async with self._client() as client:
            data = await self._send(client, "GET", "/models")
        rows = data.get("data")
        return [str(m["id"]) for m in rows if isinstance(m, dict) and m.get("id")] if isinstance(rows, list) else []

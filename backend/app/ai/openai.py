"""OpenAI provider adapter (chat completions)."""
from __future__ import annotations

from app.ai.chat import ChatCompletionsProvider


class OpenAiProvider(ChatCompletionsProvider):
    name = "openai"
    label = "OpenAI"
    base_url = "https://api.openai.com/v1"

    def _options(self, max_tokens: int) -> dict:
        # `max_tokens` is refused by OpenAI's reasoning models, and the limit
        # there also covers reasoning, so it needs more room. Sampling options
        # are left at the model's own defaults for the same reason.
        return {"max_completion_tokens": max(max_tokens, 1000) * 2}

"""OpenAI provider adapter (chat completions)."""
from __future__ import annotations

from app.ai.chat import ChatCompletionsProvider


class OpenAiProvider(ChatCompletionsProvider):
    name = "openai"
    label = "OpenAI"
    base_url = "https://api.openai.com/v1"

    def output_limit(self, max_tokens: int) -> int:
        # The limit also covers reasoning, so it needs more room.
        return max(max_tokens, 1000) * 2

    def _options(self, max_tokens: int) -> dict:
        # `max_tokens` is refused by OpenAI's reasoning models. Sampling options
        # are left at the model's own defaults for the same reason.
        return {"max_completion_tokens": self.output_limit(max_tokens)}

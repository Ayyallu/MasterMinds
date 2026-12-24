"""NVIDIA NIM provider adapter (OpenAI-compatible chat completions)."""
from __future__ import annotations

import httpx  # noqa: F401  (tests swap httpx.AsyncClient through this module)

from app.ai.base import ProviderNotConfigured
from app.ai.batched import BATCH_SIZE, normalize_candidate  # noqa: F401  (kept importable from here)
from app.ai.chat import ChatCompletionsProvider
from app.config import get_settings


class NvidiaNimProvider(ChatCompletionsProvider):
    name = "nvidia"
    label = "NVIDIA"

    def __init__(self, api_key: str | None = None, model: str | None = None) -> None:
        s = get_settings()
        self.base_url = s.nvidia_base_url
        if api_key is None:
            # The server's own key (NVIDIA_API_KEY), used when none is saved in the portal.
            if not s.nvidia_api_key.strip():
                raise ProviderNotConfigured("AI provider is 'nvidia' but NVIDIA_API_KEY is not set on the server")
            api_key = s.nvidia_api_key
            self.key_help = (
                "Check that NVIDIA_API_KEY on the server is a current key from build.nvidia.com with "
                "API access, or save a key on the AI keys page."
            )
            self.model_help = "Set NVIDIA_MODEL on the server to a current model."
        super().__init__(api_key, model or s.nvidia_model)

    def _options(self, max_tokens: int) -> dict:
        return {"temperature": 0.6, "max_tokens": max_tokens}

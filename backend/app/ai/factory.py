"""Provider selection. Defaults to the deterministic mock provider."""
from __future__ import annotations

from app.ai.base import ProviderNotConfigured, QuestionProvider
from app.ai.mock import MockProvider
from app.config import get_settings


# Providers whose keys can be saved in the portal, in the order shown.
KEY_PROVIDERS = {"nvidia": "NVIDIA", "openai": "OpenAI", "claude": "Claude"}


def default_model(provider: str) -> str:
    """The model offered first; empty when the admin must choose one."""
    if provider == "nvidia":
        return get_settings().nvidia_model
    return {"claude": "claude-opus-5-6"}.get(provider, "")


def build_provider(provider: str, api_key: str, model: str):
    """A provider using a key saved in the portal."""
    if provider == "nvidia":
        from app.ai.nvidia import NvidiaNimProvider

        return NvidiaNimProvider(api_key, model)
    if provider == "openai":
        from app.ai.openai import OpenAiProvider

        return OpenAiProvider(api_key, model)
    if provider == "claude":
        from app.ai.claude import ClaudeProvider

        return ClaudeProvider(api_key, model)
    raise ProviderNotConfigured(f"Unknown AI provider: {provider}")


def get_provider() -> QuestionProvider:
    """The provider from the server's settings, used when no key is saved in
    the portal (see ai_key_service.resolve)."""
    settings = get_settings()
    if settings.ai_provider == "nvidia":
        # Imported lazily so the mock path needs no httpx/network at all.
        from app.ai.nvidia import NvidiaNimProvider

        return NvidiaNimProvider()
    if settings.ai_provider == "mock":
        return MockProvider()
    raise ProviderNotConfigured(f"Unknown AI provider: {settings.ai_provider}")

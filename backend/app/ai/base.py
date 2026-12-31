"""Provider-independent interface for pre-exam AI question generation.

AI is NEVER invoked during a student's timed exam — only to pre-generate pools
that humans review before use. Providers return raw candidate dicts; the
generation service validates every field and answer key before storing.
"""
from __future__ import annotations

import abc
from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass
class GenerationSpec:
    question_type: str
    count: int
    difficulty: str = "medium"
    subject: str | None = None
    topics: list[str] = field(default_factory=list)
    grade: str | None = None
    # US-40: catalogue course label ("CS301 Operating Systems") and the faculty
    # member's free-text style instructions (<= 500 chars). Built only from the
    # request and the course catalogue: never from student records.
    course: str | None = None
    instructions: str | None = None
    # US-42: the course's outcomes as "CO1: description"; each candidate is
    # tagged with one of these codes and a Bloom's level.
    outcomes: list[str] = field(default_factory=list)
    # US-43: syllabus text to ground the questions in, as
    # {"code": "S1", "label": "Page 3", "text": "..."}. Only text extracted
    # from the chosen document sections; never student data.
    sources: list[dict] = field(default_factory=list)
    # US-136: questions that were already made from these sources (shortened).
    known: list[str] = field(default_factory=list)
    # A seed makes mock/testable generation deterministic.
    seed: int | None = None
    # US-119: told after each request to the AI: (questions received, usage).
    on_batch: Callable[[int, dict], None] | None = field(default=None, compare=False, repr=False)


@dataclass
class GenerationResult:
    candidates: list[dict]
    model: str
    usage: dict = field(default_factory=dict)


class ProviderError(Exception):
    """Generic provider failure (network, server, timeout)."""

    # Tokens already used by a request of several calls that then failed.
    usage: dict | None = None


class ProviderTimeout(ProviderError):
    """The provider did not respond within the allotted time."""


class ProviderNotConfigured(ProviderError):
    """The provider is selected but missing required configuration (e.g. key)."""


class ProviderAuthError(ProviderError):
    """Permanent rejection (bad key, unavailable model, invalid request).
    Retrying cannot help, so callers fail fast and surface the message."""


class ProviderRefused(ProviderAuthError):
    """The provider's own safety check declined this request."""


class QuestionProvider(abc.ABC):
    name: str = "base"
    # The model the next call will use, so its cost can be estimated first.
    model: str | None = None
    # False only for providers that cost nothing (the mock); billable
    # providers must have a price before a college can use them (US-37).
    billable: bool = True
    # True when a college pays the provider itself with its own key: its jobs
    # are recorded but never limited by or charged to the platform budget.
    own_key: bool = False

    @abc.abstractmethod
    async def generate(self, spec: GenerationSpec) -> GenerationResult:
        """Return candidate question dicts. Must not raise on empty results;
        raise ProviderError subclasses for genuine failures."""
        raise NotImplementedError

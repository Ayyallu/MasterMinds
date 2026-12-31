"""New passwords that everybody guesses first are refused (US-27).

The list is in the app, so no password, and no part of one, is ever sent
anywhere. ``data/common_passwords.txt`` holds the entries of 8 characters or
more, in lower case, of the 100,000 most used passwords that the UK's National
Cyber Security Centre published (from SecLists, MIT licence).
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import AfterValidator, Field

NEW_PASSWORD_MIN = 8
NEW_PASSWORD_MAX = 128
TOO_COMMON = "This password is too common. Choose one that is harder to guess"


@lru_cache(maxsize=1)
def _common() -> frozenset[str]:
    text = (Path(__file__).parent / "data" / "common_passwords.txt").read_text(encoding="utf-8")
    return frozenset(text.splitlines())


def is_common(password: str) -> bool:
    """Capital letters and spaces around it do not make a common password safe."""
    return password.strip().lower() in _common()


def _check(password: str) -> str:
    if is_common(password):
        raise ValueError(TOO_COMMON)
    return password


# For every field in which somebody sets a password; never for signing in.
NewPassword = Annotated[
    str, Field(min_length=NEW_PASSWORD_MIN, max_length=NEW_PASSWORD_MAX), AfterValidator(_check)
]

"""Languages a college can turn on for its screens (owner decision 2026-12-22).

English text is the source; other languages fall back to English for any
message not yet translated. Urdu is written right to left."""
from __future__ import annotations

SUPPORTED: dict[str, str] = {"en": "English", "hi": "Hindi", "ur": "Urdu", "es": "Spanish"}
RTL = {"ur"}
DEFAULT = "en"


def clean_list(codes: list[str]) -> list[str]:
    """Lower-cased, de-duplicated, in the given order; unknown codes raise."""
    out: list[str] = []
    for code in codes:
        c = (code or "").strip().lower()
        if c not in SUPPORTED:
            raise ValueError("Choose supported languages")
        if c not in out:
            out.append(c)
    return out

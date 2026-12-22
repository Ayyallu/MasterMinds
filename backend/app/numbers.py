"""Bounded decimal parsing for numerical answers and keys.

Python's Decimal accepts values such as ``1e1000000`` that are finite but
overflow as soon as they are subtracted, so every stored numeric answer, key
and tolerance must stay inside a sane range.
"""
from __future__ import annotations

from decimal import Decimal, DecimalException

MAX_LEN = 40
MAX_EXPONENT = 30  # |value| < 1e31 and finer than 1e-30 rounds away


def parse_bounded(value: object) -> Decimal | None:
    """The value as a Decimal, or None when it is not a reasonable number."""
    text = str(value).strip()
    if not text or len(text) > MAX_LEN:
        return None
    try:
        d = Decimal(text)
    except DecimalException:
        return None
    if not d.is_finite():
        return None
    if d != 0 and not (-MAX_EXPONENT <= d.adjusted() <= MAX_EXPONENT):
        return None
    return d

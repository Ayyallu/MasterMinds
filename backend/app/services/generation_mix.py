"""US-41: split a mixed request into (type, difficulty, count) parts.

The difficulty split is applied to the whole request first (largest
remainder, so the totals match the percentages to within one question), then
shared out across the types in proportion to their counts. Every type gets
exactly the count asked for, and the difficulty totals are exact.
"""
from __future__ import annotations

from fractions import Fraction

DIFFICULTIES = ("easy", "medium", "hard")

TYPE_LABELS = {
    "single_mcq": "single-answer MCQ",
    "multi_mcq": "multi-select MCQ",
    "true_false": "true/false",
    "numerical": "numerical",
}


def _largest_remainder(total: int, weights: list[Fraction]) -> list[int]:
    raw = [total * w for w in weights]
    out = [int(r) for r in raw]  # floor (all non-negative)
    left = total - sum(out)
    order = sorted(range(len(raw)), key=lambda i: (-(raw[i] - out[i]), i))
    for i in order[:left]:
        out[i] += 1
    return out


def difficulty_totals(total: int, split: dict[str, int]) -> dict[str, int]:
    counts = _largest_remainder(total, [Fraction(split[d], 100) for d in DIFFICULTIES])
    return dict(zip(DIFFICULTIES, counts))


def allocate(parts: list[tuple[str, int]], split: dict[str, int] | None, default: str) -> list[tuple[str, str, int]]:
    """[(type, difficulty, count)] with zero-count cells left out."""
    if split is None:
        return [(t, default, n) for t, n in parts]
    total = sum(n for _, n in parts)
    targets = difficulty_totals(total, split)
    # Proportional floors, then hand out the remainders cell by cell while
    # both the type (row) and the difficulty (column) still need questions.
    cells: dict[tuple[int, str], int] = {}
    fractions: list[tuple[Fraction, int, int, str]] = []
    for r, (_, n) in enumerate(parts):
        for c, d in enumerate(DIFFICULTIES):
            ideal = Fraction(n * targets[d], total) if total else Fraction(0)
            cells[(r, d)] = int(ideal)
            fractions.append((ideal - int(ideal), r, c, d))
    row_left = [n - sum(cells[(r, d)] for d in DIFFICULTIES) for r, (_, n) in enumerate(parts)]
    col_left = {d: targets[d] - sum(cells[(r, d)] for r in range(len(parts))) for d in DIFFICULTIES}
    for _, r, _, d in sorted(fractions, key=lambda f: (-f[0], f[1], f[2])):
        if row_left[r] > 0 and col_left[d] > 0:
            cells[(r, d)] += 1
            row_left[r] -= 1
            col_left[d] -= 1
    for r in range(len(parts)):  # rows and columns have equal totals, so this ends
        for d in DIFFICULTIES:
            while row_left[r] > 0 and col_left[d] > 0:
                cells[(r, d)] += 1
                row_left[r] -= 1
                col_left[d] -= 1
    return [
        (t, d, cells[(r, d)])
        for r, (t, _) in enumerate(parts)
        for d in DIFFICULTIES
        if cells[(r, d)] > 0
    ]


def describe(parts: list[tuple[str, int]]) -> str:
    """'10 single-answer MCQ + 5 numerical (15 questions)'."""
    total = sum(n for _, n in parts)
    body = " + ".join(f"{n} {TYPE_LABELS.get(t, t)}" for t, n in parts)
    return f"{body} ({total} question{'s' if total != 1 else ''})"

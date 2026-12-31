"""US-54: per-endpoint summary of a Locust run.

    python report.py out/run-.../report_stats.csv [--check]

Prints requests, requests per second, p50/p95/p99 latency (ms) and error rate
for every endpoint, from the stats CSV Locust writes with --csv. With --check it
also compares the run with the pass criteria of US-55 and exits 1 when one is
missed. Stdlib only.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path


def _num(row: dict, key: str) -> float:
    try:
        return float(row.get(key) or 0)
    except ValueError:
        return 0.0


#: US-55, for 1,000 students: the slowest p95 in milliseconds that passes.
P95_LIMITS = {
    "PUT /attempts/{id}/answers/{qid}": 300,
    "POST /exams/{id}/attempts/start": 1000,
    "POST /attempts/{id}/submit": 1000,
}
#: Percent of all requests; it must be below this.
ERROR_LIMIT = 0.1


def problems(path: Path) -> list[str]:
    """What misses the pass criteria; empty for a passing run."""
    rows = {row["Name"]: row for row in csv.DictReader(path.open(encoding="utf-8"))}
    out = []
    for name, limit in P95_LIMITS.items():
        if name not in rows or not _num(rows[name], "Request Count"):
            out.append(f"{name}: no requests in this run")
        elif _num(rows[name], "95%") >= limit:
            out.append(f"{name}: p95 is {_num(rows[name], '95%'):.0f} ms, it must be under {limit} ms")
    total = rows.get("Aggregated", {})
    count = _num(total, "Request Count")
    rate = _num(total, "Failure Count") / count * 100 if count else 100.0
    if rate >= ERROR_LIMIT:
        out.append(f"{rate:.2f}% of the requests failed, it must be under {ERROR_LIMIT}%")
    return out


def summarize(path: Path) -> str:
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    lines = [
        "| Endpoint | Requests | Req/s | p50 ms | p95 ms | p99 ms | Errors | Error rate |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        # Request names already start with the method (see locustfile.py).
        name = "**All endpoints**" if row["Name"] == "Aggregated" else row["Name"]
        count = _num(row, "Request Count")
        fails = _num(row, "Failure Count")
        rate = (fails / count * 100) if count else 0.0
        lines.append(
            f"| {name} | {int(count)} | {_num(row, 'Requests/s'):.1f} | {_num(row, '50%'):.0f} | "
            f"{_num(row, '95%'):.0f} | {_num(row, '99%'):.0f} | {int(fails)} | {rate:.2f}% |"
        )
    return "\n".join(lines)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--check"]
    if len(args) != 1:
        raise SystemExit("usage: python report.py <run>/report_stats.csv [--check]")
    print(summarize(Path(args[0])))
    if "--check" in sys.argv:
        missed = problems(Path(args[0]))
        print("\n" + ("\n".join(f"MISSED {m}" for m in missed) or "All pass criteria are met."))
        raise SystemExit(1 if missed else 0)

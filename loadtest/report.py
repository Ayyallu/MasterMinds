"""US-54: per-endpoint summary of a Locust run.

    python report.py out/run-.../report_stats.csv

Prints requests, requests per second, p50/p95/p99 latency (ms) and error rate
for every endpoint, from the stats CSV Locust writes with --csv. Stdlib only.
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
    if len(sys.argv) != 2:
        raise SystemExit("usage: python report.py <run>/report_stats.csv")
    print(summarize(Path(sys.argv[1])))

"""Score the course chatbot on 50 questions (docs/design/college-ai-chatbot.md, step 0).

Run from backend/ with PostgreSQL available:

  python -m scripts.eval_chatbot --search-only
  python -m scripts.eval_chatbot --provider claude --model claude-haiku-5-5 --input-price 0.10 --output-price 0.50

The first form is free and uses no AI. The second makes about 100 small paid
requests with your key, after asking you. The key is read from
CHATBOT_EVAL_API_KEY or typed at a hidden prompt; it is never printed or saved.

All questions and notes are synthetic (evals/chatbot.json). The notes go into
temporary tables that disappear when the script ends; real tables are not touched.
Exit code: 0 targets met, 1 missed, 2 could not run.
"""
from __future__ import annotations

import argparse
import asyncio
import getpass
import json
import math
import os
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.ai.answering import ANSWERED, Answer, Source, answer_question
from app.ai.base import ProviderAuthError, ProviderError
from app.ai.factory import KEY_PROVIDERS, build_provider, default_model
from app.config import get_settings
from app.services import chat_search

DATA = Path(__file__).resolve().parent.parent / "evals" / "chatbot.json"
# Targets from section 3 of the design.
PAGE_TARGET, DECLINE_TARGET, P95_SECONDS = 0.90, 0.95, 15.0
PARALLEL = 4


@dataclass
class Row:
    question: dict
    answer: Answer | None = None
    seconds: float = 0.0
    error: str = ""
    pages: list[list] = field(default_factory=list)  # pages given to the AI
    cited: list[list] = field(default_factory=list)

    @property
    def answerable(self) -> bool:
        return bool(self.question["pages"])

    @property
    def right_page(self) -> bool:
        return any(p in self.pages for p in self.question["pages"])

    @property
    def right_answer(self) -> bool:
        """Answered from a right page and with the expected words."""
        if self.answer is None or self.answer.status != ANSWERED:
            return False
        body = self.answer.text.casefold()
        return any(p in self.cited for p in self.question["pages"]) and all(
            m.casefold() in body for m in self.question["must"]
        )

    @property
    def declined(self) -> bool:
        return self.answer is not None and self.answer.status != ANSWERED


def share(rows: list[Row], test) -> float:
    return sum(1 for r in rows if test(r)) / len(rows) if rows else 0.0


def p95(values: list[float]) -> float:
    ordered = sorted(values)
    return ordered[math.ceil(0.95 * len(ordered)) - 1] if ordered else 0.0


def score(rows: list[Row]) -> dict:
    """The figures the design's targets are checked against. A question that
    ended in an error counts as a miss, never as a correct refusal."""
    can, cannot = [r for r in rows if r.answerable], [r for r in rows if not r.answerable]
    out = {
        "right_page": share(can, lambda r: r.right_page),
        "right_answer": share(can, lambda r: r.right_answer),
        "declined": share(cannot, lambda r: r.declined),
        "p95_seconds": p95([r.seconds for r in rows if r.answer is not None]),
        "errors": sum(1 for r in rows if r.error),
        "input_tokens": sum(r.answer.usage["prompt_tokens"] for r in rows if r.answer),
        "output_tokens": sum(r.answer.usage["completion_tokens"] for r in rows if r.answer),
    }
    out["passed"] = (
        bool(can and cannot)
        and out["right_page"] >= PAGE_TARGET
        and out["declined"] >= DECLINE_TARGET
        and out["p95_seconds"] <= P95_SECONDS
    )
    return out


async def load_notes(session: AsyncSession, data: dict) -> tuple[list[int], dict[int, list]]:
    """Temporary tables with the real tables' names, so the real search runs
    unchanged. Returns (document ids, section id -> [code, page])."""
    await session.execute(text(
        "CREATE TEMPORARY TABLE documents (id int PRIMARY KEY, title text, filename text, "
        "for_college boolean DEFAULT false, shared_at timestamptz)"
    ))
    await session.execute(text(
        "CREATE TEMPORARY TABLE document_sections (id int PRIMARY KEY, document_id int, position int, "
        f"label text, text text, {chat_search.SEARCH_COLUMN})"
    ))
    pages: dict[int, list] = {}
    for d, doc in enumerate(data["documents"], 1):
        await session.execute(text("INSERT INTO pg_temp.documents (id, title, filename) VALUES (:i, :t, :t)"), {"i": d, "t": doc["title"]})
        for n, body in enumerate(doc["pages"], 1):
            sid = len(pages) + 1
            pages[sid] = [doc["code"], n]
            await session.execute(
                text("INSERT INTO pg_temp.document_sections (id, document_id, position, label, text) "
                     "VALUES (:i, :d, :p, :l, :t)"),
                {"i": sid, "d": d, "p": n, "l": f"Page {n}", "t": body},
            )
    return list(range(1, len(data["documents"]) + 1)), pages


async def run(data: dict, session: AsyncSession, provider, *, whole: bool = False) -> list[Row]:
    documents, pages = await load_notes(session, data)
    titles = [d["title"] for d in data["documents"]]
    db_lock, gate = asyncio.Lock(), asyncio.Semaphore(PARALLEL)
    stop: list[str] = []

    async def search(terms: list[str]) -> list[Source]:
        async with db_lock:  # one connection, so one search at a time
            return await chat_search.find_pages(session, documents, terms)

    everything = None
    if whole:
        everything = [
            Source(sid, titles[[d["code"] for d in data["documents"]].index(code)], f"Page {n}",
                   next(d for d in data["documents"] if d["code"] == code)["pages"][n - 1])
            for sid, (code, n) in pages.items()
        ]

    async def one(q: dict) -> Row:
        row = Row(q)
        async with gate:
            if stop:  # a bad key or model fails every question the same way
                row.error = stop[0]
                return row
            started = time.monotonic()
            try:
                if provider is None:
                    row.answer = Answer("search_only", searched=await search(re.findall(r"\w+", q["question"])))
                else:
                    row.answer = await answer_question(
                        provider, course=data["course"], question=q["question"], titles=titles,
                        history=[tuple(h) for h in q["history"]], search=search, whole=everything,
                    )
            except ProviderError as exc:
                row.error = str(exc)
                if isinstance(exc, ProviderAuthError):
                    stop.append(row.error)
                return row
            row.seconds = time.monotonic() - started
        row.pages = [pages[s.section_id] for s in row.answer.searched]
        row.cited = [pages[s.section_id] for s in row.answer.cited]
        return row

    return list(await asyncio.gather(*(one(q) for q in data["questions"])))


def show(value: list[list]) -> str:
    return ", ".join(f"{c} p{n}" for c, n in value) or "-"


def report(rows: list[Row], s: dict, title: str, prices: tuple[float, float] | None) -> str:
    def mark(ok: bool) -> str:
        return "met" if ok else "MISSED"

    lines = [
        f"# Chatbot test: {title}", "",
        "| Measure | Result | Target |", "|---|---|---|",
        f"| Right page found | {s['right_page']:.0%} | 90%: {mark(s['right_page'] >= PAGE_TARGET)} |",
        f"| Declined when not in the notes | {s['declined']:.0%} | 95%: {mark(s['declined'] >= DECLINE_TARGET)} |",
        f"| Answer time, 95% within | {s['p95_seconds']:.1f} s | 15 s: {mark(s['p95_seconds'] <= P95_SECONDS)} |",
        f"| Answered from the right page with the expected words | {s['right_answer']:.0%} | for information |",
        f"| Failed requests | {s['errors']} | for information |",
        f"| Tokens | {s['input_tokens']:,} in, {s['output_tokens']:,} out | |",
    ]
    if prices:
        cost = (s["input_tokens"] * prices[0] + s["output_tokens"] * prices[1]) / 1e6
        lines.append(f"| Cost | ${cost:.4f}, ${cost / len(rows):.5f} per question | |")
    lines += ["", "Read the answers below as well: a program cannot tell whether an explanation is correct.", ""]
    for r in rows:
        a = r.answer
        good = r.right_answer if r.answerable else r.declined
        lines += [
            f"## {r.question['id']}. {r.question['question']}", "",
            f"- Expected: {show(r.question['pages']) if r.answerable else 'not in the notes'}",
            f"- Result: {'OK' if good else 'CHECK'}, {r.error or a.status}, {r.seconds:.1f} s",
        ]
        if a:
            lines += [f"- Search words: {', '.join(a.terms) or '-'}", f"- Pages found: {show(r.pages)}; cited: {show(r.cited)}"]
            if a.text:
                lines += ["", "> " + a.text.replace("\n", "\n> ")]
        lines.append("")
    return "\n".join(lines)


async def main() -> int:
    p = argparse.ArgumentParser(description="Score the course chatbot on 50 questions.")
    p.add_argument("--search-only", action="store_true", help="free: score the search with the question's own words, no AI")
    p.add_argument("--provider", choices=list(KEY_PROVIDERS))
    p.add_argument("--model")
    p.add_argument("--whole", action="store_true", help="send all the notes instead of searching (small courses)")
    p.add_argument("--limit", type=int, default=0, help="only the first N questions")
    p.add_argument("--input-price", type=float, help="dollars per million input tokens")
    p.add_argument("--output-price", type=float, help="dollars per million output tokens")
    p.add_argument("--yes", action="store_true", help="do not ask before making paid requests")
    args = p.parse_args()
    if not args.search_only and not args.provider:
        p.error("choose --provider, or use --search-only")

    data = json.loads(DATA.read_text(encoding="utf-8"))
    if args.limit > 0:
        data["questions"] = data["questions"][: args.limit]
    provider, title = None, "search only"
    if not args.search_only:
        model = args.model or default_model(args.provider)
        if not model:
            p.error("choose --model")
        calls = len(data["questions"]) * (1 if args.whole else 2)
        print(f"This sends up to {calls} paid requests to {KEY_PROVIDERS[args.provider]} ({model}).")
        if not args.yes and input("Continue? [y/N] ").strip().lower() != "y":
            return 2
        key = os.environ.get("CHATBOT_EVAL_API_KEY") or getpass.getpass("API key (hidden): ")
        try:
            provider = build_provider(args.provider, key, model)
        except ProviderError as exc:
            print(f"FAILED: {exc}")
            return 2
        title = f"{KEY_PROVIDERS[args.provider]} {model}{', all notes sent' if args.whole else ''}"

    url = get_settings().database_url
    if not url.startswith("postgresql"):
        print("FAILED: this test needs PostgreSQL (DATABASE_URL).")
        return 2
    engine = create_async_engine(url)
    try:
        async with AsyncSession(engine) as session:
            rows = await run(data, session, provider, whole=args.whole)
            await session.rollback()  # nothing is kept
    except (SQLAlchemyError, OSError) as exc:
        print(f"FAILED: the database could not be used ({type(exc).__name__}).")
        return 2
    finally:
        await engine.dispose()

    s = score(rows)
    if args.search_only:
        can = [r for r in rows if r.answerable]
        print(f"Right page found without AI: {s['right_page']:.0%} of {len(can)} (the AI step has to raise this to 90%)")
        for r in can:
            if not r.right_page:
                print(f"  missed {r.question['id']:>2} [{r.question['language']}] {r.question['question']}")
        return 0
    prices = (args.input_price, args.output_price) if None not in (args.input_price, args.output_price) else None
    body = report(rows, s, title, prices)
    out = Path("var") / "evals" / f"chatbot-{args.provider}-{re.sub(r'[^A-Za-z0-9.-]+', '_', model)}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(body, encoding="utf-8")
    print(body.split("\nRead the answers")[0])
    if s["errors"]:
        print("First error:", next(r.error for r in rows if r.error))
    print(f"\n{'PASSED' if s['passed'] else 'NOT PASSED'}. Every answer: {out}")
    return 0 if s["passed"] else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

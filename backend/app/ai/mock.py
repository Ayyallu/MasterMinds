"""Deterministic mock provider for tests and local demos (no API cost)."""
from __future__ import annotations

import contextlib
import re

from app.ai.base import GenerationResult, GenerationSpec, QuestionProvider


_BLOOM = ["Remember", "Understand", "Apply", "Analyze", "Evaluate", "Create"]


def _read_paper(user: str) -> list[dict]:
    """US-111: "1. Text [2]", then "a) option" lines and perhaps "Answer: b"."""
    paper = re.search(r"of the paper:\n<<<(.*?)>>>", user, re.S)
    key = dict(re.findall(r"^\s*(\d+)\s*[.)]\s*([a-f])\s*$", user.rsplit("Answer key", 1)[-1], re.M | re.I))
    found: list[dict] = []
    for block in re.split(r"\n(?=\s*\d+\s*[.)])", "\n" + (paper.group(1) if paper else "")):
        head = re.match(r"\s*(\d+)\s*[.)]\s*(.+)", block)
        if not head:
            continue
        options = re.findall(r"^\s*([a-f])\s*\)\s*(.+?)\s*$", block, re.M | re.I)
        stated = re.search(r"^\s*Answer:\s*(\S+)", block, re.M | re.I)
        marks = re.search(r"\[(\d+)\]\s*$", head.group(2))
        answer = stated.group(1) if stated else key.get(head.group(1), "")
        letter = (answer or "a").lower()
        found.append({
            "type": "single_mcq" if options else "short_answer",
            "text": re.sub(r"\s*\[\d+\]\s*$", "", head.group(2)).strip(),
            "options": [{"text": t, "is_correct": x.lower() == letter} for x, t in options],
            "numerical_answer": "", "marks": int(marks.group(1)) if marks else 1, "difficulty": "medium",
            "answer_source": "none" if not options else "paper" if answer else "ai",
            "answer_quote": f"{head.group(1)}. {answer}" if not stated and answer else stated.group(0) if stated else "",
            "model_answer": "", "needs_picture": False,
        })
    return found


def _mark(user: str) -> dict:
    """US-113: a mark for each sentence of the model answer whose words are in the answer."""
    most = int(re.search(r"Maximum marks: (\d+)", user).group(1))
    model, answer = re.search(r"Model answer: <<<(.*?)>>>\nStudent's answer: <<<(.*)>>>", user, re.S).groups()
    points = [p.strip() for p in re.split(r"[.;\n]", model) if p.strip()]
    words = set(re.findall(r"\w+", answer.lower()))
    covered = [p for p in points if {w for w in re.findall(r"\w+", p.lower()) if len(w) > 3} <= words]
    return {"marks": round(most * len(covered) / max(len(points), 1)), "covered": covered,
            "missing": [p for p in points if p not in covered], "check_closely": False}


class MockProvider(QuestionProvider):
    name = "mock"
    model = "mock-1"
    label = "The demo AI"
    billable = False

    # The chatbot's calls (US-63): it looks for the question's own words and
    # quotes the first page, so the flow can be tried without an AI account.
    @contextlib.asynccontextmanager
    async def _client(self):
        yield None

    def output_limit(self, max_tokens: int) -> int:
        return max_tokens

    async def ask_json(self, client, *, system: str, user: str, schema: dict, max_tokens: int, images=()) -> tuple[dict, dict]:
        usage = {"prompt_tokens": 0, "completion_tokens": 0}
        if "questions" in schema["properties"]:
            return {"questions": _read_paper(user)}, usage
        if images:  # US-135: it cannot see
            return {"status": "read", "text": "[Demo] A real AI provider copies the text of this scanned page here."}, usage
        if "covered" in schema["properties"]:
            return _mark(user), usage
        question = user.rsplit("Latest question:", 1)[-1]
        personal = bool(re.search(r"\bmy (marks|results?|attendance|fees)\b", question, re.I))
        if "terms" in schema["properties"]:
            words = [w for w in re.findall(r"\w+", question) if len(w) > 3]
            return {"terms": words[:8], "distress": False, "personal": personal}, usage
        page = re.search(r">>>: <<<(.*?)>>>", user.split("Extracts:\n", 1)[-1], re.S)
        quote = " ".join((page.group(1) or "").split())[:300] if page else ""
        return {"found": bool(quote), "answer": f"[Demo] {quote}", "sources": ["S1"], "distress": False,
                "personal": personal}, usage

    async def generate(self, spec: GenerationSpec) -> GenerationResult:
        topic = (spec.topics[0] if spec.topics else spec.subject) or "general"
        if spec.sources:
            topic = f"{topic} from {spec.sources[0]['label']}"
        candidates: list[dict] = []
        # The seed offsets the numbering, so parts of a mixed request (US-41)
        # do not repeat each other's text.
        start = spec.seed or 0
        codes = [o.split(":", 1)[0].strip() for o in spec.outcomes]
        for i in range(start, start + spec.count):
            item = self._one(spec.question_type, topic, i, spec.difficulty)
            # US-42: cycle through Bloom's levels and the course's outcomes.
            item["bloom"] = _BLOOM[i % len(_BLOOM)]
            if codes:
                item["co"] = codes[i % len(codes)]
            if spec.sources:
                # US-43: say which section each question came from.
                item["source"] = spec.sources[i % len(spec.sources)]["code"]
            candidates.append(item)
        usage = {"prompt_tokens": 0, "completion_tokens": 0, "cost": 0.0}
        return GenerationResult(candidates=candidates, model="mock-1", usage=usage)

    @staticmethod
    def _one(qtype: str, topic: str, i: int, difficulty: str) -> dict:
        base = {"difficulty": difficulty, "marks": 1}
        if qtype == "numerical":
            return {
                **base,
                "type": "numerical",
                "text": f"[AI] Compute value {i} for {topic}",
                "numerical_answer": str(float(i) + 0.5),
                "numerical_tolerance": "0.01",
            }
        if qtype == "true_false":
            return {
                **base,
                "type": "true_false",
                "text": f"[AI] Statement {i} about {topic} is correct.",
                "options": [
                    {"text": "True", "is_correct": i % 2 == 0},
                    {"text": "False", "is_correct": i % 2 == 1},
                ],
            }
        if qtype == "multi_mcq":
            return {
                **base,
                "type": "multi_mcq",
                "text": f"[AI] Select all that apply for {topic} ({i})",
                "options": [
                    {"text": f"Opt A{i}", "is_correct": True},
                    {"text": f"Opt B{i}", "is_correct": True},
                    {"text": f"Opt C{i}", "is_correct": False},
                    {"text": f"Opt D{i}", "is_correct": False},
                ],
            }
        # default: single_mcq
        return {
            **base,
            "type": "single_mcq",
            "text": f"[AI] Question {i} about {topic}",
            "options": [
                {"text": f"Choice A{i}", "is_correct": True},
                {"text": f"Choice B{i}", "is_correct": False},
                {"text": f"Choice C{i}", "is_correct": False},
                {"text": f"Choice D{i}", "is_correct": False},
            ],
        }

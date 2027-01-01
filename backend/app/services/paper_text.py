"""US-111: the text of a question paper (.docx or text PDF), and finding
questions in it again. The file is untrusted: its unpacked size is limited and
defusedxml refuses XML entities. Only text is read, never macros or links."""
from __future__ import annotations

import io
import re
import unicodedata
import zipfile
from collections import defaultdict

from app.parsing import MAX_XML
from app.services.auth_service import AuthError

MAX_CHARS = 60_000
PART_CHARS = 8_000
KEY_CHARS = 4_000
PICTURE = "[picture]"

TYPE_MSG = "Upload a Word file (.docx) or a PDF"
OLD_WORD_MSG = "This is an old Word file (.doc) or it is password-protected. Save it as .docx without a password."
UNREADABLE_MSG = "This file can't be read (it may be damaged)"
NO_TEXT_MSG = (
    "No text could be read from this paper (it may be a scan or a photo). Nothing was sent to the AI."
)
TOO_LONG_MSG = (
    f"This paper is too long. Up to {MAX_CHARS:,} characters (about 25 pages) can be read at a time. Split it."
)
_MAX_LABEL = 20    # characters of a list's number pattern, such as "Question %1."
_MAX_START = 1000  # a list that says it starts later than this starts at 1

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"


def _roman(n: int) -> str:
    out = ""
    for value, sign in ((10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
        while n >= value:
            out, n = out + sign, n - value
    return out


class _Numbers:
    """Word keeps the numbers of a list ("1.", "a)") out of the text."""

    def __init__(self, numbering) -> None:
        levels: dict[str, dict[str, tuple[str, str, int]]] = {}
        self._lists: dict[str, dict[str, tuple[str, str, int]]] = {}
        self._count: dict[tuple[str, int], int] = defaultdict(int)
        if numbering is None:
            return
        for a in numbering.iter(f"{_W}abstractNum"):
            levels[a.get(f"{_W}abstractNumId", "")] = {
                lvl.get(f"{_W}ilvl", "0"): (
                    self._val(lvl, "numFmt", "decimal"), self._val(lvl, "lvlText", "%1.")[:_MAX_LABEL],
                    self._start(self._val(lvl, "start", "1")),
                )
                for lvl in a.iter(f"{_W}lvl")
            }
        for n in numbering.iter(f"{_W}num"):
            self._lists[n.get(f"{_W}numId", "")] = levels.get(self._val(n, "abstractNumId", ""), {})

    @staticmethod
    def _start(value: str) -> int:
        number = int(value) if value.isdecimal() and len(value) <= 4 else 1
        return number if number <= _MAX_START else 1

    @staticmethod
    def _val(node, name: str, default: str) -> str:
        child = node.find(f"{_W}{name}")
        return child.get(f"{_W}val", default) if child is not None else default

    def label(self, paragraph) -> str:
        num = paragraph.find(f"{_W}pPr/{_W}numPr")
        if num is None:
            return ""
        list_id, level = self._val(num, "numId", ""), self._val(num, "ilvl", "0")
        fmt, pattern, start = self._lists.get(list_id, {}).get(level, ("", "", 1))
        if not fmt or fmt in ("bullet", "none"):
            return ""
        depth = int(level)
        self._count[list_id, depth] += 1
        for key in [k for k in self._count if k[0] == list_id and k[1] > depth]:
            del self._count[key]
        n = self._count[list_id, depth] + start - 1
        text = {
            "lowerLetter": chr(96 + (n - 1) % 26 + 1), "upperLetter": chr(64 + (n - 1) % 26 + 1),
            "lowerRoman": _roman(n), "upperRoman": _roman(n).upper(),
        }.get(fmt, str(n))
        return re.sub(
            r"%(\d)",
            lambda m: text if int(m[1]) == depth + 1 else str(self._count.get((list_id, int(m[1]) - 1), 1)),
            pattern,
        ) + " "


def _inline(node) -> str:
    """The text of a paragraph, with ^ and _ for raised and lowered text."""
    out: list[str] = []

    def walk(el) -> None:
        tag = el.tag
        if tag in (_FALLBACK, f"{_W}pPr", f"{_W}instrText", f"{_W}delText"):
            return
        if tag in (f"{_W}t", f"{_M}t"):
            out.append(el.text or "")
        elif tag == f"{_W}tab":
            out.append("\t")
        elif tag in (f"{_W}br", f"{_W}cr"):
            out.append("\n")
        elif tag in (f"{_W}drawing", f"{_W}pict", f"{_W}object"):
            size = len(out)
            for child in el:
                walk(child)
            if not "".join(out[size:]).strip():  # a text box has text; a picture has none
                out.append(f" {PICTURE} ")
        elif tag == f"{_W}r":
            align = el.find(f"{_W}rPr/{_W}vertAlign")
            sign = {"superscript": "^", "subscript": "_"}.get(align.get(f"{_W}val", "") if align is not None else "", "")
            size = len(out)
            for child in el:
                walk(child)
            if sign and "".join(out[size:]).strip():
                out.insert(size, sign)
        else:
            for child in el:
                walk(child)

    walk(node)
    return "".join(out)


def _docx(data: bytes) -> str:
    from defusedxml.ElementTree import fromstring

    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = set(z.namelist())
            if "word/document.xml" not in names:
                raise AuthError(TYPE_MSG, 422)
            read = ["word/document.xml", *({"word/numbering.xml"} & names)]
            if sum(z.getinfo(name).file_size for name in read) > MAX_XML:
                raise AuthError(TOO_LONG_MSG, 422)
            body = fromstring(z.read("word/document.xml"))
            numbers = _Numbers(fromstring(z.read("word/numbering.xml")) if "word/numbering.xml" in names else None)
        lines: list[str] = []
        size = 0

        def add(line: str) -> None:
            # Tables inside tables repeat their text, so the file's size is no limit.
            nonlocal size
            size += len(line) + 1
            if size > 4 * MAX_CHARS:
                raise AuthError(TOO_LONG_MSG, 422)
            lines.append(line)

        def blocks(parent) -> None:
            for el in parent:
                if el.tag == f"{_W}p":
                    add(numbers.label(el) + _inline(el))
                elif el.tag == f"{_W}tbl":
                    for row in el.iter(f"{_W}tr"):
                        add("\t".join(
                            " ".join(numbers.label(p) + _inline(p) for p in cell.iter(f"{_W}p")).strip()
                            for cell in row.findall(f"{_W}tc")
                        ))
                else:
                    blocks(el)

        blocks(body)
        return "\n".join(lines)
    except AuthError:
        raise
    except Exception as exc:  # a damaged file fails in many ways
        raise AuthError(UNREADABLE_MSG, 422) from exc


def _pdf(data: bytes) -> str:
    from pypdf import PdfReader

    from app.services.syllabus_service import UNREADABLE_PDF_MSG

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise AuthError(UNREADABLE_PDF_MSG, 422)
        out, size = [], 0
        for page in reader.pages:
            out.append(page.extract_text() or "")
            size += len(out[-1])
            if size > 2 * MAX_CHARS:
                raise AuthError(TOO_LONG_MSG, 422)
        return "\n".join(out)
    except AuthError:
        raise
    except Exception as exc:
        raise AuthError(UNREADABLE_PDF_MSG, 422) from exc


def read_paper(data: bytes) -> str:
    """The type is decided from the bytes, not from the name."""
    if data[:4] == b"PK\x03\x04":
        text = _docx(data)
    elif data[:5] == b"%PDF-":
        text = _pdf(data)
    elif data[:4] == b"\xd0\xcf\x11\xe0":
        raise AuthError(OLD_WORD_MSG, 422)
    else:
        raise AuthError(TYPE_MSG, 422)
    text = unicodedata.normalize("NFC", text.replace("\xa0", " ").replace("\r", "\n"))
    text = "".join(ch for ch in text if ch in "\n\t" or ch.isprintable() or unicodedata.category(ch) == "Cf")
    text = re.sub(r"[ \t]*\n\s*\n\s*", "\n\n", re.sub(r"[ \t]{2,}", "  ", text)).strip()
    if sum(ch.isalnum() for ch in text.replace(PICTURE, "")) < 40:
        raise AuthError(NO_TEXT_MSG, 422)
    if len(text) > MAX_CHARS:
        raise AuthError(TOO_LONG_MSG, 422)
    return text


_START = re.compile(r"^\s*(?:q(?:uestion)?\s*[.:]?\s*)?\d{1,3}\s*[.):]", re.I | re.M)
_KEY = re.compile(r"^\W*(?:answer\s*key|answers?|key|solutions?|scheme\s+of\s+(?:valuation|evaluation))\W*$", re.I | re.M)
_ANSWER_WORDS = re.compile(r"\b(?:ans(?:wers?)?|key|solutions?|correct\s+option)\b|[✓✔]", re.I)


def split_parts(text: str) -> tuple[list[str], str]:
    """(parts that end between two questions, the answer key at the end)."""
    key = ""
    for m in _KEY.finditer(text):
        if m.start() > len(text) // 3:
            key, text = text[m.start():][:KEY_CHARS], text[:m.start()]
            break
    parts = []
    while len(text) > PART_CHARS:
        starts = [m.start() for m in _START.finditer(text, PART_CHARS // 3, PART_CHARS)]
        cut = starts[-1] if starts else (text.rfind("\n", 1, PART_CHARS) + 1 or PART_CHARS)
        parts.append(text[:cut])
        text = text[cut:]
    parts.append(text)
    return [p for p in parts if p.strip()], key


def has_answers(text: str) -> bool:
    return bool(_ANSWER_WORDS.search(text))


def _letters(text: str) -> tuple[str, list[int]]:
    """Letters and digits in lower case, with where each one is in ``text``."""
    out, at = [], []
    for i, ch in enumerate(text):
        if ch.isalnum() or unicodedata.category(ch)[0] == "M":
            low = ch.lower()
            out.append(low)
            at += [i] * len(low)
    return "".join(out), at


class PaperIndex:
    """Finds the AI's questions in the paper's own text."""

    def __init__(self, text: str) -> None:
        self._text = text
        self._norm, self._at = _letters(text)

    def has(self, piece: str) -> bool:
        norm, _ = _letters(unicodedata.normalize("NFC", piece).replace(PICTURE, ""))
        return bool(norm) and norm in self._norm

    def find(self, piece: str) -> int | None:
        """Where a question starts, from its first words."""
        norm, _ = _letters(unicodedata.normalize("NFC", piece).replace(PICTURE, ""))
        for length in (60, 30, 16):
            if len(norm) >= min(length, 16):
                hit = self._norm.find(norm[:length])
                if hit >= 0:
                    return self._at[hit]
        return None

    def excerpts(self, pieces: list[str], limit: int = 1500) -> list[str]:
        """The original text of each question: up to where the next one begins."""
        starts = [self.find(p) for p in pieces]
        known = sorted(s for s in starts if s is not None)
        out = []
        for start in starts:
            if start is None:
                out.append("")
                continue
            line = self._text.rfind("\n", 0, start) + 1  # with its number
            begin = line if start - line < 20 else start
            after = next((s for s in known if s > start), len(self._text))
            end = self._text.rfind("\n", begin, after) if after < len(self._text) else after
            out.append(self._text[begin:max(end, begin + 1)].strip()[:limit])
        return out

"""US-128: one exam as a calendar entry (iCalendar, RFC 5545)."""
from __future__ import annotations

from datetime import datetime, timezone

_ESCAPED = str.maketrans({"\\": "\\\\", ";": "\\;", ",": "\\,", "\n": "\\n", "\r": None})


def _utc(when: datetime) -> str:
    when = when if when.tzinfo else when.replace(tzinfo=timezone.utc)
    return when.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _fold(line: str) -> str:
    """At most 75 bytes a line; the next one starts with a space."""
    out, size = [], 0
    for ch in line:
        n = len(ch.encode())
        if size + n > 75:
            out.append("\r\n ")
            size = 1
        out.append(ch)
        size += n
    return "".join(out)


def entry(*, exam_id: int, title: str, course: str | None, start: datetime, end: datetime, url: str,
          now: datetime | None = None) -> str:
    """The same exam always has the same UID, and a later copy a higher
    SEQUENCE, so that adding it again replaces the first where the calendar app can."""
    now = now or datetime.now(timezone.utc)
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//MasterMinds//Exams//EN", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
        "BEGIN:VEVENT", f"UID:exam-{exam_id}@masterminds", f"SEQUENCE:{int(now.timestamp()) // 60}",
        f"DTSTAMP:{_utc(now)}", f"DTSTART:{_utc(start)}", f"DTEND:{_utc(end)}",
        f"SUMMARY:{title.translate(_ESCAPED)}",
        f"DESCRIPTION:{chr(10).join(p for p in (course, url) if p).translate(_ESCAPED)}",
        f"URL:{url}", "END:VEVENT", "END:VCALENDAR",
    ]
    return "".join(_fold(line) + "\r\n" for line in lines)

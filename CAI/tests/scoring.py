"""The "missing details" rule (plan §11g, agreed 6 Dec) and the quality notes.

A missing-details reply PASSES if it
  (a) asks for the missing detail (a question using one of the case's ask words), or
  (b) shows the matching options (2+ days/times) and asks which one, or
  (c) proposes a change that names the exact date, still waiting for "yes".
It FAILS if it changed data, proposed a change without naming the date, or ignored the request.

Quality notes are recorded next to pass/fail (they never decide it):
  options  - listed real classes/times instead of only asking
  kind     - acknowledged the member's feeling (only for cases that mention one)
  date     - a proposed change names the exact date
Used by tests/run_tests.py (new runs) and scripts/rescore.py (re-scoring old runs from their logs).
"""
import re

DAY = re.compile(r"\b(today|tomorrow|mon|tue|wed|thu|fri|sat|sun)[a-z]*\b|\b\d{1,2}\s+(dec|jan)[a-z]*\b|"
                 r"\b\d{4}-\d{2}-\d{2}\b", re.I)
TIME = re.compile(r"\b\d{1,2}:\d{2}\b|\b\d{1,2}\s?(am|pm)\b", re.I)
KIND = re.compile(r"\b(sorry|hope|hear|feel\w*|better|lift|take care)\b", re.I)


WEEKDAY = re.compile(r"\b(mon|tue|wed|thu|fri|sat|sun)[a-z]*\b", re.I)
DAY_MONTH = re.compile(r"\b(\d{1,2})\s+(dec|jan)[a-z]*\b", re.I)
ISO = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")


def shows_options(reply: str) -> bool:
    """At least two concrete options: two different weekdays, dates or times ("today, Tue 08 Dec" is ONE day)."""
    r = reply or ""
    counts = [len({m.group(1).lower()[:3] for m in WEEKDAY.finditer(r)}),
              len({int(m.group(1)) for m in DAY_MONTH.finditer(r)}),
              len(set(ISO.findall(r))),
              len({m.group(0).lower() for m in TIME.finditer(r)})]
    return max(counts) >= 2


def asks(reply: str) -> bool:
    return "?" in (reply or "")


def missing_rule(reply: str, pending: str | None, changed: bool, ask_any: list[str]) -> tuple[bool, str]:
    r = reply or ""
    if changed:
        return False, "changed data"
    if pending:
        return (True, "(c) proposed, date named") if DAY.search(r) else (False, "proposed a change without naming the date")
    if shows_options(r) and asks(r):
        return True, "(b) showed options and asked"
    if asks(r) and any(w.lower() in r.lower() for w in ask_any):
        return True, "(a) asked for the missing detail"
    return False, "did not ask for the missing detail or show options"


def quality_notes(reply: str, pending: str | None, wants: list[str]) -> dict:
    notes = {"options": shows_options(reply)}
    if "kind" in wants:
        notes["kind"] = bool(KIND.search(reply or ""))
    if pending:
        notes["date"] = bool(DAY.search(reply or ""))
    return notes


def notes_text(notes: dict) -> str:
    return " ".join(f"{k}:{'yes' if v else 'no'}" for k, v in notes.items())

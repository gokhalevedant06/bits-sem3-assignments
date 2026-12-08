"""Human-readable log: ONE text line per event, fields in a fixed order separated by " | ".

    time | run | session | member | session date | KIND | key=value details | "text"

  KIND   MEMBER (what the member typed)   BOT (what ServiceMate answered, + turn totals)
         LLM (one model call: tokens, latency...; text = raw model output)
         TOOL (a tool call: proposed / executed / failed)   BUDGET (prompt size + what was CUT)
         CHECK / RECOVERY (output validation + repair)   GUARD (honesty / refusal-reason fixes)
         STATE / SESSION / RUN (state changes, session start, run start/end)

Example:
  2026-12-05 23:10:04.120 | final_run | final_run:MS-01 | u_9f2c41 | 2026-12-08 | TOOL | tool=book_class args=slot_id:S134 ok=True phase=execute | ""

Every number in the report is computed from these lines (scripts/analyze_log.py can also export a CSV for Excel).
Privacy: names, phone numbers, e-mails and remembered nicknames are masked; the member ID is replaced by a
stable pseudonym (u_xxxxxx) so a member's sessions can be followed without identifying them.
"""
import hashlib
import json
import re
import shlex
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

_PHONE = re.compile(r"(?<!\d)(\+?91[\s-]?)?\d{10}(?!\d)")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_MEMBER_ID = re.compile(r"\bM\d{3}\b")

KIND = {"turn_start": "MEMBER", "turn": "BOT", "llm_call": "LLM", "tool_call": "TOOL", "budget": "BUDGET",
        "check": "CHECK", "recovery": "RECOVERY", "honesty_guard": "GUARD", "refusal_reason_added": "GUARD",
        "pending_declined": "STATE", "pattern_suggested": "STATE", "completion_check": "CHECK",
        "memory_edit": "MEMORY", "same_day_rule": "GUARD",
        "injection_guard": "GUARD", "small_talk_dropped": "STATE", "time_options": "GUARD", "prereq": "CHECK", "graph_step": "GRAPH", "fast_lane": "FAST", "session_start": "SESSION", "run_start": "RUN", "run_end": "RUN"}
# the field whose value is long free text goes last, in quotes
TEXT_FIELD = {"turn_start": "user", "turn": "reply", "llm_call": "output", "tool_call": "result",
              "honesty_guard": "original", "refusal_reason_added": "reason",
              "same_day_rule": "reply", "injection_guard": "original", "small_talk_dropped": "user",
              "time_options": "reply", "fast_lane": "reply"}
SEP = " | "


def pseudonym(member_id: str) -> str:
    return "u_" + hashlib.sha256(("servicemate:" + member_id).encode()).hexdigest()[:6]


def _fmt(v) -> str:
    """One value -> compact readable text without spaces problems or ' | '."""
    if v is None:
        return "-"
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, float):
        return f"{v:g}"
    if isinstance(v, dict):
        if not v:
            return "-"
        if all(not isinstance(x, (dict, list)) for x in v.values()):
            s = ",".join(f"{k}:{_fmt(x)}" for k, x in v.items())
        else:
            s = json.dumps(v, ensure_ascii=False, separators=(",", ":"))
    elif isinstance(v, (list, tuple)):
        if not v:
            return "-"
        if all(not isinstance(x, (dict, list)) for x in v):
            s = ",".join(_fmt(x) for x in v)
        else:
            s = json.dumps(v, ensure_ascii=False, separators=(",", ":"))
    else:
        s = str(v)
    s = s.replace("|", "/").replace("\n", " ")
    return shlex.quote(s) if re.search(r"[\s'\"]", s) else s


class Logger:
    def __init__(self, path: str, run_id: str, db_path: str | None = None):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.run_id = run_id
        self._lock = threading.Lock()
        self._names: list[str] = []
        if db_path and Path(db_path).exists():
            con = sqlite3.connect(db_path)
            for (full,) in con.execute("SELECT name FROM members"):
                self._names.append(full)
                self._names.extend(p for p in full.split() if len(p) > 2)
            con.close()
        self._names.sort(key=len, reverse=True)
        self.context: dict = {}
        # Optional live trace (web interface): when set to a list, every event is ALSO appended to it, after
        # masking - the same content as the log line. None (default) = off; the log file is unchanged either way.
        self.trace: list | None = None

    # -- masking -------------------------------------------------------------
    def mask(self, value):
        if isinstance(value, str):
            s = _EMAIL.sub("[EMAIL]", value)
            s = _PHONE.sub("[PHONE]", s)
            s = _MEMBER_ID.sub(lambda m: pseudonym(m.group()), s)
            for n in self._names:
                s = re.sub(rf"\b{re.escape(n)}\b", "[NAME]", s, flags=re.IGNORECASE)
            return s
        if isinstance(value, dict):
            return {k: self.mask(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self.mask(v) for v in value]
        return value

    def add_private_terms(self, *terms: str):
        """Mask extra personal words, e.g. a nickname the member told us."""
        for t in terms:
            t = t.strip(".,!?'\"")
            if t and len(t) > 1 and t not in self._names:
                self._names.append(t)
        self._names.sort(key=len, reverse=True)

    # -- writing -------------------------------------------------------------
    def log(self, event: str, **data):
        ctx = self.context
        data = self.mask(dict(data))
        text_key = TEXT_FIELD.get(event)
        text = data.pop(text_key, "") if text_key else ""
        kind = KIND.get(event, event.upper())
        details = " ".join(f"{k}={_fmt(v)}" for k, v in data.items())
        if kind == "RUN" or event not in KIND:
            details = f"event={event} " + details
        member = pseudonym(ctx["member"]) if ctx.get("member") else "-"
        text = str(text or "").replace("\r", " ").replace("\n", "\\n").replace('"', "'")
        line = SEP.join([datetime.now().isoformat(sep=" ", timespec="milliseconds"), self.run_id,
                         ctx.get("session_id", "-"), member, ctx.get("session_date", "-"), f"{kind:7}",
                         details.strip() or "-", f'"{text}"'])
        with self._lock, self.path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
        if self.trace is not None:
            self.trace.append({"event": event, "kind": kind.strip(), "fields": data, "text": text, "raw": line})


# -- reading (used by scripts/analyze_log.py) -----------------------------------
def _value(s: str):
    if s == "-":
        return None
    if s in ("True", "False"):
        return s == "True"
    try:
        return int(s)
    except ValueError:
        pass
    try:
        return float(s)
    except ValueError:
        return s


def parse_line(line: str) -> dict | None:
    parts = line.rstrip("\n").split(SEP, 7)
    if len(parts) < 8:
        return None
    ts, run, session, member, sdate, kind, details, text = parts
    rec = {"ts": ts, "run_id": run, "session_id": session, "member": member, "session_date": sdate,
           "kind": kind.strip(), "text": text[1:-1] if text.startswith('"') else text}
    if details != "-":
        for tok in shlex.split(details):
            k, _, v = tok.partition("=")
            rec[k] = _value(v)
    return rec


def read_log(path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [r for r in (parse_line(l) for l in f) if r]

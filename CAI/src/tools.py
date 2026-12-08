"""Tools = plain Python functions the LLM can ask for. The LLM never touches the database:
it proposes {"tool": ..., "args": ...}; the manager validates and runs it here.

Safety is enforced HERE, in code, not in the prompt:
  * member_id is never an argument - it comes from the login, so a member can only touch their own data
  * every argument is type/format checked (validate_args)
  * business rules (plan limits, premium classes, capacity, past slots, freeze length) are checked
    BEFORE we even ask the member to confirm (check_* functions)
  * tools that change data run only after the member said "yes" (manager.py) and use a
    request_key + unique DB indexes, so a repeated "yes" cannot create a duplicate change.
"""
import difflib
import json
import random
import re
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta


class ToolError(Exception):
    """A business-rule or input problem: the member should be told why."""


class ToolUnavailable(Exception):
    """The back-end itself failed (timeout, DB locked ...)."""


@dataclass
class Ctx:
    con: sqlite3.Connection
    member_id: str
    today: date
    now: datetime | None = None    # current date+time; None = date only (no "already started" check)


# ----------------------------------------------------------------------------- helpers
def _date(v, name="date") -> date:
    try:
        return datetime.strptime(str(v), "%Y-%m-%d").date()
    except ValueError:
        raise ToolError(f"{name} must be YYYY-MM-DD, got '{v}'")


def _member(ctx):
    r = ctx.con.execute("SELECT m.*, p.max_bookings_per_week, p.premium_classes_allowed, p.max_freeze_days, "
                        "p.name AS plan_name FROM members m JOIN plans p USING(plan_id) WHERE member_id=?",
                        (ctx.member_id,)).fetchone()
    return dict(r)


def _effective_status(ctx, m) -> str:
    if _date(m["end_date"]) < ctx.today:
        return "expired"
    f = ctx.con.execute("SELECT 1 FROM freezes WHERE member_id=? AND from_date<=? AND to_date>=?",
                        (ctx.member_id, ctx.today.isoformat(), ctx.today.isoformat())).fetchone()
    return "frozen" if (f or m["status"] == "frozen") else m["status"]


def _slot(ctx, slot_id):
    r = ctx.con.execute("SELECT s.*, c.is_premium, "
                        "(SELECT COUNT(*) FROM bookings b WHERE b.slot_id=s.slot_id AND b.status='booked') AS taken "
                        "FROM class_slots s JOIN class_types c USING(class_type) WHERE slot_id=?",
                        (str(slot_id).upper(),)).fetchone()
    if not r:
        raise ToolError(f"There is no class with id {slot_id}. Use view_schedule to find the right id.")
    return dict(r)


def slot_start(s) -> datetime:
    return datetime.strptime(f"{s['date']} {s['start_time']}", "%Y-%m-%d %H:%M")


def _fmt_slot(s) -> str:
    d = _date(s["date"])
    return f"{s['class_type']} on {d.strftime('%a %d %b')} at {s['start_time']} ({s['room']}, trainer {s['trainer']})"


def _next_id(ctx, table, col, prefix):
    n = ctx.con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] + 1
    while ctx.con.execute(f"SELECT 1 FROM {table} WHERE {col}=?", (f"{prefix}{n:03d}",)).fetchone():
        n += 1
    return f"{prefix}{n:03d}"


# ----------------------------------------------------------------------------- read tools
def class_type_name(ctx, text: str | None) -> str | None:
    """Map what the member typed to a real class type: 'zoomba' -> ZUMBA, 'Cross fit' -> CROSSFIT (6 Dec)."""
    if not text:
        return None
    known = [r[0] for r in ctx.con.execute("SELECT class_type FROM class_types")]
    t = re.sub(r"[^A-Z]", "", str(text).upper())
    if t in known:
        return t
    t = t[:-1] if t.endswith("S") and t[:-1] in known else t      # "zumbas"
    m = difflib.get_close_matches(t, known, n=1, cutoff=0.6)
    return m[0] if m else str(text).upper()


def view_schedule(ctx, date: str | None = None, class_type: str | None = None):
    typed, class_type = class_type, class_type_name(ctx, class_type)
    note = {"note": f"'{typed}' read as {class_type}"} if typed and class_type != str(typed).upper() else {}
    if not date:
        # No date but a class: the next 7 days of that class (e.g. "I need zumba classes")
        if not class_type:
            raise ToolError("Give a date or a class type.")
        end = ctx.today + timedelta(days=7)
        rows = ctx.con.execute(
            "SELECT s.slot_id, s.date, s.start_time, s.room, s.trainer, s.capacity, c.is_premium, "
            "(SELECT COUNT(*) FROM bookings b WHERE b.slot_id=s.slot_id AND b.status='booked') AS taken "
            "FROM class_slots s JOIN class_types c USING(class_type) WHERE s.class_type=? AND s.date>=? AND s.date<? "
            "ORDER BY s.date, s.start_time", (class_type, ctx.today.isoformat(), end.isoformat())).fetchall()
        return {"class": class_type, "next_7_days": [
            {"slot_id": r["slot_id"], "date": r["date"], "weekday": _date(r["date"]).strftime("%A"), "time": r["start_time"],
             "trainer": r["trainer"], "spots_left": r["capacity"] - r["taken"], "premium": bool(r["is_premium"])}
            for r in rows], **(note or {}), **({} if rows else {"note": f"No {class_type} classes in the next 7 days."})}
    d = _date(date)
    q = ("SELECT s.slot_id, s.class_type, s.start_time, s.room, s.trainer, s.capacity, c.is_premium, "
         "(SELECT COUNT(*) FROM bookings b WHERE b.slot_id=s.slot_id AND b.status='booked') AS taken "
         "FROM class_slots s JOIN class_types c USING(class_type) WHERE s.date=?")
    params = [d.isoformat()]
    if class_type:
        q += " AND s.class_type=?"
        params.append(class_type.upper())
    rows = ctx.con.execute(q + " ORDER BY s.start_time", params).fetchall()
    if not rows:
        return {"date": d.isoformat(), "weekday": d.strftime("%A"), "classes": [],
                "note": "No classes found for that day/class type."}
    return {**note, "date": d.isoformat(), "weekday": d.strftime("%A"), "in_past": d < ctx.today,
            "classes": [{"slot_id": r["slot_id"], "class": r["class_type"], "time": r["start_time"],
                         "room": r["room"], "trainer": r["trainer"],
                         "spots_left": r["capacity"] - r["taken"], "premium": bool(r["is_premium"])}
                        for r in rows]}


def get_my_membership(ctx):
    m = _member(ctx)
    week_start = ctx.today - timedelta(days=ctx.today.weekday())
    used = _bookings_in_week(ctx, week_start)
    fr = ctx.con.execute("SELECT from_date, to_date FROM freezes WHERE member_id=? AND to_date>=? ORDER BY from_date",
                         (ctx.member_id, ctx.today.isoformat())).fetchall()
    return {"plan": m["plan_name"], "status": _effective_status(ctx, m), "valid_until": m["end_date"],
            "bookings_per_week_allowed": m["max_bookings_per_week"], "booked_this_week": used,
            "premium_classes_allowed": bool(m["premium_classes_allowed"]),
            "max_freeze_days": m["max_freeze_days"],
            "freezes": [dict(f) for f in fr]}


def get_my_bookings(ctx, include_past: bool = False):
    """Upcoming active bookings; with include_past=true the full history (past + cancelled) - this is where
    'important past events' come from."""
    q = ("SELECT b.booking_id, s.slot_id, s.class_type, s.date, s.start_time, s.room, b.status FROM bookings b "
         "JOIN class_slots s USING(slot_id) WHERE b.member_id=?")
    params = [ctx.member_id]
    if not include_past:
        q += " AND b.status='booked' AND s.date>=?"
        params.append(ctx.today.isoformat())
    rows = ctx.con.execute(q + " ORDER BY s.date, s.start_time", params).fetchall()
    return {"bookings": [{**dict(r), "weekday": _date(r["date"]).strftime("%a")} for r in rows]}


def _bookings_in_week(ctx, week_start: date) -> int:
    return ctx.con.execute(
        "SELECT COUNT(*) FROM bookings b JOIN class_slots s USING(slot_id) "
        "WHERE b.member_id=? AND b.status='booked' AND s.date BETWEEN ? AND ?",
        (ctx.member_id, week_start.isoformat(), (week_start + timedelta(days=6)).isoformat())).fetchone()[0]


# ----------------------------------------------------------------------------- change tools
# Each change tool has check_<name> (read-only, raises ToolError, returns a human summary for the
# confirmation question) and <name> (does the change; only called after "yes").

def check_book_class(ctx, slot_id):
    m = _member(ctx)
    s = _slot(ctx, slot_id)
    status = _effective_status(ctx, m)
    sd = _date(s["date"])
    if status != "active":
        raise ToolError(f"Your membership is {status}, so new classes can't be booked.")
    if sd < ctx.today:
        raise ToolError(f"That class ({_fmt_slot(s)}) is in the past.")
    if ctx.now and slot_start(s) <= ctx.now:
        raise ToolError(f"That class ({_fmt_slot(s)}) has already started.")
    if sd > _date(m["end_date"]):
        raise ToolError("That class is after your membership ends.")
    if s["is_premium"] and not m["premium_classes_allowed"]:
        raise ToolError(f"{s['class_type']} is a premium class; your {m['plan_name']} plan doesn't include premium classes (Gold does).")
    if ctx.con.execute("SELECT 1 FROM bookings WHERE member_id=? AND slot_id=? AND status='booked'",
                       (ctx.member_id, s["slot_id"])).fetchone():
        raise ToolError(f"You are already booked for {_fmt_slot(s)}.")
    if s["taken"] >= s["capacity"]:
        raise ToolError(f"{_fmt_slot(s)} is full.")
    week_start = sd - timedelta(days=sd.weekday())
    if _bookings_in_week(ctx, week_start) >= m["max_bookings_per_week"]:
        raise ToolError(f"Your {m['plan_name']} plan allows {m['max_bookings_per_week']} bookings per week and that week is already full.")
    return f"Book {_fmt_slot(s)}"


def book_class(ctx, slot_id, request_key):
    check_book_class(ctx, slot_id)
    s = _slot(ctx, slot_id)
    bid = _next_id(ctx, "bookings", "booking_id", "B")
    ctx.con.execute("INSERT INTO bookings VALUES (?,?,?,?,?,?)",
                    (bid, ctx.member_id, s["slot_id"], "booked", datetime.now().isoformat(timespec="seconds"), request_key))
    return {"booked": True, "booking_id": bid, "class": _fmt_slot(s)}


def _own_booking(ctx, booking_id):
    r = ctx.con.execute("SELECT b.*, s.date FROM bookings b JOIN class_slots s USING(slot_id) WHERE booking_id=?",
                        (str(booking_id).upper(),)).fetchone()
    # Same message whether it doesn't exist or belongs to someone else: we don't reveal others' records.
    if not r or r["member_id"] != ctx.member_id:
        raise ToolError(f"I can't find a booking {booking_id} on your account. Use get_my_bookings to see yours.")
    return dict(r)


def check_cancel_booking(ctx, booking_id):
    b = _own_booking(ctx, booking_id)
    if b["status"] != "booked":
        raise ToolError(f"Booking {b['booking_id']} is already cancelled.")
    if _date(b["date"]) < ctx.today:
        raise ToolError("That class has already happened.")
    return f"Cancel booking {b['booking_id']}: {_fmt_slot(_slot(ctx, b['slot_id']))}"


def cancel_booking(ctx, booking_id, request_key):
    check_cancel_booking(ctx, booking_id)
    bid = str(booking_id).upper()
    ctx.con.execute("UPDATE bookings SET status='cancelled' WHERE booking_id=? AND member_id=?", (bid, ctx.member_id))
    return {"cancelled": True, "booking_id": bid}


def check_freeze_membership(ctx, from_date, to_date):
    m = _member(ctx)
    f, t = _date(from_date, "from_date"), _date(to_date, "to_date")
    status = _effective_status(ctx, m)
    if status == "expired":
        raise ToolError("Your membership has expired, so it can't be frozen.")
    if f < ctx.today:
        raise ToolError("A freeze can't start in the past.")
    if t < f:
        raise ToolError("The freeze end date is before the start date.")
    days = (t - f).days + 1
    if days > m["max_freeze_days"]:
        raise ToolError(f"Your {m['plan_name']} plan allows at most {m['max_freeze_days']} freeze days; you asked for {days}.")
    if ctx.con.execute("SELECT 1 FROM freezes WHERE member_id=? AND NOT (to_date<? OR from_date>?)",
                       (ctx.member_id, f.isoformat(), t.isoformat())).fetchone():
        raise ToolError("You already have a freeze overlapping those dates.")
    clash = ctx.con.execute("SELECT COUNT(*) FROM bookings b JOIN class_slots s USING(slot_id) WHERE b.member_id=? "
                            "AND b.status='booked' AND s.date BETWEEN ? AND ?",
                            (ctx.member_id, f.isoformat(), t.isoformat())).fetchone()[0]
    note = f" (note: {clash} booked class(es) in that period will stay booked - cancel them separately if needed)" if clash else ""
    return f"Freeze your membership from {f.strftime('%a %d %b')} to {t.strftime('%a %d %b')} ({days} days){note}"


def freeze_membership(ctx, from_date, to_date, request_key):
    check_freeze_membership(ctx, from_date, to_date)
    fid = _next_id(ctx, "freezes", "freeze_id", "F")
    ctx.con.execute("INSERT INTO freezes VALUES (?,?,?,?,?,?)",
                    (fid, ctx.member_id, from_date, to_date, datetime.now().isoformat(timespec="seconds"), request_key))
    return {"frozen": True, "freeze_id": fid, "from": from_date, "to": to_date}


# Memory tools are implemented in memory.py but registered here so the LLM sees one tool list.
# Moods and health details are temporary and sensitive: kept in this chat only, never saved long-term (6 Dec).
MOOD_HEALTH = re.compile(r"\b(feel(s|ing)?|felt|mood|sad|upset|depress\w*|anxi\w*|stress\w*|lonely|angry|tired|"
                         r"sick|ill|unwell|injur\w*|pain|hurt\w*|pregnan\w*|diabet\w*|asthma|blood pressure|"
                         r"medic\w*|surgery|fever)\b", re.I)


def check_save_memory(ctx, topic, text, kind="preference", importance=5):
    if MOOD_HEALTH.search(f"{topic} {text}"):
        raise ToolError("Moods and health details are only kept for this chat, never saved for next time.")
    if kind not in ("preference", "fact", "event"):
        raise ToolError("kind must be preference, fact or event")
    if not str(text).strip():
        raise ToolError("Nothing to remember.")
    return f"Remember for next time: \"{text}\""


# ----------------------------------------------------------------------------- registry
# Compact one-line specs keep the tool list cheap (~250 tokens) - important with a 3,000-token window.
TOOLS = {
    "view_schedule":    {"args": {"date": ("date", False), "class_type": ("str", False)}, "changes": False,
                         "fn": view_schedule, "desc": "classes on a date with slot_id, time, spots_left, premium; class_type without date = its next 7 days"},
    "get_my_membership": {"args": {}, "changes": False, "fn": get_my_membership,
                          "desc": "plan, status, validity, weekly limit/usage, freezes"},
    "get_my_bookings":  {"args": {"include_past": ("bool", False)}, "changes": False, "fn": get_my_bookings,
                         "desc": "member's upcoming bookings with booking_id; include_past=true -> full history incl. cancelled"},
    "book_class":       {"args": {"slot_id": ("str", True)}, "changes": True, "fn": book_class,
                         "check": check_book_class, "desc": "book a class by slot_id (get it from view_schedule first)"},
    "cancel_booking":   {"args": {"booking_id": ("str", True)}, "changes": True, "fn": cancel_booking,
                         "check": check_cancel_booking, "desc": "cancel by booking_id (get it from get_my_bookings first)"},
    "freeze_membership": {"args": {"from_date": ("date", True), "to_date": ("date", True)}, "changes": True,
                          "fn": freeze_membership, "check": check_freeze_membership,
                          "desc": "pause membership between two dates"},
    "save_memory":      {"args": {"topic": ("str", True), "text": ("str", True), "kind": ("str", False),
                                  "importance": ("int", False)}, "changes": True, "fn": None,
                         "check": check_save_memory,
                         "desc": "remember a member preference/fact (topic e.g. nickname, preferred_days); same topic replaces old"},
    "forget_memory":    {"args": {"topic": ("str", True)}, "changes": False, "fn": None,
                         "desc": "delete a remembered item by topic, or 'all'"},
    "list_memories":    {"args": {}, "changes": False, "fn": None,
                         "desc": "everything remembered about this member"},
}


def tool_specs_text() -> str:
    lines = []
    for name, t in TOOLS.items():
        args = ", ".join(f"{a}:{typ}{'' if req else '?'}" for a, (typ, req) in t["args"].items())
        lines.append(f"- {name}({args}){' [CHANGES DATA]' if t['changes'] else ''}: {t['desc']}")
    return "\n".join(lines)


def validate_args(tool: str, args) -> tuple[dict, list[str]]:
    """Format checks on the arguments the LLM produced. Returns (clean_args, errors)."""
    if tool not in TOOLS:
        return {}, [f"unknown tool '{tool}'"]
    if not isinstance(args, dict):
        return {}, ["args must be an object"]
    spec, errs, clean = TOOLS[tool]["args"], [], {}
    for a in args:
        if a not in spec:
            errs.append(f"{tool} has no argument '{a}'" + (" (member is taken from login)" if a == "member_id" else ""))
    for a, (typ, req) in spec.items():
        v = args.get(a)
        if v in (None, ""):
            if req:
                errs.append(f"missing required argument '{a}'")
            continue
        try:
            if typ == "date":
                _date(v, a)
                clean[a] = str(v)
            elif typ == "int":
                clean[a] = int(v)
            elif typ == "bool":
                clean[a] = v if isinstance(v, bool) else str(v).lower() in ("true", "1", "yes")
            else:
                clean[a] = str(v).strip()
        except (ToolError, ValueError) as e:
            errs.append(str(e))
    return clean, errs


def maybe_fail(settings, tool: str):
    """Failure injection for testing: FAIL_TOOLS forces a tool down, FAIL_RATE fails at random."""
    if tool in [t.strip() for t in settings.fail_tools.split(",") if t.strip()]:
        raise ToolUnavailable(f"{tool} service is not responding (timeout)")
    if settings.fail_rate and random.random() < settings.fail_rate:
        raise ToolUnavailable(f"{tool} service timed out")


def as_observation(result) -> str:
    return json.dumps(result, ensure_ascii=False, separators=(",", ":"))

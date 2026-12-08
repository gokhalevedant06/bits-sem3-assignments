"""Memory and conversation state - all stored in SQLite, OUTSIDE the LLM, so nothing is lost on restart.

ConversationState : per-member row in conversation_state (pending action, summary, recent turns, in_progress)
ShortTermMemory   : what of THIS session goes into the prompt
                    'window'  -> last K turns verbatim, older turns simply dropped
                    'summary' -> last K turns verbatim + a rolling LLM summary of older turns
LongTermMemory    : facts/preferences/events across sessions (table memories)
                    one row per (member, topic) -> a changed fact REPLACES the old one
                    retrieval 'ranked' (keyword overlap + importance + recency) or 'recent' (newest first)
"""
import json
import re
import sqlite3
from datetime import date, datetime

from . import tokens

STOP = set("a an the i me my you your to of for on in at and or is am are be it this that do does can could "
           "please want would like what with from about tell show".split())


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP and len(w) > 1}


class ConversationState:
    def __init__(self, con, member_id: str, today: date):
        self.con, self.member_id, self.today = con, member_id, today
        try:   # older databases (before 6 Dec) have no alert column
            con.execute("ALTER TABLE conversation_state ADD COLUMN alert INTEGER NOT NULL DEFAULT 0")
        except sqlite3.OperationalError:
            pass
        row = con.execute("SELECT * FROM conversation_state WHERE member_id=?", (member_id,)).fetchone()
        self.resumed = False
        self.alert = 0
        if row and row["session_date"] == today.isoformat():
            # Same day -> this is a restart of the same session: resume everything.
            self.pending = json.loads(row["pending_action"]) if row["pending_action"] else None
            self.summary = row["summary"]
            self.turns = json.loads(row["recent_turns"])
            self.in_progress = row["in_progress"]
            self.request = json.loads(row["open_request"]) if row["open_request"] else None
            self.alert = row["alert"]
            self.resumed = bool(self.turns or self.pending or self.in_progress)
        else:
            # New date -> new session. Short-term memory starts empty; long-term memory carries over.
            self.pending, self.summary, self.turns, self.in_progress, self.request = None, "", [], None, None
        self.save()

    def save(self):
        self.con.execute(
            "INSERT INTO conversation_state(member_id, session_date, pending_action, summary, recent_turns, in_progress, "
            "open_request, alert, updated_at) VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(member_id) DO UPDATE SET "
            "session_date=excluded.session_date, pending_action=excluded.pending_action, summary=excluded.summary, "
            "recent_turns=excluded.recent_turns, in_progress=excluded.in_progress, open_request=excluded.open_request, "
            "alert=excluded.alert, updated_at=excluded.updated_at",
            (self.member_id, self.today.isoformat(), json.dumps(self.pending) if self.pending else None,
             self.summary, json.dumps(self.turns, ensure_ascii=False), self.in_progress,
             json.dumps(self.request, ensure_ascii=False) if self.request else None, self.alert,
             datetime.now().isoformat(timespec="seconds")))
        self.con.commit()

    def snapshot(self) -> dict:
        """What the state looks like now (logged every turn for Task 4a)."""
        return {"pending": self.pending, "summary_tokens": tokens.count(self.summary),
                "turns_kept": len(self.turns), "in_progress": bool(self.in_progress)}


class ShortTermMemory:
    def __init__(self, state: ConversationState, settings, llm=None):
        self.state, self.s, self.llm = state, settings, llm
        self.forgotten_turns = 0  # how many turns fell out of the window (measured for Task 4b)

    def add(self, user_msg: str, reply: str):
        self.state.turns += [{"role": "user", "content": user_msg}, {"role": "assistant", "content": reply}]
        keep = self.s.stm_window * 2
        if len(self.state.turns) > keep:
            dropped, self.state.turns = self.state.turns[:-keep], self.state.turns[-keep:]
            self.forgotten_turns += len(dropped) // 2
            if self.s.stm_strategy == "summary" and self.llm:
                self.state.summary = self._summarize(self.state.summary, dropped)
        self.state.save()

    def _summarize(self, old_summary: str, dropped: list[dict]) -> str:
        convo = "\n".join(f"{t['role']}: {tokens.truncate(t['content'], 120)}" for t in dropped)
        msgs = [{"role": "system", "content":
                 "You maintain a short running summary of a gym member's chat with the assistant. "
                 "Merge the old summary with the new lines. Keep: the member's goals and personal context (events, dates, "
                 "preferences they mentioned), what they asked for, booking/cancel/freeze results with IDs, open "
                 "questions. Max 80 words. Plain text, no JSON."},
                {"role": "user", "content": f"OLD SUMMARY:\n{old_summary or '(none)'}\n\nNEW LINES:\n{convo}"}]
        out = self.llm.chat(msgs, purpose="summarize", temperature=self.s.temperature_summary,
                            max_tokens=150, json_mode=False)
        return tokens.truncate(out["text"].strip(), 150) if not out["error"] else old_summary


class LongTermMemory:
    def __init__(self, con, member_id: str, today: date, settings):
        self.con, self.member_id, self.today, self.s = con, member_id, today, settings

    def all(self) -> list[dict]:
        return [dict(r) for r in self.con.execute(
            "SELECT memory_id, kind, topic, text, importance, created_at, updated_at FROM memories "
            "WHERE member_id=? ORDER BY updated_at DESC", (self.member_id,))]

    def save(self, topic: str, text: str, kind: str = "preference", importance: int = 5) -> dict:
        topic = re.sub(r"[^a-z0-9_:]+", "_", topic.lower()).strip("_") or "note"
        old = self.con.execute("SELECT text FROM memories WHERE member_id=? AND topic=?",
                               (self.member_id, topic)).fetchone()
        now = f"{self.today.isoformat()}T{datetime.now().strftime('%H:%M:%S')}"
        self.con.execute(
            "INSERT INTO memories(member_id, kind, topic, text, importance, created_at, updated_at) VALUES (?,?,?,?,?,?,?) "
            "ON CONFLICT(member_id, topic) DO UPDATE SET text=excluded.text, kind=excluded.kind, "
            "importance=excluded.importance, updated_at=excluded.updated_at",
            (self.member_id, kind, topic, text, max(1, min(10, int(importance))), now, now))
        return {"saved": True, "topic": topic, "text": text, "replaced": old["text"] if old else None}

    def forget(self, topic: str, state: ConversationState) -> dict:
        """Remove a fact EVERYWHERE we stored it: memories table, rolling summary, recent turns."""
        topic = topic.lower().strip()
        rows = self.all() if topic == "all" else [m for m in self.all() if m["topic"] == topic or topic in m["topic"]]
        if not rows:
            return {"forgotten": False, "reason": f"nothing remembered under '{topic}'",
                    "topics": [m["topic"] for m in self.all()]}
        for m in rows:
            self.con.execute("DELETE FROM memories WHERE memory_id=?", (m["memory_id"],))
            state.summary = _scrub(state.summary, m["text"])
            for t in state.turns:
                t["content"] = _scrub(t["content"], m["text"])
        state.save()
        return {"forgotten": True, "topics": [m["topic"] for m in rows]}

    def retrieve(self, query: str) -> list[dict]:
        mems = self.all()
        if self.s.ltm_retrieval == "recent":
            return mems[: self.s.ltm_top_k]
        q = _words(query)
        for m in mems:
            overlap = len(q & _words(m["topic"].replace("_", " ") + " " + m["text"]))
            age_days = max(0, (self.today - datetime.fromisoformat(m["updated_at"]).date()).days)
            recency = 1 / (1 + age_days / 7)              # halves after ~a week
            boost = 2 if m["kind"] == "preference" and m["topic"] in ("nickname", "name") else 0  # always address correctly
            m["score"] = round(3 * overlap + m["importance"] / 2 + 2 * recency + boost, 2)
        return sorted(mems, key=lambda m: m["score"], reverse=True)[: self.s.ltm_top_k]

    def nickname(self):
        return next((m["text"] for m in self.all() if m["topic"] == "nickname"), None)

    def add_event(self, topic: str, text: str, importance: int = 6):
        """Important past events (bookings, cancellations, freezes) are saved automatically: they are
        service history, not personal preferences, so they don't need consent."""
        return self.save(topic, text, kind="event", importance=importance)


def _scrub(text: str, fact: str) -> str:
    if not text or not fact:
        return text
    out = text.replace(fact, "[forgotten]")
    # also blank the fact's distinctive words wherever they appear (e.g. the nickname itself)
    for w in _words(fact) - GENERIC:
        out = re.sub(rf"\b{re.escape(w)}\b", "[forgotten]", out, flags=re.IGNORECASE)
    return out


GENERIC = set("prefers prefer preferred called call nickname name likes like member wants classes class "
              "days day evening evenings morning mornings usually always".split())


# ============================================================================ Method 2
SENT_SPLIT = re.compile(r"(?<=[.!?])\s+")
TOPIC_WORDS = {"nickname": {"call", "called", "nickname", "name"}, "preferred_days": {"prefer", "prefers", "days"},
               "name": {"call", "called", "name"}}
MAX_WORDS = 120
NICK = re.compile(r"\b(?:called|call(?:s)? (?:me|him|her|them)|nickname(?: is)?:?|goes by|known as|prefers to be called)"
                  r"\s+['\"]?([A-Za-z][\w-]*)", re.I)


def sentences(paragraph: str) -> list[str]:
    return [s.strip() for s in SENT_SPLIT.split(paragraph.strip()) if s.strip()]


class ParagraphMemory:
    """Method 2 (LTM_MODE=paragraph): ONE short paragraph per member, simple sentences, one fact each,
    loaded WHOLE every turn (capped at ~120 words so it always fits the 3,000-token budget).

    * no event rows: past bookings/freezes are read from the bookings/freezes tables when needed
    * add / update / forget are done by an "editor" LLM call that returns the new paragraph plus what it
      removed/added; CODE then checks the result before saving:
        - every old sentence is either kept unchanged or listed as removed (nothing silently lost)
        - forget: the removed fact's words appear nowhere in the new paragraph
        - length cap kept
      one retry with the errors; if it still fails, a plain-code fallback edits the paragraph
    * patterns: plain code looks at the last 5 bookings and suggests a habit (asked first, a "no" is remembered)
    """

    def __init__(self, con, member_id, today, settings, llm=None, logger=None):
        self.con, self.member_id, self.today, self.s, self.llm, self.log = con, member_id, today, settings, llm, logger
        row = con.execute("SELECT paragraph, declined_patterns FROM memory_paragraph WHERE member_id=?",
                          (member_id,)).fetchone()
        self.paragraph = row["paragraph"] if row else ""
        self.declined = json.loads(row["declined_patterns"]) if row else []

    # ---- storage ----------------------------------------------------------
    def _store(self):
        self.con.execute(
            "INSERT INTO memory_paragraph(member_id, paragraph, declined_patterns, updated_at) VALUES (?,?,?,?) "
            "ON CONFLICT(member_id) DO UPDATE SET paragraph=excluded.paragraph, "
            "declined_patterns=excluded.declined_patterns, updated_at=excluded.updated_at",
            (self.member_id, self.paragraph, json.dumps(self.declined), self.today.isoformat()))

    def all(self) -> list[dict]:
        return [{"topic": "paragraph", "kind": "fact", "text": s} for s in sentences(self.paragraph)]

    def retrieve(self, query: str) -> list[dict]:
        return [{"topic": "paragraph", "text": self.paragraph}] if self.paragraph else []

    def nickname(self):
        for s in sentences(self.paragraph):
            m = NICK.search(s)
            if m and m.group(1).lower() not in ("is", "the", "a", "by", "as", "to", "be"):
                return m.group(1)
        return None

    def add_event(self, *a, **k):
        return None  # Method 2 keeps no event copies - history lives in bookings/freezes

    # ---- editor LLM call + code checks ------------------------------------
    def _edit(self, change: str, forget_words: set[str] | None = None) -> dict:
        old = sentences(self.paragraph)
        sysmsg = ("You edit a short memory paragraph about a gym member. One fact per sentence, simple words. "
                  "Apply the CHANGE and keep every other sentence EXACTLY as it is. Max 120 words. "
                  'Return JSON only: {"paragraph": "<new paragraph>", "removed": ["<old sentences removed or '
                  'replaced, copied exactly>"], "added": ["<new sentences>"]}')
        user = f"PARAGRAPH:\n{self.paragraph or '(empty)'}\n\nCHANGE: {change}"
        errors, attempt = [], 0
        for attempt in range(2):
            msgs = [{"role": "system", "content": sysmsg},
                    {"role": "user", "content": user + (f"\n\nYour last answer was rejected: {'; '.join(errors)}" if errors else "")}]
            out = self.llm.chat(msgs, purpose="memory_edit", temperature=0.0, max_tokens=300) if self.llm else {"error": "no llm", "text": ""}
            errors = []
            try:
                obj = json.loads(re.search(r"\{.*\}", out["text"] or "", re.S).group())
                new, removed = str(obj.get("paragraph", "")).strip(), [str(x).strip() for x in obj.get("removed") or []]
            except (AttributeError, json.JSONDecodeError, TypeError):
                errors = ["not valid JSON"]
                continue
            norm = lambda x: re.sub(r"\s+", " ", x).strip().rstrip(".!?").lower()  # noqa: E731
            new_s, rem_s = {norm(x) for x in sentences(new)}, {norm(x) for x in removed}
            for s in old:
                if norm(s) not in new_s and norm(s) not in rem_s:
                    errors.append(f"sentence lost without being listed as removed: '{s}'")
            if len(new.split()) > MAX_WORDS:
                errors.append(f"paragraph longer than {MAX_WORDS} words")
            if forget_words is not None:
                gone = {w for r in removed for w in _words(r)} - GENERIC
                leak = [w for w in (gone | forget_words) if re.search(rf"\b{re.escape(w)}\b", new, re.I)]
                if leak:
                    errors.append(f"forgotten words still present: {leak}")
            if not errors:
                return {"paragraph": new, "removed": removed, "method": "llm", "attempts": attempt + 1}
        return {"paragraph": None, "removed": [], "method": "failed", "errors": errors, "attempts": attempt + 1}

    def save(self, topic: str, text: str, kind: str = "preference", importance: int = 5) -> dict:
        res = self._edit(f"add or update the fact about '{topic}': {text}")
        if res["paragraph"] is None:  # code fallback: replace sentences on the same topic, then append
            words = TOPIC_WORDS.get(topic, {topic.lower()})
            kept = [s for s in sentences(self.paragraph) if not (words & _words(s))]
            t = text.strip().rstrip(".")
            new_sent = t[:1].upper() + t[1:] + "."
            res = {"paragraph": " ".join(kept + [new_sent]), "removed": [s for s in sentences(self.paragraph) if s not in kept],
                   "method": "code_fallback", "attempts": res["attempts"]}
        self.paragraph = res["paragraph"]
        self._store()
        if self.log:
            self.log.log("memory_edit", op="save", method=res["method"], attempts=res["attempts"],
                         removed=len(res["removed"]), words=len(self.paragraph.split()))
        return {"saved": True, "topic": topic, "text": text, "replaced": res["removed"] or None}

    def forget(self, topic: str, state) -> dict:
        if not self.paragraph:
            return {"forgotten": False, "reason": "nothing is remembered"}
        topic = topic.lower().strip()
        if topic == "all":
            removed = sentences(self.paragraph)
            res = {"paragraph": "", "removed": removed, "method": "code", "attempts": 0}
        else:
            res = self._edit(f"forget everything about '{topic}' (delete those sentences)", forget_words=set())
            if res["paragraph"] is None:  # code fallback: delete sentences mentioning the topic
                words = TOPIC_WORDS.get(topic, {topic}) | {topic}
                kept = [s for s in sentences(self.paragraph) if not (words & _words(s))]
                res = {"paragraph": " ".join(kept), "removed": [s for s in sentences(self.paragraph) if s not in kept],
                       "method": "code_fallback", "attempts": res["attempts"]}
        if not res["removed"]:
            return {"forgotten": False, "reason": f"nothing remembered about '{topic}'", "memories": self.paragraph}
        self.paragraph = res["paragraph"]
        self._store()
        for r in res["removed"]:  # remove it everywhere: rolling summary + recent turns too
            state.summary = _scrub(state.summary, r)
            for t in state.turns:
                t["content"] = _scrub(t["content"], r)
        state.save()
        if self.log:
            self.log.log("memory_edit", op="forget", method=res["method"], attempts=res["attempts"], removed=len(res["removed"]))
        return {"forgotten": True, "removed_facts": len(res["removed"])}

    # ---- own improvement: habits from the last 5 bookings (plain code) -------
    def suggest_pattern(self):
        rows = self.con.execute(
            "SELECT s.class_type, s.date, s.start_time FROM bookings b JOIN class_slots s USING(slot_id) "
            "WHERE b.member_id=? AND b.status='booked' ORDER BY s.date DESC, s.start_time DESC LIMIT 5",
            (self.member_id,)).fetchall()
        if len(rows) < 3:
            return None
        from collections import Counter
        band = lambda t: "morning" if t < "12:00" else ("afternoon" if t < "17:00" else "evening")  # noqa: E731
        cls = Counter(r["class_type"] for r in rows).most_common(1)[0]
        bnd = Counter(band(r["start_time"]) for r in rows).most_common(1)[0]
        day = Counter(datetime.fromisoformat(r["date"]).strftime("%A") for r in rows).most_common(1)[0]
        if cls[1] >= 3 and bnd[1] >= 3:
            key, sent = f"{bnd[0]}_{cls[0].lower()}", f"Usually books {bnd[0]} {cls[0].lower()} classes."
        elif cls[1] >= 3:
            key, sent = cls[0].lower(), f"Usually books {cls[0].lower()} classes."
        elif bnd[1] >= 3:
            key, sent = bnd[0], f"Usually comes in the {bnd[0]}."
        elif day[1] >= 3:
            key, sent = day[0].lower(), f"Usually comes on {day[0]}s."
        else:
            return None
        if key in self.declined or all(w in self.paragraph.lower() for w in key.split("_")):
            return None
        return {"key": key, "sentence": sent}

    def decline_pattern(self, key: str):
        if key not in self.declined:
            self.declined.append(key)
            self._store()

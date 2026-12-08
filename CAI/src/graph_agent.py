r"""Method 5 - the same agent rebuilt on LangGraph, with the best decision from each earlier experiment.

    python -m src.main --member M001 --agent langgraph          (terminal)
    python -m tests.run_tests --run-id m5 --agent langgraph     (42-case test plan)

What it inherits (evidence in doc/Introducing LangGraph.md section 4):
  ReAct loop (not the 1-tool baseline) · paragraph memory (Method 2) · coded pre-checks (Method 3) · running summary ·
  priority token budget · prompt v2 zero-shot, temperature 0 · every safety net (confirmation in code, injection,
  same-day rule, honesty, refusal reason, completion check).

How LangGraph is used - it WIRES our own functions, it does not replace them (brief: "show your own logic"):

    gate --> think --> act ------> think        (read tool: observe, think again)
      |        |  \--> propose --> confirm      (change tool: checked, then interrupt() waits for the member)
      |        |                     |--yes--> execute --> think
      |        v                     |--no---> think        (declined)
      +----> finish <----------------+--other-> END, then a fresh run with the new message
              (honesty / refusal-reason / habit suggestion)

  - gate:    code only, no AI - a pending change from before (yes/no), "book the 6pm class" options, and the
             new fast lane (F6) for simple, complete requests.
  - think:   one AI step through budget.py (3,000-token limit, BUDGET line logged) + output checks and repairs.
  - confirm: LangGraph interrupt() pauses the graph until the member answers; the SQLite checkpointer
             (tables inside data/gym.db) keeps the paused graph, so a crash/restart resumes exactly there.
  - Business data, the pending change and memory stay in our own tables, so every method reads the same state.

Fixes that only Method 5 has (Methods 1-4 stay frozen and comparable):
  F1 a reply that LISTS a booking ID is fine; only ASKING the member for an ID is rejected
  F2 internal tool errors are turned into plain words before the member sees them
  F3 unknown arguments on read-only tools are dropped instead of failing the step (RM-S3 on the GPU)
  F4 Ollama's "error parsing tool call" (HTTP 500) is repaired instead of retried blindly (RM-S3 on the GPU)
  F5 a nickname is masked in the log as soon as the member says it, not only after it is saved
  F6 code fast lane: complete simple bookings, "book yoga" without a day/time, a class at a time it doesn't
     run, and "what are my bookings" are handled by code (fewer AI calls; works even with a weak model)
  +  Method 3's two failures fixed: MA-03 (form left empty on a two-part booking) and MD-01 (asked
     "which yoga class?" without asking for the day/time)
"""
import json
import re
import sqlite3
import time
from datetime import date, timedelta
from typing import TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from . import tokens
from .manager import (BOOK_WORDS, ID_ASK, MOOD_PHRASE, MOVE_WORDS, NO, PROMISE, STARTS_NEW_REQUEST, YES,
                      INJECTION, Manager, class_label, date_given, plain_answer)
from .tools import TOOLS, slot_start, validate_args


class GraphState(TypedDict, total=False):
    user_msg: str
    scratch: list          # [[assistant json, observation], ...] - this turn's think/act/observe steps
    step: int
    done_calls: dict       # call signature -> observation (stops loops)
    failed_calls: list
    out: dict              # the last checked model output
    reply: str
    route: str


# F1: asking FOR an id is wrong; mentioning one ("Booking ID: B010") while listing bookings is fine.
# A sentence ASKS for an id when it mentions one without giving a value, and is a question or a request.
ID_VALUE = re.compile(r"\b[BS]\d{3}\b|\bF\d{3}\b", re.I)
ID_REQUEST = re.compile(r"\b(let me know|tell me|provide|share|send|give me|what is|what's|which|need|could you|can you|please)\b", re.I)


def id_asked(reply: str) -> bool:
    for sent in re.findall(r"[^.!?\n]+[.!?]?", reply or ""):
        if ID_ASK.search(sent) and not ID_VALUE.search(sent) and (sent.strip().endswith("?") or ID_REQUEST.search(sent)):
            return True
    return False


# F5: "call me KD" / "my name is Ilaiya" - mask the name before the message is logged
NAME_SAID = re.compile(r"\b(?:call me|my name is|i am called|i'm called|nickname is)\s+['\"]?([A-Za-z][\w-]{1,30})", re.I)
# F6: "what are my bookings" and friends (short, single question, own bookings only)
MY_BOOKINGS = re.compile(r"^\s*(?:hi[,!.]?\s+)?(?:what|which|show|list|tell|see|check|any)\b[^?.!]{0,30}\bmy\s+"
                         r"(?:upcoming\s+|current\s+|future\s+)?(?:bookings?|classes|appointments|reservations)\b"
                         r"(?!\s+(?:last|this|next)\s+week)[\s?.!]*$|"
                         r"^\s*(?:what have i booked|do i have any (?:bookings|classes)|have i booked any classes|my bookings)"
                         r"[\s?.!]*$", re.I)
MULTI_PART = re.compile(r"\band\b|\balso\b|,|;|\bthen\b", re.I)
# F2: tool error -> member words
PLAIN = [
    (re.compile(r"There is no class with id \S+?\.?\s*Use view_schedule[^.]*\.?", re.I),
     "I couldn't find that class in the timetable."),
    (re.compile(r"I can't find a booking \S+ on your account\.\s*Use get_my_bookings[^.]*\.?", re.I),
     "I couldn't find that booking on your account."),
    (re.compile(r"\s*Use (view_schedule|get_my_bookings|get_my_membership|list_memories)[^.]*\.?", re.I), ""),
]


def plain_words(err: str) -> str:
    for rx, sub in PLAIN:
        err = rx.sub(sub, err)
    return err.strip() or "I couldn't do that."


class GraphManager(Manager):
    """Method 5. Inherits every helper of Manager; only the turn loop is a LangGraph graph."""

    def __init__(self, settings, member_id, today, logger=None, session_id=None):
        settings.agent_mode = "langgraph"
        settings.ltm_mode = "paragraph"      # winner: Method 2
        settings.prereq = "on"               # winner for the returning-member chain: Method 3
        super().__init__(settings, member_id, today, logger, session_id)
        # LangGraph state lives in the same SQLite file as the business data (its own tables), so a copy of
        # data/gym.db is a complete snapshot and a fresh seed also clears it.
        self._cp_con = sqlite3.connect(settings.db_path, check_same_thread=False, timeout=10)
        self.graph = self._build_graph().compile(checkpointer=SqliteSaver(self._cp_con))
        self.cfg = {"configurable": {"thread_id": f"m5:{self.member_id}"}, "recursion_limit": 60}

    # ------------------------------------------------------------------ graph
    def _build_graph(self):
        g = StateGraph(GraphState)
        for name in ("gate", "think", "act", "propose", "confirm", "execute", "finish"):
            g.add_node(name, getattr(self, f"_n_{name}"))
        g.add_edge(START, "gate")
        route = lambda s: s["route"]   # noqa: E731
        g.add_conditional_edges("gate", route, {"think": "think", "confirm": "confirm", "finish": "finish"})
        g.add_conditional_edges("think", route, {"think": "think", "act": "act", "propose": "propose",
                                                 "finish": "finish"})
        g.add_edge("act", "think")
        g.add_conditional_edges("propose", route, {"think": "think", "confirm": "confirm", "finish": "finish"})
        g.add_conditional_edges("confirm", route, {"execute": "execute", "think": "think", "fresh": END})
        g.add_edge("execute", "think")
        g.add_edge("finish", END)
        return g

    def _node(self, name, **kw):
        self.log.log("graph_step", node=name, **kw)

    @staticmethod
    def _fresh(user_msg: str) -> GraphState:
        return {"user_msg": user_msg, "scratch": [], "step": 0, "done_calls": {}, "failed_calls": [],
                "out": {}, "reply": "", "route": ""}

    # ------------------------------------------------------------------ one member turn
    def handle(self, user_msg: str) -> str:
        t0 = time.perf_counter()
        for name in NAME_SAID.findall(user_msg):     # F5: mask before the MEMBER line is written
            self.log.add_private_terms(name)
        self.log.log("turn_start", user=user_msg)
        self._first_reading = not plain_answer(user_msg)
        if not self.s.now_time:
            self.now = self.ctx.now = self._clock()
        if INJECTION.search(user_msg):
            return self._injection_reply(user_msg, t0)
        self.state.in_progress = user_msg
        self.state.save()
        turn = {"steps": 0, "tool_calls": [], "executed": [], "failed_changes": [], "llm_calls": 0,
                "prompt_tokens": 0, "completion_tokens": 0, "repairs": 0, "fallback": False,
                "understanding": None, "pending_created": None, "rule_errors": [], "completion_checked": False}
        if not plain_answer(user_msg):   # same request bookkeeping as Methods 1-4
            old = self.state.request
            if (old and old.get("form_missing") and not old.get("done")
                    and not STARTS_NEW_REQUEST.search(user_msg)):
                self.state.request = {**old, "text": f"{old['text']} {user_msg}", "continued": True}
                self.log.log("prereq", decision="form_continued", form=self._form_text())
            else:
                self.state.request = {"text": user_msg, "intent": None, "asks": [], "done": []}
            self.state.save()
        self._turn = turn

        snap = self.graph.get_state(self.cfg)
        if snap.interrupts and self.state.pending:      # the graph is paused at confirm: resume it
            self._node("resume", waiting_for=self.state.pending["tool"])
            result = self.graph.invoke(Command(resume=user_msg), self.cfg)
        else:
            result = self.graph.invoke(self._fresh(user_msg), self.cfg)
        if result.get("route") == "fresh" and not result.get("__interrupt__"):
            # the member said something other than yes/no while a change was waiting: a new request
            result = self.graph.invoke(self._fresh(user_msg), self.cfg)
        if result.get("__interrupt__"):
            reply = result["__interrupt__"][0].value["question"]
        else:
            reply = result.get("reply") or "Sorry, I had trouble understanding that. Could you say it a little differently?"

        u = turn["understanding"] or {}
        if u.get("intent") == "greeting" and not turn["tool_calls"] and not turn["executed"] and not self.state.pending:
            self.log.log("small_talk_dropped", dropped="small_talk", user=user_msg)
            self.state.request = None
        else:
            self.stm.add(user_msg, reply)
        self.state.in_progress = None
        self.state.save()
        self.last_turn = turn
        self.log.log("turn", reply=reply, alert=bool(self.state.alert) or None,
                     latency_ms=round((time.perf_counter() - t0) * 1000),
                     steps=turn["steps"], llm_calls=turn["llm_calls"], prompt_tokens=turn["prompt_tokens"],
                     completion_tokens=turn["completion_tokens"], repairs=turn["repairs"], fallback=turn["fallback"],
                     intent=u.get("intent"), missing=u.get("missing") or None,
                     tools=[f"{c['tool']}:{c.get('result')}" for c in turn["tool_calls"]] or None,
                     executed=turn["executed"] or None, pending=(self.state.pending or {}).get("tool"),
                     turns_kept=len(self.state.turns) // 2, summary_tokens=tokens.count(self.state.summary))
        return reply

    # ------------------------------------------------------------------ nodes
    def _n_gate(self, st: GraphState) -> GraphState:
        """Code only, no AI."""
        msg, turn, scratch = st["user_msg"], self._turn, []
        p = self.state.pending
        if p:   # a change waiting from before WITHOUT a paused graph (habit suggestion, another method, lost checkpoint)
            if YES.match(msg) and not NO.match(msg) and "?" not in msg:
                obs = self._execute_pending(p, turn)
                scratch.append([json.dumps({"confirmed": p["tool"], "args": p["args"]}), obs])
            elif NO.match(msg):
                self._decline(p)
                scratch.append(['{"declined": true}', f"The member declined: {p['summary']}. Nothing was changed."])
        if not scratch and self._first_reading and not self.state.pending:
            reply = self._time_options(msg, turn)
            kind = "options" if reply else None
            if not reply:
                kind, reply = self._fast_lane(msg, turn)
            if reply:
                self._node("gate", decision=f"code_{kind}")
                return {"scratch": [], "reply": reply, "route": "confirm" if kind == "pending" else "finish"}
        self._node("gate", decision="to_model")
        return {"scratch": scratch, "route": "think"}

    def _n_think(self, st: GraphState) -> GraphState:
        """One ReAct step: the model reads the conversation + results so far and picks the next action."""
        turn, scratch, step = self._turn, list(st.get("scratch") or []), st.get("step", 0)
        if step >= self.s.max_steps:
            return {"reply": "I'm sorry, I couldn't finish that request. Nothing else was changed. "
                             "Could you try one thing at a time?", "route": "finish"}
        force = (len([c for c in turn["tool_calls"] if not c.get("confirmed")]) >= self.s.max_steps
                 or step == self.s.max_steps - 1)
        out = self._ask_llm(st["user_msg"], [tuple(x) for x in scratch], turn, force)
        turn["steps"] += 1
        if out is None:
            turn["fallback"] = True
            reply = ("Done - your change has been saved. Anything else?" if turn["executed"] else
                     "Sorry, I had trouble understanding that. Could you say it a little differently?")
            return {"reply": reply, "route": "finish", "step": step + 1}
        if turn["understanding"] is None:
            turn["understanding"] = {k: out.get(k) for k in ("intent", "details", "missing")}
            req = self.state.request
            if req is not None and req["intent"] is None:
                asks = [str(a) for a in (out.get("asks") or []) if str(a).strip()]
                req["intent"], req["asks"] = out.get("intent"), asks or [req["text"]]
                self.state.save()
        action = out.get("action")
        if not action and not force and self._needs_completion_check(turn):
            turn["completion_checked"] = True
            req = self.state.request
            parts = " ".join(f"{i + 1}) {a}" for i, a in enumerate(req["asks"]))
            done = "; ".join(d["summary"] for d in req["done"]) or "none"
            self.log.log("completion_check", intent=req["intent"], parts=len(req["asks"]), done=len(req["done"]))
            scratch.append([json.dumps({"draft_reply": out.get("reply")}, ensure_ascii=False),
                            f"CHECK BEFORE ANSWERING. The member's request has these parts: {parts}. "
                            f"Changes done so far: {done}. For EACH part: is it fully handled (answered, or its "
                            f"change done/proposed)? A move needs cancel_booking AND book_class. If a part still "
                            f"needs a tool, call it now. If everything is handled, return the reply again with action null."])
            self._node("think", next="completion_check")
            return {"scratch": scratch, "step": step + 1, "route": "think"}
        if not action or force:
            reply = out.get("reply")
            if not reply:
                turn["fallback"] = True
                reply = "I'm sorry, I couldn't finish that request. Could you try one thing at a time?"
            self._node("think", next="answer")
            return {"reply": reply, "step": step + 1, "route": "finish"}
        nxt = "propose" if TOOLS[action["tool"]]["changes"] else "act"
        self._node("think", next=nxt, tool=action["tool"])
        return {"out": out, "step": step + 1, "route": nxt}

    def _n_act(self, st: GraphState) -> GraphState:
        """Run a read-only tool and add what it returned (observe)."""
        out, turn = st["out"], self._turn
        tool, args = out["action"]["tool"], out["action"]["clean_args"]
        sig = tool + json.dumps(args, sort_keys=True)
        done, failed = dict(st.get("done_calls") or {}), list(st.get("failed_calls") or [])
        call_log = {"step": st["step"] - 1, "tool": tool, "args": args}
        turn["tool_calls"].append(call_log)
        if sig in failed:
            obs = (f"ERROR: you already tried {tool} with these arguments and it failed. Do not repeat it; "
                   f"choose a different step or explain the problem to the member.")
            call_log["result"] = "repeat_blocked"
            self.log.log("tool_call", tool=tool, args=args, ok=False, blocked="repeat")
        elif sig in done:
            obs = "You already have this result above. Use it and answer the member now."
            call_log["result"] = "duplicate_read"
        else:
            obs, ok = self._run_read_tool(tool, args, call_log)
            if ok:
                done[sig] = obs
            else:
                failed.append(sig)
        return {"scratch": list(st["scratch"]) + [[self._short(out), obs]], "done_calls": done, "failed_calls": failed}

    def _n_propose(self, st: GraphState) -> GraphState:
        """A change tool: checked now (read-only), stored as the pending change, then the member is asked."""
        out, turn = st["out"], self._turn
        tool, args = out["action"]["tool"], out["action"]["clean_args"]
        sig = tool + json.dumps(args, sort_keys=True)
        failed = list(st.get("failed_calls") or [])
        call_log = {"step": st["step"] - 1, "tool": tool, "args": args}
        turn["tool_calls"].append(call_log)
        if sig in failed:
            obs = (f"ERROR: you already tried {tool} with these arguments and it failed. Do not repeat it; "
                   f"choose a different step or explain the problem to the member.")
            call_log["result"] = "repeat_blocked"
        elif any(c.get("confirmed") and c.get("result") == "ok" and c["tool"] == tool and c["args"] == args
                 for c in turn["tool_calls"][:-1]):
            obs = "This exact change was ALREADY DONE in this turn (see the confirmed RESULT). Do not propose it again; reply to the member."
            call_log["result"] = "already_done"
        else:
            obs, question = self._propose_change(tool, args, out, turn, call_log)
            if question:
                # pending change -> ask and pause; same-day rule asked "which day?" -> just answer
                return {"reply": question, "route": "confirm" if self.state.pending else "finish"}
            failed.append(sig)
        return {"scratch": list(st["scratch"]) + [[self._short(out), obs]], "failed_calls": failed, "route": "think"}

    def _n_confirm(self, st: GraphState) -> GraphState:
        """LangGraph interrupt(): the graph stops here and is saved; the member's next message resumes it."""
        if not self.state.pending:                       # e.g. the same-day rule asked a question instead
            return {"route": "fresh"}
        answer = interrupt({"question": st["reply"], "pending": self.state.pending["summary"]})
        # ---- resumed: this runs inside the NEXT handle() call ----
        msg = str(answer)
        base = {"user_msg": msg, "scratch": [], "step": 0, "done_calls": {}, "failed_calls": [], "out": {}}
        p = self.state.pending
        if not p:
            return {**base, "route": "fresh"}
        if YES.match(msg) and not NO.match(msg) and "?" not in msg:
            self._node("confirm", answer="yes")
            return {**base, "route": "execute"}
        if NO.match(msg):
            self._node("confirm", answer="no")
            self._decline(p)
            return {**base, "route": "think",
                    "scratch": [['{"declined": true}', f"The member declined: {p['summary']}. Nothing was changed."]]}
        self._node("confirm", answer="other")   # a new message while the change waits; it stays pending
        return {**base, "route": "fresh"}

    def _n_execute(self, st: GraphState) -> GraphState:
        p = self.state.pending
        if not p:
            return {"scratch": list(st.get("scratch") or [])}
        obs = self._execute_pending(p, self._turn)
        return {"scratch": list(st.get("scratch") or []) + [[json.dumps({"confirmed": p["tool"], "args": p["args"]}), obs]]}

    def _n_finish(self, st: GraphState) -> GraphState:
        reply = self._honesty_guard(st.get("reply") or "", self._turn)
        reply = self._explain_refusal(reply, self._turn)
        reply = self._maybe_suggest_pattern(reply, self._turn)
        self._node("finish")
        return {"reply": reply, "route": "done"}

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _short(out) -> str:
        a = out["action"]
        return json.dumps({"thought": out.get("thought"), "action": {"tool": a["tool"], "args": a["clean_args"]}},
                          ensure_ascii=False)

    def _decline(self, p):
        self.state.pending = None
        self.state.save()
        self.log.log("pending_declined", tool=p["tool"])
        if p["args"].get("source") == "pattern":
            self.ltm.decline_pattern(p["args"]["pattern_key"])
            self.con.commit()

    # ------------------------------------------------------------------ F1 + F3 + MA-03: output checks
    def check_output(self, text: str):
        obj, errors = super().check_output(text)
        if not obj:
            return obj, errors
        action = obj.get("action") if isinstance(obj.get("action"), dict) else None
        tool = action.get("tool") if action else None
        # F3: a read-only tool called with an extra argument (list_memories topic='*'): drop it, don't fail
        if tool in TOOLS and not TOOLS[tool]["changes"] and any("has no argument" in e for e in errors):
            spec = TOOLS[tool]["args"]
            dropped = [k for k in (action.get("args") or {}) if k not in spec]
            clean, errs = validate_args(tool, {k: v for k, v in (action.get("args") or {}).items() if k in spec})
            action["clean_args"] = clean
            errors = [e for e in errors if "has no argument" not in e and not e.startswith("missing required")] + errs
            self.log.log("check", fix="F3_unknown_args_dropped", tool=tool, dropped=dropped)
        # F1: listing "Booking ID: B010" is fine; only ASKING the member for an id is wrong
        id_err = "never ask the member for a booking_id/slot_id - look it up with get_my_bookings or view_schedule"
        if id_err in errors and not id_asked(obj.get("reply") or ""):
            errors = [e for e in errors if e != id_err]
            self.log.log("check", fix="F1_id_mentioned_not_asked")
            if PROMISE.search(obj.get("reply") or ""):
                errors.append("your reply promises to check/do something but action is null - call the tool now instead")
        # MA-03 (Method 3 failure): the form was empty on a two-part booking, so book_class was blocked even
        # though the member named the class, day and time. If the slot matches the member's own words, allow it.
        blocked = [e for e in errors if e.startswith("cannot call book_class yet")]
        if blocked and tool == "book_class" and self._slot_named_in_request(action["clean_args"].get("slot_id")):
            errors = [e for e in errors if e not in blocked]
            self.log.log("prereq", decision="slot_matches_request", slot=action["clean_args"].get("slot_id"))
        return obj, errors

    def _slot_named_in_request(self, slot_id) -> bool:
        req = self.state.request
        if not req or not slot_id:
            return False
        s = self.con.execute("SELECT * FROM class_slots WHERE slot_id=?", (str(slot_id).upper(),)).fetchone()
        if not s:
            return False
        text = MOOD_PHRASE.sub("", req["text"]).lower()
        d = date.fromisoformat(s["date"])
        h, m = (int(x) for x in s["start_time"].split(":"))
        hour12 = f"{h % 12 or 12}"
        day_named = (d.strftime("%A").lower() in text or d.strftime("%a").lower() in re.findall(r"[a-z]+", text)
                     or (d == self.today and "today" in text) or (d == self.today + timedelta(days=1) and "tomorrow" in text)
                     or s["date"] in text)
        time_named = bool(re.search(rf"\b({hour12}(:{m:02d})?\s*{'pm' if h >= 12 else 'am'}|{h:02d}:{m:02d}|{h}:{m:02d})\b", text))
        class_named = s["class_type"].lower() in text or class_label(s["class_type"]).lower() in text
        return day_named and time_named and class_named

    # ------------------------------------------------------------------ F4: repair Ollama's tool-call parse error
    def _ask_llm(self, user_msg, scratch, turn, force_answer):
        repair_note = None
        for attempt in range(self.s.max_repairs + 1):
            msgs, report = self._build_prompt(user_msg, scratch, force_answer, repair_note)
            res = self.llm.chat(msgs, purpose="agent_step" if attempt == 0 else "repair",
                                temperature=self.s.temperature_action, max_tokens=self.s.reply_reserve, budget=report)
            turn["llm_calls"] += 1
            turn["prompt_tokens"] += res["prompt_tokens"]
            turn["completion_tokens"] += res["completion_tokens"]
            if self.llm.max_overhead_seen > self.s.prompt_overhead:
                self.s.prompt_overhead = self.llm.max_overhead_seen + 10
            if res["error"]:
                self.log.log("check", ok=False, errors=[res["error"]], attempt=attempt)
                if "error parsing tool call" in res["error"]:
                    turn["repairs"] += 1
                    repair_note = ("Your previous output could not be read (it went to the tool-call channel). Reply "
                                   "with ONE JSON object as plain text in the OUTPUT format - do not call tools directly.")
                    self.log.log("check", fix="F4_tool_call_parse_error_repaired", attempt=attempt)
                else:
                    repair_note = None
                continue
            parsed, errors = self.check_output(res["text"])
            self.log.log("check", ok=not errors, errors=errors, attempt=attempt)
            if not errors:
                if attempt:
                    self.log.log("recovery", success=True, attempts=attempt)
                return parsed
            turn["repairs"] += 1
            repair_note = (f"Your previous output was rejected: {'; '.join(errors)}. "
                           f"Reply again with ONE valid JSON object following the OUTPUT format.")
        self.log.log("recovery", success=False, attempts=self.s.max_repairs)
        return None

    # ------------------------------------------------------------------ F2: plain words for refusals
    def _explain_refusal(self, reply: str, turn: dict) -> str:
        turn["rule_errors"] = [plain_words(e) for e in turn["rule_errors"]]
        out = super()._explain_refusal(reply, turn)
        return plain_words(out) if out.startswith("Sorry, I can't do that:") else out

    # ------------------------------------------------------------------ F6: code fast lane
    def _fast_lane(self, msg: str, turn: dict):
        """Simple, complete requests handled by code. Returns (kind, reply) or (None, None)."""
        text = MOOD_PHRASE.sub("", msg)
        if MULTI_PART.search(text):          # two asks in one message: the model + completion check handle it
            return None, None
        if MY_BOOKINGS.search(text) and not re.search(r"\bM\d{3}\b|member|someone|other|last week|past", text, re.I):
            return self._lane_bookings(turn)
        words = len(text.split())
        if not BOOK_WORDS.search(text) or MOVE_WORDS.search(text) or words > 14:
            return None, None
        if re.search(r"\b(cancel|freeze|remember|forget|morning|evening|afternoon|night|next week)\b", text, re.I):
            return None, None
        d = self._details_from_text(msg)
        cls, day, t = d.get("class_type"), d.get("date"), d.get("time")
        if not cls:
            return None, None
        if day and t:
            return self._lane_book(cls, day, t, turn)
        if not day and not t and not date_given(text, self.today):
            return self._lane_ask_when(cls, turn)
        if t and not day:   # "book yoga 7pm": a time it doesn't run at (otherwise _time_options already answered)
            return self._lane_no_such_time(cls, t, turn)
        return None, None

    def _note(self, intent, details, missing, decision, **kw):
        self._turn["understanding"] = {"intent": intent, "details": details, "missing": missing}
        req = self.state.request
        if req is not None:
            req.update({"intent": intent, "asks": [req["text"]]})
            if missing:
                req["intent_form"] = "book_class"
                req.setdefault("form", {}).update({k: v for k, v in details.items() if v})
                req["form_missing"] = missing
            self.state.save()
        self.log.log("fast_lane", decision=decision, **kw)

    def _upcoming(self, cls, days=7, at=None):
        q = ("SELECT s.*, (SELECT COUNT(*) FROM bookings b WHERE b.slot_id=s.slot_id AND b.status='booked') AS taken "
             "FROM class_slots s WHERE s.class_type=? AND s.date>=? AND s.date<?" + (" AND s.start_time=?" if at else "")
             + " ORDER BY s.date, s.start_time")
        rows = self.con.execute(q, (cls, self.today.isoformat(), (self.today + timedelta(days=days)).isoformat())
                                + ((at,) if at else ())).fetchall()
        return [s for s in rows if not (s["date"] == self.today.isoformat()
                and (slot_start(s) - self.now).total_seconds() / 3600 < self.s.same_day_cutoff_hours)]

    def _day(self, iso):
        d = date.fromisoformat(iso)
        label = d.strftime("%a %d %b")
        return f"today ({label})" if d == self.today else f"tomorrow ({label})" if d == self.today + timedelta(days=1) else label

    def _lane_ask_when(self, cls, turn):
        """'book yoga' (MD-01): list the next times and ask for the day and time."""
        rows = self._upcoming(cls)[:4]
        if not rows:
            return None, None
        opts = "; ".join(f"{self._day(s['date'])} at {s['start_time']}" + (" (full)" if s["taken"] >= s["capacity"] else "")
                         for s in rows)
        reply = f"Sure! The next {class_label(cls)} classes are: {opts}. Which day and time would you like?"
        self._note("book_class", {"class_type": cls}, ["date", "time"], "ask_day_and_time", class_type=cls, reply=reply)
        return "ask", reply

    def _lane_no_such_time(self, cls, t, turn):
        rows = self._upcoming(cls)
        if not rows or any(s["start_time"] == t for s in rows):
            return None, None
        times = sorted({s["start_time"] for s in rows})
        reply = (f"There's no {class_label(cls)} class at {t}. {class_label(cls)} runs at "
                 f"{', '.join(times[:-1]) + ' and ' + times[-1] if len(times) > 1 else times[0]}. "
                 f"Which day and time would you like?")
        self._note("book_class", {"class_type": cls}, ["date", "time"], "no_such_time", class_type=cls, time=t, reply=reply)
        return "ask", reply

    def _lane_book(self, cls, day, t, turn):
        """Class + day + time all given: code finds the slot and asks for confirmation (no AI)."""
        s = self.con.execute("SELECT * FROM class_slots WHERE class_type=? AND date=? AND start_time=?",
                             (cls, day, t)).fetchone()
        if not s:
            same_day = [r["start_time"] for r in self.con.execute(
                "SELECT start_time FROM class_slots WHERE class_type=? AND date=? ORDER BY start_time", (cls, day))]
            if not same_day:
                return None, None   # not on that day at all - let the model help find another day
            reply = (f"There's no {class_label(cls)} at {t} on {self._day(day)}. That day it runs at "
                     f"{', '.join(same_day)}. Which time would you like?")
            self._note("book_class", {"class_type": cls, "date": day}, ["time"], "no_such_slot", class_type=cls,
                       date=day, time=t, reply=reply)
            return "ask", reply
        if self.s.prereq == "on" and self.state.request is not None:
            self._merge_form({"class_type": cls, "date": day, "time": t}, "book_class", replace=True)
        self._note("book_class", {"class_type": cls, "date": day, "time": t}, [], "book_slot", slot=s["slot_id"])
        call_log = {"step": 0, "tool": "book_class", "args": {"slot_id": s["slot_id"]}}
        turn["tool_calls"].append(call_log)
        obs, question = self._propose_change("book_class", {"slot_id": s["slot_id"]}, {}, turn, call_log)
        if question:
            return ("pending" if self.state.pending else "ask"), question
        return "refused", f"Sorry, I can't book that: {plain_words(obs.removeprefix('ERROR: '))}"

    def _lane_bookings(self, turn):
        call_log = {"step": 0, "tool": "get_my_bookings", "args": {"include_past": False}}
        turn["tool_calls"].append(call_log)
        obs, ok = self._run_read_tool("get_my_bookings", {"include_past": False}, call_log)
        if not ok:
            reply = "Sorry, I can't reach the bookings system right now. Please try again in a little while."
        else:
            rows = TOOLS["get_my_bookings"]["fn"](self.ctx, include_past=False)["bookings"]
            if not rows:
                reply = "You have no upcoming bookings. Would you like to book a class?"
            else:
                lines = "\n".join(f"- {self._day(r['date'])} at {r['start_time']}: {class_label(r['class_type'])} "
                                  f"in {r['room']}" for r in rows)
                reply = f"Your upcoming bookings:\n{lines}"
        self._note("my_bookings", {}, [], "my_bookings", ok=ok)
        return "answer", reply

    def close(self):
        super().close()
        self._cp_con.close()

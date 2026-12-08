"""Offline checks for Method 5 (LangGraph) - no LLM needed.  Run:  python -m tests.test_m5

Covers the graph wiring and the fixes F1-F7 that can be checked without a model. The fixes that need a
model are in tests/test_cases_m5_extra.json:  python -m tests.run_tests --agent langgraph --cases test_cases_m5_extra.json
"""
import json
import tempfile
from datetime import date
from pathlib import Path

from data.seed import build
from src.agents import make_manager, model_warning
from src.config import Settings
from src.graph_agent import GraphManager, id_asked, plain_words
from src.logger import Logger

TODAY = date(2026, 12, 8)
results = []


def new_turn():
    return {"steps": 0, "tool_calls": [], "executed": [], "failed_changes": [], "llm_calls": 0, "prompt_tokens": 0,
            "completion_tokens": 0, "repairs": 0, "fallback": False, "understanding": None, "pending_created": None,
            "rule_errors": [], "completion_checked": False}


def case(name, fn):
    try:
        fn()
        results.append((name, "PASS"))
    except Exception as e:  # noqa: BLE001 - a crash is a failed check
        results.append((f"{name}: {type(e).__name__}: {e}", "FAIL"))


def manager(tmp, member="M001", log="unit_m5.log"):
    s = Settings().override(now_time="10:00", run_id="unit_m5", agent_mode="langgraph")
    s.db_path = str(tmp / "gym.db")
    return make_manager(s, member, TODAY, logger=Logger(str(tmp / log), "unit_m5", s.db_path))


def main():
    tmp = Path(tempfile.mkdtemp())
    build(tmp / "gym.db")

    def factory():
        m = manager(tmp)
        assert isinstance(m, GraphManager), type(m)
        assert m.s.ltm_mode == "paragraph" and m.s.prereq == "on", "Method 5 = paragraph memory + pre-checks"
        nodes = set(m.graph.get_graph().nodes)
        assert {"gate", "think", "act", "propose", "confirm", "execute", "finish"} <= nodes, nodes
        m.close()
    case("factory picks GraphManager; graph has all 7 nodes; Method 5 settings", factory)

    def f1():
        asks = ["Sure, could you let me know the booking ID of your current yoga class so I can move it for you?",
                "What is your booking ID?", "Please provide the slot id."]
        fine = ["Here are your upcoming bookings:\n- 2026-12-15 07:00 YOGA in Studio A (Booking ID: B010).",
                "Your booking ID is B010. Anything else?", "Which yoga class would you like?"]
        assert all(id_asked(a) for a in asks), [a for a in asks if not id_asked(a)]
        assert not any(id_asked(f) for f in fine), [f for f in fine if id_asked(f)]
        m = manager(tmp)
        m.state.request = {"text": "what are my bookings", "intent": None, "asks": [], "done": []}
        out = json.dumps({"intent": "my_bookings", "details": {}, "missing": [], "thought": "list", "action": None,
                          "reply": "Your bookings: Thu 10 Dec 18:00 Yoga (Booking ID: B010)."})
        _, errors = m.check_output(out)
        m.close()
        assert not errors, errors
    case("F1 listing a booking ID is accepted; asking for one is still rejected", f1)

    def f2():
        assert "view_schedule" not in plain_words("There is no class with id 2026-12-08-07-YOGA-A. Use view_schedule to find the right id.")
        assert plain_words("I can't find a booking B999 on your account. Use get_my_bookings to see yours.") == \
            "I couldn't find that booking on your account."
        assert plain_words("Your Basic plan allows 2 bookings per week and that week is already full.").startswith("Your Basic plan")
    case("F2 internal tool errors become plain words; rule reasons are kept", f2)

    def f3():
        m = manager(tmp)
        out = json.dumps({"intent": "recall_memory", "details": {}, "missing": [], "thought": "x",
                          "action": {"tool": "list_memories", "args": {"topic": "*"}}, "reply": None})
        obj, errors = m.check_output(out)
        m.close()
        assert not errors and obj["action"]["clean_args"] == {}, errors
    case("F3 unknown argument on a read-only tool is dropped (list_memories topic='*')", f3)

    def f5():
        m = manager(tmp, "M010", log="unit_f5.log")
        m.graph.invoke = lambda *a, **k: {"reply": "ok", "route": "done"}   # no model: only the logging matters
        m.handle("Please call me Zed from now on")
        m.close()
        text = (tmp / "unit_f5.log").read_text()
        assert "Zed" not in text and "[NAME]" in text, "nickname must be masked in the MEMBER line"
    case("F5 a nickname is masked in the log as soon as the member says it", f5)

    def f6():
        m = manager(tmp)
        turn = {"steps": 0, "tool_calls": [], "executed": [], "failed_changes": [], "llm_calls": 0, "prompt_tokens": 0,
                "completion_tokens": 0, "repairs": 0, "fallback": False, "understanding": None, "pending_created": None,
                "rule_errors": [], "completion_checked": False}

        def lane(msg):
            m.state.request = {"text": msg, "intent": None, "asks": [], "done": []}
            m.state.pending = None
            m._turn = {**turn, "tool_calls": [], "rule_errors": [], "failed_changes": []}
            return m._fast_lane(msg, m._turn)
        k, r = lane("Book yoga on Thursday at 6pm")
        assert k == "pending" and "Please confirm: Book YOGA on Thu 10 Dec at 18:00" in r, (k, r)
        k, r = lane("book yoga")
        assert k == "ask" and "day and time" in r, (k, r)
        k, r = lane("book yoga 7pm")
        assert k == "ask" and "no Yoga class at 19:00" in r and "18:00" in r, (k, r)
        k, r = lane("Book yoga on Thursday at 7pm")
        assert k == "ask" and "no Yoga at 19:00" in r, (k, r)
        k, r = lane("What are my bookings?")
        assert k == "answer" and "Yoga" in r and "B0" not in r, (k, r)
        for msg in ["What plan am I on and what are my bookings?", "Move my yoga class to Thursday 6pm",
                    "Book me into Friday 7am yoga and Saturday 10am crossfit", "Show me the bookings of member M002",
                    "Book the yoga class on Thursday evening", "Which class did I book last week?"]:
            k, r = lane(msg)
            assert k is None, f"should go to the model: {msg!r} -> {k}"
        m.close()
    case("F6 fast lane: complete booking, 'book yoga', wrong time, my bookings; others go to the model", f6)

    def f7():
        assert model_warning("gpt-oss:20b") is None and model_warning("gemma4:26b") is None
        assert "not tested" in model_warning("llama3.2:1b")
    case("F7 warning for a model that wasn't tested", f7)

    def restart():
        # a proposal pauses the graph; a NEW manager (restart) finds the paused graph in the database
        m = manager(tmp, "M008")
        m.state.request = {"text": "Book spin on Friday at 6pm", "intent": None, "asks": [], "done": []}
        m._turn = new_turn()
        res = m.graph.invoke(m._fresh("Book spin on Friday at 6pm"), m.cfg)
        assert res.get("__interrupt__"), "should pause at confirm"
        m.close()
        m2 = manager(tmp, "M008")
        snap = m2.graph.get_state(m2.cfg)
        assert snap.interrupts and m2.state.pending and "SPIN" in m2.state.pending["summary"], snap
        assert "Before we were interrupted" in m2.greeting()
        m2.close()
    case("restart: paused graph + pending change survive a new program start (checkpointer)", restart)

    for n, r in results:
        print(f"{r:5}  {n}")
    print(f"{sum(r == 'PASS' for _, r in results)}/{len(results)} passed")


if __name__ == "__main__":
    main()

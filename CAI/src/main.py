"""Terminal chat.  python -m src.main [--member M001] [--date 2026-12-08] [--model gemma4:26b]

--date lets us run each 'session on a different date' as a fresh program start (Task 4c).
Type 'quit' to leave. Press Ctrl+C at any time - the next start resumes where you stopped."""
import argparse
from datetime import date

from .config import Settings
from .agents import make_manager, model_warning


def main():
    ap = argparse.ArgumentParser(description="ServiceMate - FitZone gym assistant")
    ap.add_argument("--member", help="member ID, e.g. M001 (asked if omitted)")
    ap.add_argument("--date", help="session date YYYY-MM-DD (default: today)")
    ap.add_argument("--time", dest="now_time", help="time of day HH:MM (default: the real clock)")
    ap.add_argument("--model")
    ap.add_argument("--stm", dest="stm_strategy", choices=["window", "summary"])
    ap.add_argument("--budget", dest="budget_strategy", choices=["priority", "fifo"])
    ap.add_argument("--agent", dest="agent_mode", choices=["react", "baseline", "langgraph"],
                    help="langgraph (Method 5, the default) | react (Methods 1-3) | baseline (Method 4)")
    ap.add_argument("--ltm-mode", dest="ltm_mode", choices=["rows", "paragraph"], help="long-term memory Method 1 / 2")
    ap.add_argument("--prereq", choices=["on", "off"], help="Method 3: coded pre-requisites (with --ltm-mode paragraph)")
    ap.add_argument("--fail-tools", dest="fail_tools", help="comma list of tools to force-fail (testing)")
    ap.add_argument("--run-id", dest="run_id")
    a = ap.parse_args()
    if a.agent_mode is None:   # Method 5 is the chat default; --ltm-mode / --prereq alone still mean Methods 1-3
        a.agent_mode = "react" if (a.ltm_mode or a.prereq) else "langgraph"
    s = Settings().override(model=a.model, stm_strategy=a.stm_strategy, budget_strategy=a.budget_strategy,
                            agent_mode=a.agent_mode, fail_tools=a.fail_tools, run_id=a.run_id,
                            ltm_mode=a.ltm_mode, now_time=a.now_time, prereq=a.prereq)
    today = date.fromisoformat(a.date) if a.date else date.today()

    mgr = None
    member = a.member
    while mgr is None:
        member = member or input("Member ID: ").strip()
        try:
            mgr = make_manager(s, member, today)
        except ValueError as e:
            print(e)
            member = None

    method = {"langgraph": "Method 5", "baseline": "Method 4"}.get(s.agent_mode) or \
        ("Method 3" if s.prereq == "on" else "Method 1" if s.ltm_mode == "rows" else "Method 2")
    print(f"[session {mgr.session_id} | {today.isoformat()} {mgr.now:%H:%M} | model {s.model} | {method} (agent {s.agent_mode})]")
    if (warn := model_warning(s.model)):
        print(f"[{warn}]")
    print("ServiceMate:", mgr.greeting())
    if (req := mgr.interrupted_request()):
        print("ServiceMate:", mgr.handle(req))
    try:
        while True:
            msg = input("You: ").strip()
            if not msg:
                continue
            if msg.lower() in ("quit", "exit", "bye"):
                print("ServiceMate: Bye! See you at the gym.")
                break
            print("ServiceMate:", mgr.handle(msg))
    except (KeyboardInterrupt, EOFError):
        print("\n[interrupted - state is saved; start again to resume]")
    finally:
        mgr.close()


if __name__ == "__main__":
    main()

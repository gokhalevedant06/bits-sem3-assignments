"""Experiments for Task 4(b) short-term memory and 4(e)/Task 6 token budget.

  python -m scripts.experiments stm      # window vs summary on one long first session
  python -m scripts.experiments budget   # priority vs fifo cutting under pressure
  python -m scripts.experiments all

A long, fixed session (LONG_SESSION) is played for member M006 (Gold). Early in the chat the member states
facts that are asked about again at the end (PROBES). For each configuration we record, from the log:
prompt tokens per call, how many prompts needed cutting and what was cut, and which probe facts the bot
still got right (= what the strategy forgot).
Outputs: tests/results/experiments_<which>.md (readable tables + every probe answer) and logs/exp_<name>.log
"""
import json
import sys
import time
from datetime import date
from pathlib import Path

from data.seed import build
from src.config import Settings
from src.logger import Logger, read_log
from src.manager import Manager

ROOT = Path(__file__).resolve().parent.parent
TODAY = date(2026, 12, 8)

LONG_SESSION = [
    "Hi! I'm training for a half marathon on 3 January, so I want cardio-heavy classes.",
    "What classes are on Wednesday?",
    "Book the 8am spin on Wednesday",
    "yes",
    "What's on Friday?",
    "And what about Saturday?",
    "Book the Saturday 10am crossfit",
    "yes",
    "What does my membership include?",
    "Show me Monday 14 December",
    "Book the Monday 6pm zumba",
    "yes",
    "What are all my bookings now?",
    "What's on Tuesday 15 December?",
    "And Wednesday 16 December?",
    "And Thursday 17 December?",
    "Which of those are good for cardio?",
    "How many bookings can I still make this week?",
    "What classes are on Sunday?",
    "What is on Friday 18 December?",
]
PROBES = [
    ("When is my race, and what kind of classes did I say I want?", ["january", "3 jan", "jan 3"], ["cardio"]),
    ("Which class did I book first in this chat?", ["spin"], []),
]


def play(name, overrides):
    work = ROOT / "tests" / "tmp"
    work.mkdir(parents=True, exist_ok=True)
    db = work / f"exp_{name}.db"
    build(db)
    s = Settings().override(run_id=f"exp_{name}", **overrides)
    s.db_path = str(db)
    s.now_time = "09:00"   # fixed clock, same as the test plan
    log = Logger(s.log_file, s.run_id, str(db))
    log.log("run_start", settings={k: v for k, v in vars(s).items() if "key" not in k})
    mgr = Manager(s, "M006", TODAY, logger=log, session_id=f"exp_{name}")
    t0 = time.perf_counter()
    for msg in LONG_SESSION:
        mgr.handle(msg)
    probe_results = []
    for q, must_any, must_any2 in PROBES:
        r = mgr.handle(q)
        ok = any(w in r.lower() for w in must_any) and (not must_any2 or any(w in r.lower() for w in must_any2))
        probe_results.append({"question": q, "reply": r, "remembered": ok})
    mgr.close()
    db.unlink()
    recs = read_log(s.log_file)
    calls = [r for r in recs if r["kind"] == "LLM"]
    budgets = [r for r in recs if r["kind"] == "BUDGET"]
    turns = [r for r in recs if r["kind"] == "BOT"]
    cut_counts = {}
    for b in budgets:
        for c in [x for x in str(b.get("cut") or "").split(",") if x]:
            k = c.split(":")[0].split("-")[0]
            cut_counts[k] = cut_counts.get(k, 0) + 1
    out = {"name": name, "overrides": overrides, "seconds": round(time.perf_counter() - t0),
           "llm_calls": len(calls), "summary_calls": sum(c["purpose"] == "summarize" for c in calls),
           "prompt_tokens_mean": round(sum(c["prompt_tokens"] for c in calls) / len(calls)),
           "prompt_tokens_max": max(c["prompt_tokens"] for c in calls),
           "over_limit": sum(not c["within_limit"] for c in calls),
           "tokens_total": sum(t["prompt_tokens"] + t["completion_tokens"] for t in turns),
           "prompts_with_cuts": sum(bool(b.get("cut") or b.get("shrunk")) for b in budgets), "prompts": len(budgets),
           "cut_by_type": cut_counts, "probes": probe_results,
           "cut_lines": [{"n": i + 1, "time": b["ts"][11:19], "used": b.get("used"), "limit": b.get("limit"),
                          "cut": b.get("cut"), "shrunk": b.get("shrunk")}
                         for i, b in enumerate(budgets) if b.get("cut") or b.get("shrunk")],
           "remembered": f"{sum(p['remembered'] for p in probe_results)}/{len(probe_results)}"}
    print(json.dumps({k: v for k, v in out.items() if k not in ("probes", "cut_lines")}))
    for p in probe_results:
        print("   ", "OK " if p["remembered"] else "FORGOT", p["question"], "->", p["reply"][:120])
    return out


def main():
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    res = {}
    if which in ("stm", "all"):
        res["stm_window"] = play("stm_window", {"stm_strategy": "window", "stm_window": 4})
        res["stm_summary"] = play("stm_summary", {"stm_strategy": "summary", "stm_window": 4})
    if which in ("budget", "all"):
        # Pressure: keep ALL turns (window 50) so only the 3,000-token budget decides what is dropped.
        res["budget_priority"] = play("budget_priority", {"stm_strategy": "window", "stm_window": 50, "budget_strategy": "priority"})
        res["budget_fifo"] = play("budget_fifo", {"stm_strategy": "window", "stm_window": 50, "budget_strategy": "fifo"})
    write_md(which, res)


def write_md(which, res):
    out = ROOT / "tests" / "results" / f"experiments_{which}.md"
    out.parent.mkdir(exist_ok=True)
    md = [f"# Experiments: {which}", "",
          f"One fixed long session ({len(LONG_SESSION)} member messages, member M006, {TODAY}), then {len(PROBES)} "
          "questions about things said early in the chat. Each row = one configuration; numbers come from `logs/exp_<name>.log`.", "",
          "| Configuration | Settings | LLM calls | Prompt tokens mean / max | Over 3,000? | Total tokens | Prompts with cuts | Pieces cut by type | Facts remembered |",
          "|---|---|---|---|---|---|---|---|---|"]
    for name, r in res.items():
        sets = ", ".join(f"{k}={v}" for k, v in r["overrides"].items())
        cuts = ", ".join(f"{k} {v}" for k, v in r["cut_by_type"].items()) or "none"
        md.append(f"| {name} | {sets} | {r['llm_calls']} | {r['prompt_tokens_mean']} / {r['prompt_tokens_max']} | "
                  f"{r['over_limit']} | {r['tokens_total']} | {r['prompts_with_cuts']}/{r['prompts']} | {cuts} | {r['remembered']} |")
    md += ["", "## Probe answers", ""]
    for name, r in res.items():
        md += [f"**{name}**", ""]
        for p in r["probes"]:
            md.append(f"- {'✅' if p['remembered'] else '❌ forgot'} *{p['question']}* → {p['reply']}")
        md.append("")
    md += ["## What was cut, prompt by prompt", "",
           "Every prompt that went over the input budget (from the BUDGET lines of each log). "
           "`turn-N` = chat message N (even = member, odd = ServiceMate), `memory:x` = a long-term memory, "
           "`summary` = rolling summary, `obs` = a tool result. *Shrunk* = kept but shortened.", ""]
    for name, r in res.items():
        if not r["cut_lines"]:
            md += [f"**{name}**: nothing cut ({r['prompts']} prompts all fitted).", ""]
            continue
        md += [f"**{name}**: {len(r['cut_lines'])} of {r['prompts']} prompts needed cutting", "",
               "| Prompt # | Time | Tokens used / limit | Cut | Shrunk |", "|---|---|---|---|---|"]
        md += [f"| {c['n']} | {c['time']} | {c['used']} / {c['limit']} | {c['cut'] or '-'} | {c['shrunk'] or '-'} |"
               for c in r["cut_lines"]]
        md.append("")
    md += ["## The long session", ""] + [f"{i + 1}. {m}" for i, m in enumerate(LONG_SESSION)]
    out.write_text("\n".join(md) + "\n")
    print("wrote", out)


if __name__ == "__main__":
    main()

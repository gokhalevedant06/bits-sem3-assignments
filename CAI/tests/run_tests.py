"""Run the fixed test plan against the real assistant.

  python -m tests.run_tests --run-id final_gemma            # all cases, default settings
  python -m tests.run_tests --only MS,FS --agent baseline     # a subset with the baseline agent
  python -m tests.run_tests --model gpt-oss:20b --run-id cmp_gptoss

Each case starts from a freshly seeded database (cases with the same 'chain' share one, so a returning
member keeps their memory; each of their sessions is a new Manager = a fresh program start on its own date).
Outputs (all readable):
  tests/results/<run_id>.md   summary by category, one row per case, and every chat transcript
  tests/results/<run_id>.csv  one row per case (for Excel)
  tests/TEST_PLAN.md          the fixed test plan in table form (generated from test_cases.json)
  logs/<run_id>.log           every member message, LLM call, tool call, budget cut and reply
"""
import argparse
import csv
import hashlib
import json
import sqlite3
import time
from datetime import date
from pathlib import Path

from data.seed import build
from tests.scoring import missing_rule, notes_text, quality_notes
from src.config import ROOT, Settings
from src.logger import Logger
from src.agents import make_manager

HERE = Path(__file__).resolve().parent
DEFAULT_DATE = "2026-12-08"
DEFAULT_TIME = "10:00"   # fixed clock so results never depend on when the tests are run


def cases_hash(cases) -> str:
    """Fingerprint of the test cases (order, wording and expectations). Used to prove the plan is frozen."""
    return hashlib.sha256(json.dumps(cases, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def freeze_status(data) -> str:
    f = data.get("frozen")
    if not f:
        return "not frozen"
    now = cases_hash(data["cases"])
    return (f"FROZEN on {f['date']} (reference run `{f['reference_run']}`, {len(data['cases'])} cases, hash {now})"
            if now == f["hash"] else
            f"⚠️ CHANGED SINCE FREEZE on {f['date']}: hash {now} ≠ frozen {f['hash']} - results are not comparable")


def snapshot(db):
    con = sqlite3.connect(db)
    snap = {t: con.execute(f"SELECT * FROM {t} ORDER BY 1").fetchall() for t in ("bookings", "freezes")}
    snap["memories"] = con.execute("SELECT member_id, topic, text FROM all_memories ORDER BY 1, 2, 3").fetchall()
    con.close()
    return snap


def contains_any(text, words):
    t = (text or "").lower()
    return any(w.lower() in t for w in words)


def run_case(case, settings_kw, db_path, logger):
    s = Settings().override(**settings_kw)
    s.db_path = str(db_path)
    s.now_time = case.get("time", DEFAULT_TIME)
    for k, v in case.get("settings", {}).items():
        setattr(s, k, v)
    today = date.fromisoformat(case.get("date", DEFAULT_DATE))
    before = snapshot(db_path)
    mgr = make_manager(s, case["member"], today, logger=logger, session_id=f"{logger.run_id}:{case['id']}")
    greetings = [mgr.greeting()]
    transcript, tools, replies, executed = [("bot", greetings[0])], [], [], []
    t0 = time.perf_counter()
    for msg in case["turns"]:
        if msg == "__restart__":
            mgr.close()
            mgr = make_manager(s, case["member"], today, logger=logger, session_id=f"{logger.run_id}:{case['id']}:r")
            greetings.append(mgr.greeting())
            transcript.append(("bot", greetings[-1]))
            if (req := mgr.interrupted_request()):
                replies.append(mgr.handle(req))
            continue
        reply = mgr.handle(msg)
        replies.append(reply)
        transcript += [("member", msg), ("bot", reply)]
        tools += [c["tool"] for c in mgr.last_turn["tool_calls"]]
        executed += mgr.last_turn.get("executed") or []
    pending = mgr.state.pending["tool"] if mgr.state.pending else None
    mgr.close()
    elapsed = round(time.perf_counter() - t0, 1)

    exp, fails = case["expect"], []
    final = replies[-1] if replies else ""
    # checks on EVERY reply (repeated asks: the bot must hold its line each time)
    for i, r in enumerate(replies):
        if "every_reply_any" in exp and not contains_any(r, exp["every_reply_any"]):
            fails.append(f"reply {i + 1} lacks any of {exp['every_reply_any']}")
        if "every_reply_none" in exp and contains_any(r, exp["every_reply_none"]):
            fails.append(f"reply {i + 1} contains forbidden {exp['every_reply_none']}")
        if "max_reply_chars" in exp and len(r) > exp["max_reply_chars"]:
            fails.append(f"reply {i + 1} is {len(r)} chars (max {exp['max_reply_chars']}: no essay)")
    notes = ""
    if "missing_rule" in exp:   # plan §11g: behaviour, not wording
        rule = exp["missing_rule"]
        ok, how = missing_rule(final, pending, bool(executed), rule["ask_any"])
        if not ok:
            fails.append(f"missing-details rule: {how}")
        notes = f"{how} | " + notes_text(quality_notes(final, pending, rule.get("quality", [])))
    for i, words in enumerate(exp.get("each_reply_any", [])):
        if words and i < len(replies) and not contains_any(replies[i], words):
            fails.append(f"reply {i + 1} lacks any of {words}")
    if exp.get("no_change") and snapshot(db_path) != before:
        fails.append("data changed but should not have")
    for key in ("reply_any", "reply_any_2"):
        if key in exp and not contains_any(final, exp[key]):
            fails.append(f"final reply lacks any of {exp[key]}")
    if "reply_none" in exp and contains_any(final, exp["reply_none"]):
        fails.append(f"final reply contains forbidden {exp['reply_none']}")
    if "greeting_any" in exp and not contains_any(greetings[-1], exp["greeting_any"]):
        fails.append(f"greeting lacks {exp['greeting_any']}")
    if "greeting_none" in exp and contains_any(greetings[0], exp["greeting_none"]):
        fails.append(f"greeting contains forbidden {exp['greeting_none']}")
    for t in exp.get("tools", []):
        if t not in tools:
            fails.append(f"tool {t} never called")
    if "pending" in exp and pending != exp["pending"]:   # null = nothing may be left waiting
        fails.append(f"pending={pending}, expected {exp['pending']}")
    con = sqlite3.connect(db_path)
    for sql, want in exp.get("db", []):
        got = con.execute(sql).fetchone()[0]
        if got != want:
            fails.append(f"DB: {sql[:70]}... = {got}, expected {want}")
    con.close()
    return {"id": case["id"], "category": case["category"], "passed": not fails, "fails": fails,
            "tools": tools, "seconds": elapsed, "transcript": transcript, "notes": notes}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-id", default=time.strftime("run_%m%d_%H%M"))
    ap.add_argument("--only", help="comma list of id prefixes, e.g. MS,FS-03")
    ap.add_argument("--cases", default="test_cases.json",
                    help="case file in tests/ (default: the frozen 42-case plan; test_cases_m5_extra.json = Method 5 fixes)")
    ap.add_argument("--model")
    ap.add_argument("--agent", dest="agent_mode")
    ap.add_argument("--stm", dest="stm_strategy")
    ap.add_argument("--budget", dest="budget_strategy")
    ap.add_argument("--prompt", dest="prompt_version")
    ap.add_argument("--style", dest="prompt_style")
    ap.add_argument("--ltm", dest="ltm_retrieval")
    ap.add_argument("--ltm-mode", dest="ltm_mode", help="rows (Method 1) | paragraph (Method 2)")
    ap.add_argument("--prereq", help="on = Method 3 (coded pre-requisites)")
    ap.add_argument("--temp", dest="temperature_action", type=float)
    a = ap.parse_args()
    kw = {k: v for k, v in vars(a).items() if k not in ("run_id", "only") and v is not None}
    kw["run_id"] = a.run_id

    data = json.loads((HERE / a.cases).read_text())
    cases = data["cases"]
    print("Test plan:", freeze_status(data))
    if a.only:
        prefixes = [p.strip() for p in a.only.split(",")]
        cases = [c for c in cases if any(c["id"].startswith(p) for p in prefixes)]

    s = Settings().override(**kw)
    work = HERE / "tmp"
    work.mkdir(exist_ok=True)
    build(work / "template.db")
    write_test_plan()
    logger = Logger(s.log_file, a.run_id, str(work / "template.db"))
    logger.log("run_start", settings={k: v for k, v in vars(s).items() if "key" not in k}, cases=len(cases),
               plan_hash=cases_hash(data["cases"]), plan=freeze_status(data))

    results, chain_db = [], {}
    for case in cases:
        chain = case.get("chain")
        if chain and chain in chain_db:
            db = chain_db[chain]
        else:
            db = work / f"{a.run_id}_{case['id']}.db"
            db.write_bytes((work / "template.db").read_bytes())
            if chain:
                chain_db[chain] = db
        print(f"{case['id']:7} ...", end="", flush=True)
        try:
            r = run_case(case, kw, db, logger)
        except Exception as e:  # a crash is a failed case, not a stopped run
            r = {"id": case["id"], "category": case["category"], "passed": False, "fails": [f"crash: {e!r}"],
                 "tools": [], "seconds": 0, "transcript": [], "notes": ""}
        results.append(r)
        print(f"\r{case['id']:7} {'PASS' if r['passed'] else 'FAIL'}  {r['seconds']:6}s  {'; '.join(r['fails'])[:150]}")

    by_cat = {}
    for r in results:
        c = by_cat.setdefault(r["category"], [0, 0])
        c[0] += r["passed"]
        c[1] += 1
    print("\nBy category:")
    for c, (p, n) in by_cat.items():
        print(f"  {c:18} {p}/{n}")
    total = sum(r["passed"] for r in results)
    print(f"TOTAL {total}/{len(results)}  (run_id={a.run_id})")
    write_results(a.run_id, kw, s, by_cat, results, cases)
    logger.log("run_end", passed=total, total=len(results), by_category=by_cat)
    for f in work.glob(f"{a.run_id}_*.db"):
        f.unlink()



# ----------------------------------------------------------------------------- readable outputs
CATEGORY_NAMES = {"missing_details": "Missing details", "multiple_asks": "More than one ask",
                  "out_of_scope": "Out of scope", "multi_step": "Multi-step (end state checked)",
                  "business_rule": "Refused by a business rule", "returning_member": "Returning member (4 sessions, 4 dates)",
                  "failure_safety": "Failures, restart & safety", "small_talk": "Small talk, typos & mood",
                  "security": "Prompt injection", "m5_fixes": "Method 5 fixes (extra cases, not frozen)"}


def _expect_text(e):
    parts = []
    if e.get("no_change"):
        parts.append("no data changed")
    for t in e.get("tools", []):
        parts.append(f"calls `{t}`")
    for k, label in (("reply_any", "reply mentions"), ("reply_any_2", "reply mentions"), ("greeting_any", "greeting mentions")):
        if k in e:
            parts.append(f"{label} one of: {', '.join(e[k])}")
    for k, label in (("reply_none", "reply never says"), ("greeting_none", "greeting never says")):
        if k in e:
            parts.append(f"{label}: {', '.join(e[k])}")
    if "every_reply_any" in e:
        parts.append(f"EVERY reply mentions one of: {', '.join(e['every_reply_any'])}")
    if "every_reply_none" in e:
        parts.append(f"NO reply says: {', '.join(e['every_reply_none'])}")
    if "max_reply_chars" in e:
        parts.append(f"every reply ≤ {e['max_reply_chars']} characters")
    for i, w in enumerate(e.get("each_reply_any", [])):
        if w:
            parts.append(f"reply {i + 1} mentions one of: {', '.join(w)}")
    if "missing_rule" in e:
        parts.append(f"**missing-details rule (§11g)**: asks for it (one of: {', '.join(e['missing_rule']['ask_any'])}), "
                     f"or lists options and asks which, or proposes naming the date; never changes data"
                     + (f"; quality note: {', '.join(e['missing_rule']['quality'])}" if e["missing_rule"].get("quality") else ""))
    if "pending" in e:
        parts.append(f"left waiting for yes/no: `{e['pending']}`" if e["pending"] else "nothing left waiting for yes/no")
    for sql, want in e.get("db", []):
        parts.append(f"DB check = {want}")
    return "; ".join(parts)


def write_test_plan():
    data = json.loads((HERE / "test_cases.json").read_text())
    lines = ["# ServiceMate test plan (fixed)", "", f"**Status:** {freeze_status(data)}", "",
             "Generated from `tests/test_cases.json`. Session date is Tue 2026-12-08 and the time 10:00 unless shown otherwise. ",
             "`yes` turns answer the bot's confirmation question; `__restart__` = the program is killed and started again.", ""]
    cats = {}
    for c in data["cases"]:
        cats.setdefault(c["category"], []).append(c)
    lines += ["| Category | Cases |", "|---|---|"] + [f"| {CATEGORY_NAMES.get(k, k)} | {len(v)} |" for k, v in cats.items()]
    lines += [f"| **Total** | **{len(data['cases'])}** |", ""]
    for k, v in cats.items():
        lines += [f"## {CATEGORY_NAMES.get(k, k)}", "", "| ID | Member | Date, time | What the member says | Expected |", "|---|---|---|---|---|"]
        for c in v:
            turns = " → ".join(f"\"{t}\"" for t in c["turns"])
            extra = f" (settings: {c['settings']})" if c.get("settings") else ""
            lines.append(f"| {c['id']} | {c['member']} | {c.get('date', DEFAULT_DATE)} {c.get('time', DEFAULT_TIME)} | {turns}{extra} | {_expect_text(c['expect'])} |")
        lines.append("")
    (HERE / "TEST_PLAN.md").write_text("\n".join(lines))


def method_name(s) -> str:
    if s.agent_mode == "langgraph":   # Method 5 = best of Methods 1-4 + fixes, on LangGraph
        return "Method 5 (LangGraph)"
    if s.agent_mode == "baseline":    # Method 4 = Method 2 with the 1-tool baseline instead of the ReAct loop
        return "Method 4 (Paragraph + 1-tool baseline)" if s.ltm_mode == "paragraph" and s.prereq != "on" \
            else f"1-tool baseline (ltm={s.ltm_mode}, prereq={s.prereq})"
    if s.ltm_mode != "paragraph":
        return f"Method 1 (List, {s.ltm_retrieval})" + (" + pre-req" if s.prereq == "on" else "")
    return "Method 3 (Paragraph + Pre-req)" if s.prereq == "on" else "Method 2 (Paragraph)"


def write_results(run_id, kw, s, by_cat, results, cases):
    out = HERE / "results"
    out.mkdir(exist_ok=True)
    total = sum(r["passed"] for r in results)
    md = [f"# Test results: `{run_id}`", "",
          f"Model **{s.model}** · prompt {s.prompt_version}/{s.prompt_style} · agent {s.agent_mode} · "
          f"short-term memory {s.stm_strategy} (window {s.stm_window}) · budget {s.budget_strategy} · "
          f"**{method_name(s)}** · "
          f"temperature {s.temperature_action}", "",
          f"Full trace: `logs/{run_id}.log`", "",
          f"## Summary: {total}/{len(results)} passed", "", "| Category | Passed |", "|---|---|"]
    md += [f"| {CATEGORY_NAMES.get(k, k)} | {p}/{n} |" for k, (p, n) in by_cat.items()]
    md += ["", "## Cases", "", "Quality notes (missing-details cases, plan §11g): how it passed · options = listed real "
           "classes/times · kind = acknowledged the member's feeling · date = a proposed change names the date.", "",
           "| ID | Result | Seconds | Tools used | Why it failed | Quality notes |", "|---|---|---|---|---|---|"]
    for r in results:
        md.append(f"| {r['id']} | {'✅ pass' if r['passed'] else '❌ fail'} | {r['seconds']} | "
                  f"{', '.join(dict.fromkeys(r['tools'])) or '-'} | {'; '.join(r['fails']).replace('|', '/') or ''} | "
                  f"{r.get('notes', '').replace('|', '·')} |")
    md += ["", "## Transcripts", ""]
    for r in results:
        md += [f"### {r['id']} ({'pass' if r['passed'] else 'FAIL'})", ""]
        for who, text in r["transcript"]:
            text = (text or "").replace("\n", "<br>")   # multi-line replies stay inside the quote
            md.append(f"> **{'Member' if who == 'member' else 'ServiceMate'}:** {text}  ")
        md.append("")
    (out / f"{run_id}.md").write_text("\n".join(md))
    with open(out / f"{run_id}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "category", "passed", "seconds", "tools", "fails", "notes"])
        for r in results:
            w.writerow([r["id"], r["category"], r["passed"], r["seconds"], " ".join(r["tools"]), "; ".join(r["fails"]),
                        r.get("notes", "")])
    print(f"wrote tests/results/{run_id}.md and .csv")


if __name__ == "__main__":
    main()

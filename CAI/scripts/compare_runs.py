"""Side-by-side comparison of two (or more) test runs, built only from their logs + result files.

  python -m scripts.compare_runs rerun_m1 rerun_m2 --labels "Method 1 (rows)" "Method 2 (paragraph)"

Writes tests/results/compare_<run1>_vs_<run2>.md
"""
import argparse
import csv
import statistics as st
from collections import Counter
from pathlib import Path

from src.logger import read_log

ROOT = Path(__file__).resolve().parent.parent
CATS = [("missing_details", "Missing details"), ("multiple_asks", "More than one ask"), ("out_of_scope", "Out of scope"),
        ("multi_step", "Multi-step"), ("business_rule", "Business rules"), ("returning_member", "Returning member"),
        ("failure_safety", "Failures & safety"), ("small_talk", "Small talk, typos & mood"), ("security", "Prompt injection")]


def load_results(run):
    with open(ROOT / "tests" / "results" / f"{run}.csv", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def sections(b):
    out = {}
    for part in str(b.get("sections") or "").split(","):
        k, _, v = part.partition(":")
        if v.isdigit():
            out[k] = int(v)
    return out


def stats(run):
    recs = read_log(ROOT / "logs" / f"{run}.log")
    res = load_results(run)
    calls = [r for r in recs if r["kind"] == "LLM"]
    bots = [r for r in recs if r["kind"] == "BOT"]
    checks = [r for r in recs if r["kind"] == "CHECK" and "attempt" in r]
    first = [c for c in checks if c.get("attempt") == 0]
    budgets = [r for r in recs if r["kind"] == "BUDGET"]
    tools = [r for r in recs if r["kind"] == "TOOL"]
    mem_edits = [r for r in recs if r["kind"] == "MEMORY"]
    rm = [r for r in recs if ":RM-" in r["session_id"]]
    rm_budgets = [r for r in rm if r["kind"] == "BUDGET"]
    rm_bots = [r for r in rm if r["kind"] == "BOT"]
    by_cat = {c: [0, 0] for c, _ in CATS}
    for r in res:
        by_cat.setdefault(r["category"], [0, 0])[1] += 1
        by_cat[r["category"]][0] += r["passed"] == "True"
    purposes = Counter(c["purpose"] for c in calls)
    return {
        "results": {r["id"]: r for r in res}, "by_cat": by_cat,
        "passed": sum(r["passed"] == "True" for r in res), "total": len(res),
        "turns": len(bots), "llm_calls": len(calls), "calls_per_turn": len(calls) / max(1, len(bots)),
        "purposes": purposes,
        "prompt_mean": st.mean(c["prompt_tokens"] for c in calls), "prompt_max": max(c["prompt_tokens"] for c in calls),
        "completion_mean": st.mean(c["completion_tokens"] for c in calls),
        "tokens_per_turn": st.mean(b["prompt_tokens"] + b["completion_tokens"] for b in bots),
        "over_limit": sum(not c["within_limit"] for c in calls),
        "latency_call": st.mean(c["latency_ms"] for c in calls),
        "latency_turn": st.mean(b["latency_ms"] for b in bots),
        "total_time_s": sum(b["latency_ms"] for b in bots) / 1000,
        "valid_first": sum(bool(c["ok"]) for c in first) / max(1, len(first)), "n_first": len(first),
        "repairs": purposes.get("repair", 0),
        "fallbacks": sum(bool(b.get("fallback")) for b in bots),
        "guards": Counter(str(r.get("rule") or ("same-day " + r["decision"] if r.get("decision") else
                              "injection" if r.get("attempts") else "claim/refusal"))
                          for r in recs if r["kind"] == "GUARD"),
        "completion_checks": sum(1 for r in recs if r["kind"] == "CHECK" and r.get("parts") is not None),
        "tool_calls": len(tools), "tool_fail": sum(not t["ok"] for t in tools),
        "executed": sum(t.get("phase") == "execute" and bool(t["ok"]) for t in tools),
        "cuts": sum(bool(b.get("cut") or b.get("shrunk")) for b in budgets), "prompts": len(budgets),
        "mem_tokens_rm": st.mean(sections(b).get("memory", 0) for b in rm_budgets) if rm_budgets else 0,
        "mem_tokens_rm_max": max((sections(b).get("memory", 0) for b in rm_budgets), default=0),
        "rm_calls": sum(1 for r in rm if r["kind"] == "LLM"), "rm_time_s": sum(b["latency_ms"] for b in rm_bots) / 1000,
        "prereq": Counter(str(r.get("decision")) for r in recs if r["kind"] == "CHECK" and r.get("decision")),
        "small_talk_dropped": sum(1 for r in recs if r.get("dropped") == "small_talk"),
        "mem_edits": len(mem_edits), "mem_edit_methods": Counter(str(m.get("method")) for m in mem_edits),
    }


def fmt_counter(c):
    return ", ".join(f"{k} {v}" for k, v in c.items()) or "0"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--labels", nargs="+")
    a = ap.parse_args()
    labels = a.labels or a.runs
    S = [stats(r) for r in a.runs]
    head = "| Measure | " + " | ".join(labels) + " |"
    sep = "|---|" + "---|" * len(S)
    md = [f"# Comparison: {' vs '.join(labels)}", "",
          f"Runs: {', '.join(f'`{r}`' for r in a.runs)} · test plan `tests/TEST_PLAN.md`, same model and settings "
          "except what is being compared. Every number is computed from `logs/<run>.log` and "
          "`tests/results/<run>.csv` by `scripts/compare_runs.py`.", "",
          "## 1. Test results", "", head, sep]
    for c, name in CATS:
        if any(c in s["by_cat"] for s in S):
            md.append(f"| {name} | " + " | ".join(
                f"{s['by_cat'][c][0]}/{s['by_cat'][c][1]}" if c in s["by_cat"] else "–" for s in S) + " |")
    md.append("| **Total** | " + " | ".join(f"**{s['passed']}/{s['total']}**" for s in S) + " |")
    ids = list(dict.fromkeys(i for s in S for i in s["results"]))   # union: the plan can gain/split cases
    common = [i for i in ids if all(i in s["results"] for s in S)]
    diff = [i for i in common if len({s["results"][i]["passed"] for s in S}) > 1]
    failed_any = [i for i in ids if any(i in s["results"] and s["results"][i]["passed"] != "True" for s in S)]
    md += ["", "Cases that failed in any run:", ""]
    if failed_any:
        md += ["| Case | " + " | ".join(labels) + " |", sep]
        for i in failed_any:
            md.append(f"| {i} | " + " | ".join(
                ("– (not in this run)" if i not in s["results"] else "✅" if s["results"][i]["passed"] == "True"
                 else "❌ " + s["results"][i]["fails"].replace("|", "/")[:120])
                for s in S) + " |")
    else:
        md.append("none, every case passed in every run.")
    md += ["", f"Cases where the runs disagree: {', '.join(diff) or 'none'}", "",
           "## 2. Cost, speed and reliability (all cases)", "", head, sep]
    rows = [
        ("Member turns", lambda s: s["turns"]),
        ("LLM calls (per turn)", lambda s: f"{s['llm_calls']} ({s['calls_per_turn']:.2f})"),
        ("LLM calls by purpose", lambda s: fmt_counter(s["purposes"])),
        ("Prompt tokens per call: mean / max", lambda s: f"{s['prompt_mean']:.0f} / {s['prompt_max']}"),
        ("Completion tokens per call (mean)", lambda s: f"{s['completion_mean']:.0f}"),
        ("Tokens per member turn (mean)", lambda s: f"{s['tokens_per_turn']:.0f}"),
        ("Calls over the 3,000-token limit", lambda s: s["over_limit"]),
        ("Prompts that needed cutting", lambda s: f"{s['cuts']} / {s['prompts']}"),
        ("Latency per LLM call (mean ms)", lambda s: f"{s['latency_call']:.0f}"),
        ("Reply time per member turn (mean s)", lambda s: f"{s['latency_turn'] / 1000:.1f}"),
        ("Total reply time, all cases (s)", lambda s: f"{s['total_time_s']:.0f}"),
        ("Valid output on first try", lambda s: f"{100 * s['valid_first']:.1f}% of {s['n_first']}"),
        ("Repair calls", lambda s: s["repairs"]),
        ("Fallback replies ('I had trouble…')", lambda s: s["fallbacks"]),
        ("Completion checks (multi-part requests)", lambda s: s["completion_checks"]),
        ("Guards (honesty / refusal reason / same-day rule)", lambda s: fmt_counter(s["guards"])),
        ("Tool calls (failed)", lambda s: f"{s['tool_calls']} ({s['tool_fail']})"),
        ("Changes executed after 'yes'", lambda s: s["executed"]),
        ("Method 3: change stopped, detail missing (code)", lambda s: s["prereq"].get("blocked", 0)),
        ("Method 3: change stopped, didn't match the form", lambda s: s["prereq"].get("mismatch", 0)),
        ("Method 3: needless question stopped (detail already known)", lambda s: s["prereq"].get("needless_ask", 0)),
        ("Method 3: 'show the options first' before asking", lambda s: s["prereq"].get("show_options_first", 0)),
        ("Method 3: answer continued the open form", lambda s: s["prereq"].get("form_continued", 0)),
        ("Small-talk turns not kept in memory", lambda s: s["small_talk_dropped"]),
    ]
    md += [f"| {n} | " + " | ".join(str(f(s)) for s in S) + " |" for n, f in rows]
    md += ["", "Failed tool calls are mostly intended: business-rule refusals and the failure-injection tests.", "",
           "## 3. Long-term memory (returning-member chain RM-S1…S4: 4 sessions on 4 dates)", "", head, sep]
    rows = [
        ("Returning-member tests passed", lambda s: f"{s['by_cat']['returning_member'][0]}/{s['by_cat']['returning_member'][1]}"),
        ("Memory tokens per prompt: mean / max", lambda s: f"{s['mem_tokens_rm']:.0f} / {s['mem_tokens_rm_max']}"),
        ("LLM calls in the chain", lambda s: s["rm_calls"]),
        ("Reply time in the chain (s)", lambda s: f"{s['rm_time_s']:.0f}"),
        ("Memory editor calls (Method 2)", lambda s: s["mem_edits"]),
        ("Editor result accepted by code checks / fallback", lambda s: fmt_counter(s["mem_edit_methods"])),
    ]
    md += [f"| {n} | " + " | ".join(str(f(s)) for s in S) + " |" for n, f in rows]
    out = ROOT / "tests" / "results" / f"compare_{'_vs_'.join(a.runs)}.md"
    out.write_text("\n".join(md) + "\n")
    print("\n".join(md))
    print("\nwrote", out)


if __name__ == "__main__":
    main()

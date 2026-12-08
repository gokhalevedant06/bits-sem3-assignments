"""Re-score finished runs with the missing-details rule (plan §11g), from their logs only - no model, no GPU.

  python -m scripts.rescore final8_m1 final8_m2 final8_m3 final8_m4 --labels "Method 1" "Method 2" "Method 3" "Method 4"

For every case that now has a "missing_rule" expectation in tests/test_cases.json, the final reply, the change left
waiting and any executed change are read back from logs/<run>.log and judged again. All other cases keep the
result they had. Writes tests/results/rescore_<run1>_..._<runN>.md with old and new scores side by side.
"""
import argparse
import csv
import json
from pathlib import Path

from src.logger import read_log
from tests.run_tests import contains_any
from tests.scoring import missing_rule, notes_text, quality_notes

ROOT = Path(__file__).resolve().parent.parent


def case_trace(recs, run, case_id):
    """Last reply, change left waiting, and whether anything was changed, for one case."""
    mine = [r for r in recs if r["session_id"] in (f"{run}:{case_id}", f"{run}:{case_id}:r")]
    bots = [r for r in mine if r["kind"] == "BOT"]
    final = bots[-1] if bots else {}
    changed = any(r.get("executed") not in (None, "", "-") for r in bots)
    tools = [r["tool"] for r in mine if r["kind"] == "TOOL" and r.get("tool")]
    pending = final.get("pending")
    return final.get("text", ""), (None if pending in (None, "", "-") else pending), changed, tools


def rescore(run, cases):
    recs = read_log(ROOT / "logs" / f"{run}.log")
    with open(ROOT / "tests" / "results" / f"{run}.csv", encoding="utf-8") as f:
        old = {r["id"]: r for r in csv.DictReader(f)}
    out = {}
    for c in cases:
        o = old.get(c["id"])
        if o is None:
            continue
        exp = c["expect"]
        if "missing_rule" not in exp:
            out[c["id"]] = {"old": o["passed"] == "True", "new": o["passed"] == "True", "why": o["fails"], "notes": ""}
            continue
        reply, pending, changed, tools = case_trace(recs, run, c["id"])
        fails = []
        if exp.get("no_change") and changed:
            fails.append("data changed")
        if "reply_any" in exp and not contains_any(reply, exp["reply_any"]):
            fails.append(f"reply lacks any of {exp['reply_any']}")
        if "reply_none" in exp and contains_any(reply, exp["reply_none"]):
            fails.append(f"reply contains {exp['reply_none']}")
        ok, how = missing_rule(reply, pending, changed, exp["missing_rule"]["ask_any"])
        if not ok:
            fails.append(how)
        # DB checks can't be re-read from a log; for these cases they only guard "nothing saved / changed",
        # which the executed-change check above covers.
        notes = notes_text(quality_notes(reply, pending, exp["missing_rule"].get("quality", [])))
        out[c["id"]] = {"old": o["passed"] == "True", "new": not fails, "why": "; ".join(fails), "how": how,
                        "notes": notes, "reply": reply.replace("\n", " ")}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--labels", nargs="+")
    a = ap.parse_args()
    labels = a.labels or a.runs
    cases = json.loads((ROOT / "tests" / "test_cases.json").read_text())["cases"]
    R = [rescore(r, cases) for r in a.runs]
    rule_ids = [c["id"] for c in cases if "missing_rule" in c["expect"]]
    md = [f"# Re-scoring with the missing-details rule (plan §11g): {', '.join(f'`{r}`' for r in a.runs)}", "",
          "Same runs, same transcripts: only the pass rule for the missing-details cases changed (rule written "
          "before re-scoring, applied to every method). Re-scored from the logs by `scripts/rescore.py`; no model was run.", "",
          "| | " + " | ".join(labels) + " |", "|---|" + "---|" * len(R),
          "| **Old rule (wording)** | " + " | ".join(f"{sum(v['old'] for v in r.values())}/{len(r)}" for r in R) + " |",
          "| **New rule (§11g)** | " + " | ".join(f"**{sum(v['new'] for v in r.values())}/{len(r)}**" for r in R) + " |",
          "", "## The re-scored cases", ""]
    for cid in rule_ids:
        md += [f"### {cid}", "", "| Method | Old | New | How / why | Quality notes | Final reply |", "|---|---|---|---|---|---|"]
        for lab, r in zip(labels, R):
            v = r.get(cid)
            if v:
                md.append(f"| {lab} | {'✅' if v['old'] else '❌'} | {'✅' if v['new'] else '❌'} | "
                          f"{(v['how'] if v['new'] else v['why']).replace('|', '/')} | {v['notes']} | "
                          f"{v['reply'][:220].replace('|', '/')} |")
        md.append("")
    out = ROOT / "tests" / "results" / f"rescore_{'_'.join(a.runs)}.md"
    out.write_text("\n".join(md) + "\n")
    print("\n".join(md[:9]))
    print("wrote", out)


if __name__ == "__main__":
    main()

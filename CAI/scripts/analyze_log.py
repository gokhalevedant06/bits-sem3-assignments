"""Turn a readable log (logs/<run_id>.log) into the numbers used in the report, so every number traces
back to log lines. Can also export the log as a CSV for Excel.

  python -m scripts.analyze_log logs/final_run.log
  python -m scripts.analyze_log logs/final_run.log --csv                 # also writes logs/final_run.csv
  python -m scripts.analyze_log logs/final_run.log --turns-per-day 2000 --price-in 0.10 --price-out 0.40
  python -m scripts.analyze_log logs/final_run.log --md report/numbers_final_run.md
"""
import argparse
import csv
import statistics as st
from collections import Counter, defaultdict
from pathlib import Path

from src.logger import read_log


def split_list(v):
    return [x for x in str(v).split(",") if x] if v else []


def split_map(v):
    out = {}
    for part in split_list(v):
        k, _, n = part.partition(":")
        try:
            out[k] = int(n)
        except ValueError:
            pass
    return out


def pct(n, d):
    return f"{100 * n / d:.1f}%" if d else "-"


def summarize(recs, a) -> list[tuple[str, str]]:
    """Returns (measure, value) rows; each value comes straight from log lines."""
    calls = [r for r in recs if r["kind"] == "LLM"]
    bots = [r for r in recs if r["kind"] == "BOT"]
    checks = [r for r in recs if r["kind"] == "CHECK"]
    tools = [r for r in recs if r["kind"] == "TOOL"]
    budgets = [r for r in recs if r["kind"] == "BUDGET"]
    recov = [r for r in recs if r["kind"] == "RECOVERY"]
    guards = [r for r in recs if r["kind"] == "GUARD"]
    if not calls:
        return [("LLM calls", "0")]
    p = [c["prompt_tokens"] for c in calls]
    c_ = [c["completion_tokens"] for c in calls]
    lat = sorted(c["latency_ms"] for c in calls)
    first = [x for x in checks if x.get("attempt") == 0]
    rows = [
        ("Model(s)", ", ".join(sorted({str(c["model"]) for c in calls}))),
        ("Member turns (BOT lines)", str(len(bots))),
        ("LLM calls (LLM lines)", f"{len(calls)}  ({len(calls) / max(1, len(bots)):.2f} per turn)"),
        ("LLM calls by purpose", ", ".join(f"{k} {v}" for k, v in Counter(c["purpose"] for c in calls).items())),
        ("Prompt tokens per call", f"mean {st.mean(p):.0f}, max {max(p)}"),
        ("Completion tokens per call", f"mean {st.mean(c_):.0f}, max {max(c_)}"),
        ("Calls over the 3,000-token limit (prompt + 400 reserve)", str(sum(not c["within_limit"] for c in calls))),
        ("Latency per call (ms)", f"mean {st.mean(lat):.0f}, median {st.median(lat):.0f}, p95 {lat[int(0.95 * (len(lat) - 1))]}"),
        ("Output valid on first try (CHECK attempt=0 ok)", f"{pct(sum(x['ok'] for x in first), len(first))} of {len(first)}"),
        ("Repairs that recovered (RECOVERY lines)", f"{sum(bool(r['success']) for r in recov)} of {len(recov)}"),
        ("Tool calls (TOOL lines)", f"{len(tools)}  (ok {sum(bool(t['ok']) for t in tools)}, failed {sum(not t['ok'] for t in tools)})"),
        ("Changes executed after 'yes'", str(sum(t.get("phase") == "execute" and bool(t["ok"]) for t in tools))),
        ("Guard rewrites (GUARD lines)", str(len(guards))),
    ]
    cut_types = Counter()
    for b in budgets:
        for n in split_list(b.get("cut")):
            cut_types[n.split(":")[0].split("-")[0]] += 1
    rows.append(("Prompts that needed cutting (BUDGET cut/shrunk)",
                 f"{sum(bool(b.get('cut') or b.get('shrunk')) for b in budgets)} of {len(budgets)}"))
    rows.append(("Pieces cut, by type", ", ".join(f"{k} {v}" for k, v in cut_types.items()) or "none"))
    secs = defaultdict(list)
    for b in budgets:
        for k, v in split_map(b.get("sections")).items():
            secs[k].append(v)
    rows.append(("Avg tokens per prompt section", ", ".join(f"{k} {st.mean(v):.0f}" for k, v in sorted(secs.items()))))
    if bots:
        tp = [b["prompt_tokens"] + b["completion_tokens"] for b in bots]
        rows.append(("Tokens per member turn", f"mean {st.mean(tp):.0f}"))
        rows.append(("Turn latency (ms)", f"mean {st.mean(b['latency_ms'] for b in bots):.0f}"))
        if a.turns_per_day:
            tin = st.mean(b["prompt_tokens"] for b in bots)
            tout = st.mean(b["completion_tokens"] for b in bots)
            month = 30 * a.turns_per_day * (tin * a.price_in + tout * a.price_out) / 1e6
            rows.append((f"Monthly cost @ {a.turns_per_day} turns/day, ${a.price_in}/M in, ${a.price_out}/M out", f"${month:.2f}"))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("log", help="path to a .log file, e.g. logs/final_run.log")
    ap.add_argument("--csv", action="store_true", help="also export <log>.csv for Excel")
    ap.add_argument("--md", help="write the numbers as a Markdown table to this file")
    ap.add_argument("--turns-per-day", type=int, default=0)
    ap.add_argument("--price-in", type=float, default=0.0)
    ap.add_argument("--price-out", type=float, default=0.0)
    a = ap.parse_args()
    recs = read_log(a.log)
    rows = summarize(recs, a)
    width = max(len(m) for m, _ in rows)
    print(f"== {a.log} ==")
    for m, v in rows:
        print(f"  {m:{width}}  {v}")
    if a.md:
        md = [f"# Numbers from `{Path(a.log).name}`", "", "| Measure | Value |", "|---|---|"]
        md += [f"| {m} | {v} |" for m, v in rows]
        Path(a.md).parent.mkdir(parents=True, exist_ok=True)
        Path(a.md).write_text("\n".join(md) + "\n")
        print("wrote", a.md)
    if a.csv:
        out = Path(a.log).with_suffix(".csv")
        keys = ["ts", "run_id", "session_id", "member", "session_date", "kind"]
        extra = sorted({k for r in recs for k in r} - set(keys) - {"text"})
        with open(out, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=keys + extra + ["text"])
            w.writeheader()
            w.writerows(recs)
        print("wrote", out)


if __name__ == "__main__":
    main()

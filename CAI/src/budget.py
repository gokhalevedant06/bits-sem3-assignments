"""Special challenge - small context window.

Every LLM call must fit in 3,000 tokens INCLUDING 400 kept for the reply, so the input may use
    3000 - 400 - template overhead  (~2,560) tokens.

The prompt is built from labelled pieces. Each piece has a priority. Two strategies:

  priority (ours)  - always keep the 'must' pieces (rules + tools, the member's message, pending action,
                     latest tool result). Then add the rest in priority order while they fit; long tool
                     results are shrunk first. Anything that doesn't fit is CUT and logged.
  fifo (baseline)  - keep everything in natural order and drop the OLDEST pieces first until it fits
                     (what a naive chat app does).

build() returns the messages plus a report {used, limit, per-section tokens, cut: [...]}, which the
manager writes to the log for every call - so the log shows exactly what was cut each turn.
"""
from dataclasses import dataclass

from . import tokens


@dataclass
class Piece:
    name: str          # e.g. "memory:nickname", "turn-3", "obs-1"
    role: str          # system | user | assistant
    text: str
    priority: int      # 0 = must keep, higher = cut first
    order: int         # position in the final prompt
    min_tokens: int = 0  # if > 0, piece may be shrunk to this size instead of being cut


def build(pieces: list[Piece], limit: int, strategy: str = "priority"):
    cost = lambda p: tokens.count(p.text) + tokens.PER_MESSAGE  # noqa: E731
    base = 2
    cut, shrunk = [], []
    if strategy == "fifo":
        chosen = sorted(pieces, key=lambda p: p.order)
        # drop oldest non-system pieces until it fits (system rules and current message are never dropped)
        while sum(map(cost, chosen)) + base > limit:
            victim = next((p for p in chosen if p.priority > 0), None)
            if victim is None:
                break
            chosen.remove(victim)
            cut.append(victim.name)
    else:
        must = [p for p in pieces if p.priority == 0]
        used = sum(map(cost, must)) + base
        chosen = list(must)
        # if even the must-keep pieces are too big, shrink the shrinkable ones (old tool results first)
        for p in sorted(must, key=lambda p: p.order):
            if used <= limit:
                break
            if p.min_tokens:
                before = cost(p)
                p.text = tokens.truncate(p.text, p.min_tokens)
                used -= before - cost(p)
                shrunk.append(p.name)
        for p in sorted((p for p in pieces if p.priority > 0), key=lambda p: (p.priority, -p.order)):
            c = cost(p)
            if used + c <= limit:
                chosen.append(p)
                used += c
            elif p.min_tokens and used + p.min_tokens + tokens.PER_MESSAGE <= limit:
                p.text = tokens.truncate(p.text, p.min_tokens)
                chosen.append(p)
                used += cost(p)
                shrunk.append(p.name)
            else:
                cut.append(p.name)
        chosen.sort(key=lambda p: p.order)

    # merge consecutive pieces with the same role into one chat message
    messages = []
    for p in chosen:
        if messages and messages[-1]["role"] == p.role:
            messages[-1]["content"] += "\n\n" + p.text
        else:
            messages.append({"role": p.role, "content": p.text})
    sections: dict[str, int] = {}
    for p in chosen:
        key = p.name.split(":")[0].split("-")[0]
        sections[key] = sections.get(key, 0) + cost(p)
    report = {"strategy": strategy, "limit": limit, "used": tokens.count_messages(messages),
              "sections": sections, "cut": cut, "shrunk": shrunk}
    return messages, report

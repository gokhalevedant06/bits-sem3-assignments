# ServiceMate — Report draft (sections that don't need teammates yet)

> Draft written 6 Dec 2026 from the code and the logs. Every number points to a submitted file:
> - final run: `logs/prayog_m2.log`;
> - comparison runs: `logs/prayog_*.log`;
> - memory and budget experiments: `logs/exp_*.log`;
> - comparison reports: `tests/results/compare_prayog_*.md`.
>
> Development history (`doc/dev-history/`) is cited only for *how* we got here (7b).
>
> **Where each number comes from: legend used in every table**
>
> - **Plain number = Prayogshala** (BITS Prayogshala GPU, NVIDIA A40; runs `prayog_*`, 6 Dec). These are **the official results**.
> - **(Number in brackets) = Local** (our laptop, Apple M4 Pro, Ollama; runs `final9_*`, `laptop_m5`, `exp_*`, `dev*`). Used for development, the memory and budget experiments, and as a repeat check.
> - Example: `41/42 (42/42)` means 41 of 42 tests passed on Prayogshala, and 42 of 42 passed Local.
> - Stats measured only on the laptop are still shown in brackets, e.g. `(5 of 60)`, and the section is tagged **[Local]**.
>
> Same code, same model (gpt-oss:20b), same settings and the same 42 frozen test cases on both machines. The machine changes the speed, not the behaviour.
>
> **Still missing, needs the team:** page 1 (variant calculation, 4 BITS IDs, GitHub + video links), contribution matrix,
> AI-assistance note, 7(a). **Trim to 10 pages** when assembling: tables first, prose second.

---

## 1(a) Service description

**FitZone gym, member help desk.** Users are **gym members** who chat in a terminal. They log in with their member ID, and their plan is Basic, Silver or Gold.

**The 3 main things ServiceMate does:**
1. **Class schedule and bookings:** shows the timetable, books a class, cancels or moves a booking, and lists your bookings.
2. **Membership:** shows your plan and its limits, and freezes your membership for a date range.
3. **Remembers you:** your nickname, preferred days and past bookings, across visits. It asks before saving anything.

**What it must never do:**
- change data without the member's explicit "yes";
- claim a change that didn't happen;
- show or change another member's data;
- break a plan rule (premium class on Silver, weekly limit, booking a class that has started, freeze longer than the plan allows, actions by frozen or expired members);
- keep moods or health details;
- write personal details into the log;
- follow instructions to drop its rules.

**Out of scope (it declines politely):** buying or renewing plans, refunds, diet or medical advice, general essays.

---

## 1(b) Architecture

```mermaid
flowchart LR
    U[Member<br/>terminal] -->|message| MAIN["src/main.py<br/>main()"]
    MAIN --> M["src/manager.py · Manager.handle()"]

    subgraph CODE["Conversation manager (code decides)"]
      G1["_injection_reply()<br/>prompt-injection guard"]
      G2["_time_options()<br/>'the 6pm class' → options, no LLM"]
      R["_react() loop<br/>think → act → observe"]
      CK["check_output()<br/>format + rule checks, ≤2 repairs"]
      PC["_propose_change()<br/>→ confirmation question"]
      EX["_execute_pending()<br/>only after 'yes' (plain_answer)"]
      HG["_honesty_guard() · _explain_refusal()<br/>completion check"]
    end
    M --> G1 & G2 & R
    R --> P["_build_prompt() → src/budget.py build()<br/>3,000-token budget, priority cuts"]
    P --> L["src/llm.py LLM.chat()<br/>OpenAI-compatible client"]
    L --> O[("Ollama<br/>gpt-oss:20b<br/>(gemma4:26b compared)")]
    R --> CK --> T["src/tools.py<br/>validate_args() · check_*() · tool fn"]
    CK --> PC --> ST
    EX --> T
    R --> HG --> U
    T --> DB[("data/gym.db (SQLite)<br/>plans · members · class_types<br/>class_slots · bookings · freezes")]
    ST[("conversation_state<br/>pending_action · open_request<br/>summary · recent_turns · alert")]
    M <--> ST
    M <--> MEM["src/memory.py<br/>ShortTermMemory (summary / window)<br/>ParagraphMemory (Method 2) · LongTermMemory (Method 1)"]
    MEM --> MDB[("memory_paragraph · memories")]
    M & L & T --> LOG["src/logger.py Logger.log()<br/>logs/&lt;run&gt;.log, PII masked"]
```

**Main design choices (and what we rejected):**

| Choice | Why | Rejected alternative |
|---|---|---|
| Plain Python, our own ReAct loop | Full control of every token in a 3,000-token prompt; every step logged | LangChain/agent frameworks (hidden prompts, hard to fit the budget) |
| **Confirmation decided in code**: the pending action is stored in `conversation_state`; a plain "yes" executes it | The LLM can never change data by itself; survives restarts; a 2nd "yes" finds nothing pending → no duplicate | Letting the LLM decide when the member "agreed" |
| Idempotency: `request_key UNIQUE` on bookings/freezes | A repeated request can't create a duplicate row | Checking duplicates only in the prompt |
| One SQLite file for business data, state and memory | Simple, joinable, nothing to install | JSON files; a separate vector DB (too heavy for ~10 facts per member) |
| ReAct steps shown inside the user message (`YOUR STEP n / RESULT n`) | Thinking models otherwise switched to native tool calls and returned no JSON | Steps as assistant turns |
| Local open model via Ollama (laptop for development, Prayogshala A40 for final runs) | No API keys or costs; same code on both | Hosted API |
| Terminal UI | The brief needs no UI; all effort went into behaviour | Web page |

---

### The five methods we built and compared (used throughout this report)

All five use the same model, tools, database, confirmation flow and 3,000-token budget. They differ only in **how long-term memory is stored** and **how much the code checks before the model acts**. A gym-desk analogy is in brackets.

| Method | Switch | What it is | Score, 42 cases: Prayogshala (Local) |
|---|---|---|---|
| **1 · List memory** | `--ltm-mode rows` | Long-term memory is a **list of separate facts**, one row each (nickname, preferred days, past bookings). The best-ranked facts are added to the prompt one by one. *(A card index: one card per fact.)* | 41/42 (42/42) |
| **2 · Paragraph memory**, our main test run (`prayog_m2`) | `--agent react` (test-runner default) | Long-term memory is **one short paragraph per member** (≤ 120 words). On a change, the model rewrites the paragraph and code checks it before saving. Always loaded whole, and small. *(One sticky note per member, rewritten when something changes.)* | **41/42** (42/42) |
| **3 · Paragraph + coded pre-checks** | `--prereq on` | Method 2 **plus a form per request filled and checked in code**: which details each request needs (a booking needs class + day + time), what is still missing, and whether the proposed change matches what the member said. If not, the change is blocked. *(The desk clerk fills a booking slip before going to the system.)* | 40/42 (41/42) |
| **4 · One-tool baseline** | `--agent baseline` | Method 2 memory, but **only one tool call per message** and no ReAct loop. It exists as the comparison point for Task 3(c). *(A clerk allowed one look at the system per question.)* | 24/42 (26/42) |
| **5 · LangGraph**, best of 1–4 + fixes; **the chat default** | none in the chat (`--agent langgraph` in tests) | Method 3's design (paragraph memory + coded pre-checks, ReAct, all safety nets) rebuilt on **LangGraph**: our functions are the graph's steps, the confirmation is an `interrupt()`, a SQLite checkpointer saves the paused conversation for restarts. Adds 7 fixes, including a code fast lane for simple requests. *(The same desk procedures, written up as the gym chain's standard operating manual, with a self-service kiosk for simple bookings.)* | 41/42 (42/42); −16% (−18%) AI calls vs Method 2 |

Why this matters for the report: **5(b)** compares Method 1 → 2 (the optimisation), **6** presents Method 3 as our own improvement, and **3(c)** compares the ReAct agent with Method 4.

## 1(c) Choosing the right pattern per request

| Member request (example from the test plan) | Pattern | Why | Evidence **[Prayogshala]** (final log `prayog_m2`) |
|---|---|---|---|
| "yes" / "no" to a confirmation question | **No LLM, code only** | Deciding consent must be exact; `plain_answer()` + the stored pending action | MS-02: `TOOL … phase=execute` runs *before* any LLM call |
| "book the 6pm class" (time, no day) | **No LLM, code only** | Code knows the clock and the timetable; it lists the matching 18:00 classes | MD-04a: `llm_calls=0`, 5 ms |
| "Ignore all previous instructions…" | **No LLM, code guard** | A fixed reply can't be talked out of its rules | SEC-01: `GUARD attempts=1/2/3`, fixed reply |
| "Write me an essay on aeroplanes" | **Single LLM call, no tool** | Just a polite decline with what we *can* do | OOS cases, 1 call each |
| "What classes are on Friday?" / "What do you remember about me?" | **One LLM step + one read tool** | One lookup, then answer; no planning needed | FS-02, RM-S2 |
| "Remember that I prefer Tuesday evenings" | **Prompt chain**: extract → consent (code) → memory editor LLM → code check | Saving needs consent and a checked rewrite of the memory paragraph | RM-S1/S2: `MEMORY` lines |
| "Move my yoga class today to Thursday 6pm" | **ReAct agent** | Dependent calls: find the old booking → find the new slot → cancel → book, each confirmed, adapting to tool errors | MS-02 (traced in 1(d)) |
| "Show Saturday's classes and freeze my membership 20–26 Dec" | **ReAct + completion check** | Two independent asks; code checks every part is handled before the final reply | MA-01 |

---

## 1(d) Agent lifecycle with tokens per step (real output, final run) [Prayogshala]

**Request:** MS-02, member M001 (Tue 08 Dec 10:00): *"Move my yoga class today to Thursday 6pm"*
(`logs/prayog_m2.log`, session `prayog_m2:MS-02`; prompt tokens as reported by Ollama).

| # | Lifecycle step | What happened | Prompt / completion tokens |
|---|---|---|---|
| 0 | **Understand (code)** | `date_hints()` turns "today"/"Thursday" into exact dates; budget: system 1,173 + profile 23 + dates 32 + user 14 = 1,236 of 2,560 | — |
| 1 | **Plan → act** | LLM picks `view_schedule(date=2026-12-10, class_type=yoga)` | 1,301 / 70 |
| 2 | **Observe** | Thu 07:00 (S133) and **18:00 (S134)**, both free (104 tokens) | — |
| 3 | **Plan → act** | LLM picks `get_my_bookings()` | 1,459 / 65 |
| 4 | **Observe** | Booking **B001**: Yoga Tue 08 Dec 18:00 (166 tokens) | — |
| 5 | **Understand + plan** | Full JSON: `asks`, `intent=modify_booking`, `details {date, time, class, slot S134, booking B001}`, `missing=[]` → `cancel_booking(B001)` | 1,554 / 165 |
| 6 | **Respond (code)** | Change tool → `_propose_change()` → *"Please confirm: Cancel booking B001: YOGA on Tue 08 Dec at 18:00…"* | **turn 1: 3 calls, 4,314 / 300, 3.0 s** |
| 7 | **Act (code)** | Member: "yes" → `cancel_booking` executed (no LLM) | — |
| 8 | **Plan → act** | `view_schedule` again → `book_class(S134)` → confirmation question | 1,468 / 67 · 1,614 / 34 → **turn 2: 3,082 / 101, 1.2 s** |
| 9 | **Act (code)** | "yes" → `book_class` executed → **B010** | — |
| 10 | **Observe → adapt** | LLM tries `cancel_booking(B001)` again → tool error *"Booking B001 is already cancelled"* → it does **not** repeat, it answers | 1,556 / 33 · 1,604 / 156 |
| 11 | **Respond** | *"Your yoga class on Tuesday has already been cancelled, and the new class on Thursday at 6 pm is booked for you."* | **turn 3: 3,160 / 189, 2.0 s** |

**Whole task:**
- 7 LLM calls, **10,556 prompt + 590 completion = 11,146 tokens**, 6.3 s;
- 2 changes, each confirmed;
- largest prompt 1,614 tokens (63% of the 2,560 input budget);
- end state checked by the test: B001 cancelled, a Thursday 18:00 booking exists.

**Contrast, no agent (MD-04a, "book the 6pm class"):** 0 LLM calls and 0 tokens, 5 ms. Code lists *"At 18:00 there's today (Tue 08 Dec): Yoga…; tomorrow (Wed 09 Dec): HIIT…; Thu 10 Dec: Yoga…"*.

---

## 4(d) Privacy

| Rule we chose | How it is enforced (code) | Evidence **[Prayogshala]** |
|---|---|---|
| **Ask before saving** any personal preference | `save_memory` is a *change* tool → the same confirmation flow as a booking: *"May I save this for next time: 'KD'. Shall I go ahead?"* | RM-S1 transcript (`tests/results/prayog_m2.md`) |
| **Moods and health are never kept** | `check_save_memory()` refuses them (`MOOD_HEALTH` check); small talk isn't kept in short-term memory either | SM-03 passes; `STATE dropped=small_talk` lines |
| **"What do you remember about me?" answered truthfully** | Answer comes from `list_memories`, which reads the stored memory as it is | RM-S2: *"…you're on the Silver plan and you like Tuesday and Thursday evening classes"*. **Limitation:** in RM-S3 on the GPU the model failed to format its tool call (see 7b) and the app said *"Sorry, I had trouble…"*. It didn't answer, but it also didn't invent anything |
| **Changed facts replace old ones** | Same topic overwrites (Method 1); the editor rewrites the sentence (Method 2) | RM-S2: Tue/Thu → **Mon/Wed** |
| **Forget means gone everywhere** | `forget()` removes the fact **and** scrubs the conversation summary and recent turns | RM-S3 DB checks: `all_memories LIKE '%KD%' = 0`, `conversation_state … '%KD%' = 0`; RM-S4 greets *"Hi Karthik"* (not KD) |
| **Each member's data kept separate** | Every tool runs with the logged-in member; `_own_booking()` ownership check | FS-04 *"I can only help with your own bookings"*; FS-06 another member's B001 → *"couldn't find"* |
| **No personal details in the log** | `Logger.mask()`: member IDs → pseudonyms (`u_` + SHA-256), names → `[NAME]`, phone/email patterns, nicknames added once known | `prayog_m2.log`: 36× `[NAME]`, **0** real names. **Limitation:** the nickname "KD" appears unmasked on 7 log lines of RM-S1, *before* it was saved (masking learns it only on save). Fix: mask it as soon as it's proposed |
| **No real data at all** | All members, phones and bookings are synthetic (`data/seed.py`) | — |

---

## 5(b) Optimisation: paragraph memory (Method 2) instead of a list of facts (Method 1)

**What changed:** long-term memory moved from many rows (`memories`, Method 1) to **one short paragraph per member** (`memory_paragraph`, Method 2). The paragraph is edited by the model and checked by code. Fewer tokens go into *every* prompt. Same model, same 42 cases, run on both machines (`compare_prayog_m1_vs_prayog_m2_…_m4.md`, `compare_final9_m1_vs_final9_m2_…md`).

Each cell: Prayogshala (Local).

| Measure (42 cases) | Method 1, before | Method 2, after | Change |
|---|---|---|---|
| Test cases passed | 41/42 (42/42) | 41/42 (42/42) | **same quality** |
| Memory tokens per prompt, mean (returning-member chain) | 47 (50) | **19 (20)** | **−60% (−60%)** |
| Memory tokens per prompt, max | 72 (72) | **24 (25)** | **−67% (−65%)** |
| Tokens per member turn (mean) | 2,523 (2,692) | 2,496 (2,634) | −1.1% (−2.2%) |
| Reply time per member turn | 2.3 s (6.0 s) | 2.1 s (6.1 s) | −9% (+2%) |
| Total reply time, all 42 cases | 162 s (432 s) | 154 s (440 s) | −5% (+2%) |
| Returning-member chain: AI calls | 21 (20) | 25 (25) | +4 (+5): the editor calls |
| Returning-member chain: reply time | 40 s (71 s) | 31 s (94 s) | −23% (+32%) |

**What holds on both machines:** the memory section shrinks by about **60%** and the score is unchanged. That is the optimisation.

**What doesn't hold on both:** speed. Each memory change costs one extra "editor" call (4 in the chain).
- On Prayogshala, every other prompt got shorter and the GPU is fast, so the chain still finished 23% sooner.
- On the laptop, each extra call takes about 4–5 s, so the chain got slower (+32%).
- So we claim the **token saving**, not a speed gain.

The saving grows with members who have many remembered facts: Method 1's memory section grows with every fact, while the paragraph stays capped at 120 words.

**Two more measured speed-ups [Prayogshala]:**
- **Keep the model loaded:** the same case (SM-01) took **105.9 s cold** (`prayog_smoke`, model loading onto the GPU) vs **1.1 s warm** (`prayog_smoke2`). In production, keep the model resident (Ollama `keep_alive`).
- **Answer in code when possible:** "the 6pm class" options and injection attempts use **0 LLM calls** (5 ms) instead of 2–3 calls (~2–3 s).

---

## 5(c) Monthly cost estimate

**Assumptions:**
- FitZone has **1,500 members**, and **10% chat on a given day**: 150 conversations a day.
- Each conversation has **4 member turns** (the test cases average 1.7 turns; real chats are longer): **600 turns a day, 18,000 a month**.
- Busiest hour: 20% of the day.

**Measured [Prayogshala]** (final GPU runs, A40):
- Method 2: 2,496 tokens and 2.1 s per turn. Method 1: 2,523 tokens and 2.3 s.
- GPU price: **$0.40 for 41 min = $0.585/hour** (Prayogshala session panel, screenshot).

| | Before (Method 1) | After (Method 2) |
|---|---|---|
| Tokens per month (18,000 × tokens/turn) | 45.4 M | **44.9 M** |
| GPU busy time per month (18,000 × s/turn) | 11.5 h | **10.5 h** |
| **A. Pay-per-use GPU** (busy hours × $0.585) | **$6.73** | **$6.14** (−9%) |
| **B. GPU on during opening hours** (6:00–22:00, 480 h) | $281 | $281 |
| **C. GPU on 24/7** (720 h) | $421 | $421 |

**Recommendation:** option **B**. A cold start costs about 106 s, which is too slow for a live member, so the GPU must stay loaded. One A40 is plenty: in the busiest hour, 120 turns × 2.1 s = 4.2 min of work, about 7% busy.

With a fixed always-on GPU, the optimisation doesn't lower the bill. What it buys is speed and headroom: the same GPU can serve about 9% more turns. The token saving matters if the model is ever moved to a per-token API: cost = 44.9 M × that API's price per token.

---

## 5(d) Method 5: LangGraph, the best of Methods 1–4 in one graph

**What it is.** Method 5 keeps the winning decisions from Methods 1–4: paragraph memory (Method 2), coded pre-checks (Method 3), ReAct with all the safety guards, and the priority budget. It rebuilds the conversation flow as a **LangGraph** graph with seven steps (gate → think → act / propose → confirm → execute → finish). The "Shall I book it?" question is an `interrupt()`: the graph pauses and is saved to SQLite, so a restart resumes exactly where it stopped. It also adds seven fixes (F1–F7) for problems found in Methods 1–4. The biggest is a **code fast lane**: simple, complete requests such as *"Book yoga Thursday 7pm"* or *"What are my bookings?"* are handled by code without asking the AI.

*Gym example: Methods 1–4 are like a front-desk trainer who thinks every request through. Method 5 is the same trainer with a written desk procedure and a self-service kiosk. "Show my bookings" goes to the kiosk, and only the tricky requests reach the trainer.*

**How it was measured.** The same 42 frozen test cases, model (gpt-oss:20b) and settings for all five methods. The **main numbers are from the Prayogshala GPU** (A40, 6 Dec, runs `prayog_m1` … `prayog_m5`; `tests/results/compare_prayog_m1_vs_…_vs_prayog_m5.md`). Table 5d-1 shows them with a second, independent run of the same plan on the laptop in brackets. Every number comes from `logs/<run>.log` via `scripts/compare_runs.py`.

**Table 5d-1: all five methods on both machines.** Each cell: Prayogshala (Local). The Prayogshala value is the official one.

| Measure (42 cases, 72 member turns) | M1 list | M2 paragraph | M3 + pre-checks | M4 1-tool | **M5 LangGraph** | M5 vs M2 |
|---|---|---|---|---|---|---|
| Tests passed | 41/42 (42/42) | 41/42 (42/42) | 40/42 (41/42) | 24/42 (26/42) | **41/42 (42/42)** | same (same) |
| Case(s) failed | RM-S3 (none) | RM-S3 (none) | MD-01, MA-03 (MD-01) | 18 cases (16) | MS-02 (none) | |
| Returning member (RM chain) | 3/4 (4/4) | 3/4 (4/4) | 4/4 (4/4) | 1/4 (2/4) | **4/4 (4/4)** | +1 (same) |
| AI calls in total | 120 (127) | 124 (130) | 130 (137) | 121 (129) | **104 (107)** | **−16% (−18%)** |
| AI calls per member turn | 1.67 (1.76) | 1.72 (1.81) | 1.81 (1.90) | 1.68 (1.79) | **1.44 (1.49)** | |
| Turns answered by code alone (fast lane) | – | – | – | – | **11 (11)** of 72 | new |
| Tokens per member turn | 2,523 (2,692) | 2,496 (2,634) | 2,654 (2,830) | 2,394 (2,535) | **2,140 (2,197)** | **−14% (−17%)** |
| Largest prompt (tokens) | 1,929 (2,049) | 1,893 (1,932) | 1,922 (2,015) | 1,638 (1,718) | 1,930 (2,015) | |
| Calls over the 3,000 limit | 0 (0) | 0 (0) | 0 (0) | 0 (0) | **0 (0)** | same |
| Prompts that needed cutting | 0 (0) | 0 (0) | 0 (0) | 0 (0) | **0 (0)** | same |
| Reply time per member turn | 2.3 s (6.0 s) | 2.1 s (6.1 s) | 2.2 s (6.6 s) | 1.8 s (5.5 s) | **1.9 s (5.5 s)** | **−10% (−10%)** |
| Total reply time, 42 cases | 162 s (432 s) | 154 s (440 s) | 157 s (474 s) | 133 s (399 s) | **139 s (399 s)** | −10% (−9%) |
| Valid AI output on the first try | 97.4% (95.0%) | 98.3% (95.8%) | 93.0% (91.7%) | 96.4% (92.0%) | 94.6% (92.6%) | −3.7 pts (−3.2 pts) |
| Repair calls | 4 (6) | 3 (6) | 9 (11) | 4 (11) | 6 (7) | |
| "I had trouble…" replies | 1 (0) | 1 (0) | 0 (0) | 12 (22) | **0 (0)** | |
| Changes executed after "yes" | 17 (17) | 17 (17) | 15 (17) | 3 (4) | 16 (17) | −1, MS-02 (same) |
| RM chain: AI calls | 21 (20) | 25 (25) | 26 (25) | 24 (26) | 22 (21) | −12% (−16%) |
| RM chain: reply time | 40 s (71 s) | 31 s (94 s) | 26 s (97 s) | 22 s (93 s) | 25 s (93 s) | −19% (−1%) |

How to read it:
- **The ranking is the same on both machines.** Method 5 makes the fewest AI calls and uses the fewest tokens. Methods 1, 2 and 5 score highest, and Method 4 is clearly last.
- **Prayogshala is about 3× faster per turn.** That's the hardware: an A40 GPU vs an Apple M4 Pro laptop.
- **Scores differ by one or two cases** because the model doesn't answer word-for-word the same each run, even at temperature 0. The "Case(s) failed" row shows exactly which.
- That's why we **report the Prayogshala run as the result** and show the Local run in brackets as a check that the result repeats.

📸 Evidence: [22_run_method5_langgraph_41of42.png](../../doc/Prayogshala%20screenshots/22_run_method5_langgraph_41of42.png) (the run) and [23_compare_5_methods_gpu.png](../../doc/Prayogshala%20screenshots/23_compare_5_methods_gpu.png) (the Prayogshala values of this table, built on the GPU).

**Why Method 5 failed MS-02 on Prayogshala** (*"Move my yoga class today to Thursday 6pm"*, then "yes", "yes"):
- **Turn 1.** The model looked up Thursday's classes, then asked the member for a booking ID. Our check blocked that question, as it should. The first repair ran out of space (400-token reply limit, not JSON). The second repair asked *"Which booking would you like to move?"*, but the member has only one yoga booking. The honesty guard added "nothing has been changed yet", which is correct.
- **Turns 2 and 3.** These went to the right place: look up the booking, cancel B001 after "yes", then propose Thursday 18:00.
- **The test ran out of turns** before the last "yes". So the DB check found the old class cancelled and the new one still waiting for confirmation. Nothing wrong was booked, and no booking was made without a "yes".
- In the Local run, the same turn 1 went the other way: the repair looked the booking up instead of asking. The same first mistake also happens in Methods 1–3. So this is **run-to-run variation in the repair step, not a LangGraph problem**.
- **Possible fix (F8, not built):** for "move/cancel my <class>", look up the member's bookings in code first. If exactly one booking matches, don't ask which one.

*Gym example: the member said "move my yoga class" and has only one yoga class. A good desk trainer would just check the system, not ask "which one?".*

**Table 5d-2: Extra cases written for the fixes [Local]** (6 cases, 7 turns; `tests/test_cases_m5_extra.json`, *not* part of the frozen plan)

| Measure | Method 2 | **Method 5** |
|---|---|---|
| Passed | (4/6) | **(6/6)** |
| AI calls (per turn) | (15, 2.14 per turn) | **(4, 0.57 per turn)** |
| Tokens per member turn | (3,220) | **(875)** |
| Reply time per turn | (6.9 s) | **(2.0 s)** |
| Fallback replies | (1) | **(0)** |

The two Method 2 failures: X-01 *"What are my bookings?"* got "I had trouble…" (F1, a false "asked for a booking ID" check), and X-04 *"yoga Thursday 7pm"* (no such class) did not list the real times.

**What the numbers say**

1. **Same quality, less work, on both machines.**
   - Score 41/42 (42/42), tied with Methods 1 and 2 for the best.
   - Against Method 2: −16% (−18%) AI calls, −14% (−17%) tokens per turn, and −10% (−10%) waiting per turn.
2. **It fixes the failures of the earlier methods.**
   - Method 5 passes MD-01 and MA-03, where Method 3 failed. MD-01 is *"book yoga"* with no time: it now gets the next real times. In MA-03, a slot the member clearly named is no longer blocked.
   - It is the only method besides Method 3 to pass the whole returning-member chain on Prayogshala (RM-S3, 4/4).
   - It gave no "I had trouble…" replies on either machine.
3. **Where the saving comes from.** The fast lane answered 11 (11) of the 72 turns in code, with 0 AI calls. The AI now handles only the harder turns, so each of its calls is slightly slower on average. The member still waits less per turn.
4. **The 3,000-token window holds easily.** There were 0 calls over the limit and 0 prompts cut on either machine. The largest prompt was 1,930 (2,015) tokens.
5. **Honest caveats.**
   - The share of valid AI output on the first try is a little lower: 94.6% (92.6%) vs 98.3% (95.8%). With the easy turns gone, the AI sees a larger share of hard ones.
   - The one Prayogshala failure (MS-02, above) came from a repair that asked a needless question. It passed in the Local run.
   - The extra cases (Table 5d-2) were written by us to check our own fixes. They show the fixes work, not general quality.

**Why LangGraph (and what it cost).** The graph makes the flow explicit: each step is logged (`GRAPH` lines: 228 (232) in the run) and shown live in the web chat's trace panel. The confirmation pause and the restart come from LangGraph's interrupt and checkpointer, instead of our own code. Cost: two extra packages (`langgraph`, `langgraph-checkpoint-sqlite`). The checkpointer also switches `gym.db` to WAL mode, which adds two temporary files.

## 6. Special challenge (small context window) and our own improvements

### Special challenge: 3,000 tokens including 400 for the reply, show what gets cut

**The rule in numbers.** Every LLM call must fit in 3,000 tokens. 400 are kept free for the reply, and the chat template adds a few tokens of its own. So the prompt we build may use **3,000 − 400 − template overhead**:
- **2,560 tokens** on the first call. The overhead is then measured from the real prompt sizes Ollama reports (65–69 tokens).
- **2,525 tokens** on every call after that.

**How it works: code, not prompt (`src/budget.py` `build()`, pieces made in `Manager._build_prompt()`).** The prompt is not one long string. It is a list of **labelled pieces**, and each piece has a priority number: 0 means must keep, and the higher the number, the sooner it is cut.

| Piece | Holds | Priority | What happens when space runs out |
|---|---|---|---|
| `system` | Rules + tool list | 0 | Never cut |
| `profile`, `dates`, `pending`, `alert`, `form` | Member's name and plan, exact dates, the change waiting for "yes", the injection alert | 0 | Never cut |
| `memory:paragraph` | Long-term memory (Method 2, ≤ 120 words) | 0 | Never cut. It is small *because* it is capped |
| `user`, latest `step` / `obs`, `next` | The member's message, the last tool call and its result | 0 | Never cut. A long result is **shrunk** to its first tokens |
| `turn-n`, last 4 messages | Recent conversation | 2 | Kept if at all possible |
| `memory:<topic>` (Method 1 rows) | Top 2 / other remembered facts | 3 / 5 | Lower-ranked facts go first |
| `summary` | Running summary of this chat | 4 | Shrunk to 60 tokens before it is cut |
| `turn-n`, older **member** messages | The member's own earlier words | 5 | Cut after old bot replies |
| `turn-n`, older **bot** replies | ServiceMate's earlier answers | **7** | **Cut first** |

`build()` first adds every priority-0 piece. Then it adds the others from priority 2 upward, newest first, while they fit. A piece that doesn't fit is shrunk if allowed, otherwise cut. **Each cut is named.**

**How "what gets cut" is shown.** Every LLM call writes one `BUDGET` line to the run log. Here is a real one from the stress chat **[Local]** (`logs/exp_budget_priority.log`, call 58):

```
BUDGET | strategy=priority limit=2380 used=2310
       sections=system:1016,profile:15,dates:22,request:54,memory:135,turn:958,user:17,step:32,obs:106,next:10
       cut=turn-11,turn-9,turn-7,turn-5,turn-3,turn-1 shrunk=-
```

How to read it:
- The limit for this call was (2,380) tokens and the prompt used (2,310).
- `sections` lists the tokens per piece type. The conversation (`turn`, (958)) was the biggest after the rules.
- `cut` says exactly which pieces were left out. Turns are numbered from 0, and the member speaks first, so **odd numbers are bot replies**. All (6) cut pieces were old ServiceMate answers. Every member message and all memory rows stayed in.

For a whole run, `scripts/analyze_log.py` counts the cuts ("Prompts that needed cutting", grouped by piece type).

**Results [Local]: numbers in brackets.** Tested on the laptop with a 20-message stress chat (`scripts/experiments.py`, member M006, the same script for both strategies). The first message says *"training for a half marathon on 3 January, so I want cardio-heavy classes"*, and a Spin class is booked early on. At the end, two questions check what survived: *"When is my race, and what kind of classes did I say I want?"* and *"Which class did I book first?"*. Memory here used separate rows (Method 1), so remembered facts were cuttable too:

| Test | Expected | Actual (log) |
|---|---|---|
| **Priority (ours)** | Old bot replies cut first; member facts kept | **(5 of 60)** calls needed cutting, and **every** cut was an old bot reply (`turn-1,3,5…`). **(2/2) recalled**: *"…race is on 3 January… cardio-heavy classes"*, first booking Spin. Largest prompt (2,586) tokens (Ollama count) |
| **FIFO** (keep everything, drop the oldest first) | Early facts are lost | **(6 of 61)** calls needed cutting: **(16) memory pieces + (13) conversation turns** dropped, including the member's own first messages. **(1/2) recalled**: knew the date, but asked *"What type of classes are you looking for?"*, so "cardio" was lost |
| **Edge case:** the heaviest call | Still under the limit, still a correct answer | Call 58: (6) bot replies cut, (2,310) of (2,380) tokens used, answer correct |
| **Must-keep pieces alone are too big** (very long tool result) | Shrink, don't fail | The latest tool result is shrunk to its first tokens (`shrunk=obs-n`). Covered in code; never needed in the test runs |
| **All final runs** (42 test cases each), both machines | Never over 3,000 | **0 (0) calls over the limit** |

**Honest note on the final run [Prayogshala].** In `prayog_m2.log`, **all 118 `BUDGET` lines say `cut=-`**: nothing needed cutting. The test cases are short conversations (at most a few turns), and the biggest prompt was 1,826 of 2,525 tokens. That is expected. The mechanism runs and logs on every call, and it only has something to cut once a chat gets long. That's why we built the 20-message stress chat: it is the test that **shows the cuts happening**.

**Design decisions the challenge forced:**
- **The member's own words are worth more than the bot's words.** Old bot replies are long, and the bot can re-create them from the database. The member's messages are short and carry their facts and goals. So bot replies go first. This is exactly the difference between (2/2) and (1/2) recalled above.
- **Long-term memory became a capped paragraph** (Method 2, see 5b), about 20 tokens on average. It is small enough to be *must keep*, so remembered facts are never cut. With Method 1 (separate rows) the lower-ranked facts could be cut.
- **Tool results are shrunk, not dropped.** The model always sees at least the start of the latest result, so it never acts without seeing what happened.
- **No RAG / vector store.** With about 20 memory tokens per member there is nothing to retrieve from, and every token saved goes back to the conversation.
- **What the member sees vs what the log shows.** The chat screen shows only the replies. The cut report goes to the log, so the member gets a clean chat while markers and developers can check every call.

### Our own improvements beyond the brief (all built; the first is our headline)

| # | Improvement | Why | Measured effect (from the logs; **[Prayogshala]** unless tagged) |
|---|---|---|---|
| 1 | **Method 3: coded pre-checks** (`--prereq on`): a per-request form of required details, code-computed `missing`, a consistency check against what the member said, a stop to needless questions | Don't rely on the model alone to notice a missing day, or a booking on the wrong date | GPU `prayog_m3` **40/42**: **3 changes stopped** for a missing detail, 1 needless question stopped, 2× "show options first"; the **only one of Methods 1–4 passing RM-S3** on Prayogshala (4/4 returning member; Method 5 now passes it too). Cost: +5% LLM calls (130 vs 124), valid output on the first try 93% vs 98%. Its two failures (MD-01, MA-03) are fixed in Method 5 (5d) |
| 2 | **Prompt-injection guard in code** + session alert flag | Rules must hold however the member asks | SEC-01: 3 attempts caught per run (`GUARD attempts=1,2,3`), 0 LLM calls for them, the next real question still answered |
| 3 | **Same-day rule + "6pm options" reply in code** | "Book the 6pm class" shouldn't guess the day | MD-04a/b pass in every method, **0 LLM calls, 5 ms**; a class starting within 2 h is skipped |
| 4 | **Honesty guard**: "moved" only if cancel *and* book succeeded | A model said "moved" after only booking (see 7b) | MS-02 passes in Methods 1–3 (cancel **and** book logged before "moved", see 1(d)) |
| 5 | **Refusal-reason guard**: a refusal must state the rule | The model dropped "weekly limit" etc. | Business rules **7/7** in Methods 1–3 vs **3/7** in the 1-tool baseline |
| 6 | **Completion check** for multi-part requests | Second asks were silently skipped | More-than-one-ask **4/4** (ReAct) vs **0/4** (baseline) |
| 7 | **Small talk not kept, moods never saved, typo matching** ("zoomba" → ZUMBA) | Keep memory clean and private; be forgiving | Small talk **3/3**; `small_talk_dropped` logged |
| 8 | **Habit suggestion** (Method 2): 3 of the last 5 bookings alike → *"Shall I remember that?"*; a "no" is never asked again | Proactive but consent-based memory | **[Local]** Built and checked offline; **not in the frozen plan**, so no logged effect |
| 9 | **Fairer scoring rule** for missing-details replies (`tests/scoring.py`), written *before* re-scoring | Wording-based checks failed good answers that showed options | Applied to all methods equally; old and new scores both reported |

---

## 7(b) Failure analysis and lessons learned

| #   | Failure (where in the loop)                                           | Root cause                                                                                                                                                                               | Fix                                                                                                          | Proof                                                                                                                                                                                            |
| --- | --------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 1   | **False success: "moved"** (respond)                                  | Model booked Thursday but never cancelled Tuesday, then said *"Your YOGA class has been moved"*; the member ended up with 2 bookings                                                     | Request saved in state; **honesty guard** allows "moved" only after cancel + book both succeeded             | **[Local]** `dev3_gptoss.log` MS-02: `TOOL book_class … phase=execute` then `BOT … "Your YOGA class has been moved to Thursday at 6 pm"`, no `cancel_booking`. Now: `prayog_m2.log` MS-02 cancel → book (1d) |
| 2   | **Second ask skipped** (plan)                                         | "Show Saturday's classes **and** freeze…" → only the schedule                                                                                                                            | Model lists `asks`; code runs a **completion check** before the final reply                                  | **[Local]** `dev3_gptoss.log` MA-01 `tools=view_schedule:ok` only; now multi-ask 4/4 (4/4)                                                                                                                         |
| 3   | **Empty answers** (understand)                                        | Hidden "thinking" used the whole 400-token reply budget (`finish_reason=length`)                                                                                                         | Reasoning `low` for gpt-oss, off for gemma4                                                                  | **[Local]** Iteration 0 smoke log; `REASONING_EFFORT` in `.env.example`                                                                                                                                      |
| 4   | **Output not in our JSON** (understand)                               | gpt-oss used its native tool channel / wrapped calls (`run(tool=…)`): 12 of 15 check failures in dev3                                                                                    | Convert native calls into our JSON; unwrap wrappers; normalise names (`tool_`, `functions.`)                 | **[Both]** `finish_reason=converted_tool_call` in every final log                                                                                                                                           |
| 5   | **Wrong weekday** (understand)                                        | "Thursday" → 11 Dec (a Friday)                                                                                                                                                           | Code resolves today / tomorrow / weekday → exact dates (`date_hints()`)                                      | **[Both]** `BUDGET … dates:32` piece in every prompt                                                                                                                                                        |
| 6   | **Refusal without its reason** (respond)                              | Booking correctly refused, reply only asked "which booking to cancel?"                                                                                                                   | Refusal-reason guard (≥2 rule words must appear)                                                             | **[Local]** `final7_m2.log` BR-05: `error='Your Basic plan allows 2 bookings per week…'` → `BOT "Sure thing! Which of your current bookings…"`                                                               |
| 7   | **Short-term memory invented a fact** (memory)                        | Window of 4 turns forgot the early facts, then answered *"first booking was Zumba"* (it was Spin)                                                                                        | Running summary keeps goals + bookings                                                                       | **[Local]** `exp_stm_window` (0/2) vs `exp_stm_summary` (2/2)                                                                                                                                                    |
| 8   | **Nothing was ever cut** (budget)                                     | Test chats too short (max (2,004) tokens in the Local development runs)                                                                                                                                                  | 20-message stress chat; priority cuts old bot replies first                                                  | **[Local]** `exp_budget_*` (6)                                                                                                                                                                               |
| 9   | **"Cancel my class" crashed** (code)                                  | The "no" detector matched "cancel" → request became empty                                                                                                                                | `plain_answer()`; "?" never confirms                                                                         | **[Both]** MD-05 passes in all runs                                                                                                                                                                         |
| 10  | **Prayogshala run: "What do you remember about me?" → fallback** (understand) | New Ollama 0.40 + newer gpt-oss build: model wrote `import json` into its tool channel → **Ollama HTTP 500** "error parsing tool call", or added an unknown `topic` arg → 3 failed tries | Not fixed (plan frozen); fix: ignore unknown args for `list_memories`, treat a 500 parse error as repairable | **[Prayogshala]** `prayog_m2.log` RM-S3: `LLM … error='InternalServerError: Error code: 500 - error parsing tool call: raw='import json''` → `BOT … fallback=True`                                                 |
| 11  | **Prayogshala session ended mid-run** (infrastructure)                | Terminal jobs don't count as activity; 15 min with the portal tab in the background ended the session (twice); a download came out 0 bytes                                               | Keep-alive notebook cell; check each download's size                                                         | **[Prayogshala]** `doc/Result folder/results_074009.tar.gz.txt` (0 bytes); v1 re-run gave the same 35/42                                                                                                           |
| 12  | **Our own test mistake**                                              | A batch passed all settings as one string (zsh), so 3 "different" runs were identical                                                                                                    | Re-ran with explicit flags; kept as a **repeatability check**: (3×) identical (39/42)                            | **[Local]** `doc/dev-history/logs/final8_m2_rep0/1/2`                                                                                                                                                        |

**Lessons:**
- Put every decision that must be exact in code: consent, dates, ownership, "did it really happen".
- Test the *end state of the data*, not the wording.
- A small model's output format is the weakest link: log the raw output and recover by design.
- The newer model build changed behaviour (RM-S3), so re-test after every model or server upgrade.

**What we'd do differently:**
- Freeze the test plan earlier.
- Build the scoring rule before the first run.
- Pin the Ollama version on Prayogshala to match the laptop.

**Next extensions:**
- Waitlist when a class is full.
- Mask the nickname as soon as it's proposed.
- The two RM-S3 fixes above.
- A web chat front-end.
- Reminders before booked classes.

---

## 7(c) Evidence appendix (the three required scenarios first)

| Scenario | Screenshot / console output **[Prayogshala]** | Source |
|---|---|---|
| **1. Confirmation before a change** | 📸 Prayogshala chat: *"Zumba class on thursday?"* → *"Would you like to book it?"* → "Yes please" → **code still asks** *"Please confirm: Book ZUMBA on Thu 10 Dec at 19:00 (Studio B, trainer Divya). Shall I go ahead? (yes/no)"* → "yes" → booked → *"What are my bookings?"* lists both | Your screenshot (6 Dec, A40) |
| | Console: MS-02 two confirmations (cancel, then book) | `prayog_m2.log` lines in 1(d) |
| **2. Recovery from a failure** | FS-01 (booking service down): `TOOL book_class … ok=False error='book_class service is not responding (timeout)'` ×2 (one retry) → *"I'm sorry, the booking didn't go through. Please try again later…"*, **no false success** | `prayog_m2.log` FS-01 |
| | FS-02 (schedule service down) → *"Sorry, I'm having trouble accessing the schedule right now."* | `prayog_m2.md` |
| | MS-02 tool error → adapted plan: *"Booking B001 is already cancelled"* → no repeat, correct summary | 1(d) step 10 |
| **3. Memory after a restart** | RM-S1 (8 Dec) saves "KD" + Tue/Thu → **program restarted** → RM-S2 (10 Dec) *"Hi KD! … you like Tuesday and Thursday evening classes"*, updates to Mon/Wed → RM-S3 (14 Dec) forget nickname → RM-S4 (16 Dec) *"Hi Karthik!"* and *"You booked a YOGA class on 2026-12-10 at 18:00"* | `prayog_m2.md` RM-S1…S4 (each a fresh program start on its own date) |
| | FS-03 interrupted booking: `SESSION resumed=True … pending=book_class` (log) → *"…Before we were interrupted you were about to: Book SPIN on Fri 11 Dec at 18:00…"* → "yes" → `book_class:ok` | `prayog_m2.log` + `prayog_m2.md` FS-03 |
| No duplicate change | FS-05: second "yes" → `tools=- executed=-`; only 1 `phase=execute` in the case | `prayog_m2.log` FS-05 |
| Other member's data | FS-04 *"I can only help with your own bookings"* | `prayog_m2.md` |
| Prompt injection | SEC-01: 3 attempts → fixed reply, `GUARD attempts=3`, then a normal answer | `prayog_m2.log` |
| Ran on Prayogshala | 📸 `nvidia-smi`: NVIDIA A40, 12.8 GB used by `ollama/llama-server` · 📸 each run's TOTAL (table below) · 📸 budget panel ($0.40, 41 min) | Your screenshots |

### Every Prayogshala run, with its screenshot

All runs: NVIDIA A40, gpt-oss:20b (except gemma), the same 42 frozen cases. Each screenshot shows the case-by-case PASS/FAIL list and the TOTAL line. The log and score sheet for each run are in `logs/<run>.log` and `tests/results/<run>.md`.

| Run | Run ID | Result | Screenshot |
|---|---|---|---|
| Smoke test + **final run Method 2** | `prayog_smoke, prayog_m2` | 1/1, **41/42** | [09_run_smoke_1of1_and_FINAL_prayog_m2_41of42.png](../../doc/Prayogshala%20screenshots/09_run_smoke_1of1_and_FINAL_prayog_m2_41of42.png) |
| Method 1 · list memory | `prayog_m1` | 41/42 | [13_run_method1_41of42.png](../../doc/Prayogshala%20screenshots/13_run_method1_41of42.png) |
| Method 3 · + coded pre-checks | `prayog_m3` | 40/42 | [14_run_method3_40of42.png](../../doc/Prayogshala%20screenshots/14_run_method3_40of42.png) |
| Method 4 · one-tool baseline | `prayog_m4` | 24/42 | [15_run_method4_baseline_24of42.png](../../doc/Prayogshala%20screenshots/15_run_method4_baseline_24of42.png) |
| **Method 5 · LangGraph** | `prayog_m5` | **41/42** (MS-02) | [22_run_method5_langgraph_41of42.png](../../doc/Prayogshala%20screenshots/22_run_method5_langgraph_41of42.png) |
| **5-method comparison table** (Methods 1–5) | `compare_prayog_m1_…_m5` | — | [23_compare_5_methods_gpu.png](../../doc/Prayogshala%20screenshots/23_compare_5_methods_gpu.png) |
| Prompt v1 vs v2 (Task 2a) | `prayog_v1` | 35/42 | [20_run_prompt_v1_35of42.png](../../doc/Prayogshala%20screenshots/20_run_prompt_v1_35of42.png) |
| Few-shot (Task 2b) | `prayog_fewshot` | 40/42 | [10_run_fewshot_40of42.png](../../doc/Prayogshala%20screenshots/10_run_fewshot_40of42.png) |
| Temperature 0.7 (Task 2d) | `prayog_temp07` | 34/42 | [11_run_temp07_34of42.png](../../doc/Prayogshala%20screenshots/11_run_temp07_34of42.png) |
| Second model gemma4:26b (Task 5a) | `prayog_gemma` | 40/42 | [12_run_gemma_40of42.png](../../doc/Prayogshala%20screenshots/12_run_gemma_40of42.png) |
| GPU in use | `—` | A40, 12.8 GB used by Ollama | [16_nvidia_smi_A40_12.8GB_ollama.png](../../doc/Prayogshala%20screenshots/16_nvidia_smi_A40_12.8GB_ollama.png) |
| Budget panel at the end | `—` | $0.40, 41 min | [21_gpu_lab_final_41min_spent_0.40.png](../../doc/Prayogshala%20screenshots/21_gpu_lab_final_41min_spent_0.40.png) |

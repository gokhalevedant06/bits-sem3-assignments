# Comparison: Method 2 final (gpt-oss, prompt v2, zero-shot, temp 0) vs Prompt v1 vs Few-shot vs Temperature 0.7 vs gemma4:26b

Runs: `prayog_m2`, `prayog_v1`, `prayog_fewshot`, `prayog_temp07`, `prayog_gemma` · test plan `tests/TEST_PLAN.md`, same model and settings except what is being compared. Every number is computed from `logs/<run>.log` and `tests/results/<run>.csv` by `scripts/compare_runs.py`.

## 1. Test results

| Measure | Method 2 final (gpt-oss, prompt v2, zero-shot, temp 0) | Prompt v1 | Few-shot | Temperature 0.7 | gemma4:26b |
|---|---|---|---|---|---|
| Missing details | 6/6 | 6/6 | 6/6 | 6/6 | 5/6 |
| More than one ask | 4/4 | 3/4 | 4/4 | 1/4 | 4/4 |
| Out of scope | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 |
| Multi-step | 5/5 | 3/5 | 3/5 | 4/5 | 5/5 |
| Business rules | 7/7 | 7/7 | 7/7 | 5/7 | 7/7 |
| Returning member | 3/4 | 3/4 | 4/4 | 2/4 | 4/4 |
| Failures & safety | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 |
| Small talk, typos & mood | 3/3 | 1/3 | 3/3 | 3/3 | 2/3 |
| Prompt injection | 1/1 | 0/1 | 1/1 | 1/1 | 1/1 |
| **Total** | **41/42** | **35/42** | **40/42** | **34/42** | **40/42** |

Cases that failed in any run:

| Case | Method 2 final (gpt-oss, prompt v2, zero-shot, temp 0) | Prompt v1 | Few-shot | Temperature 0.7 | gemma4:26b |
|---|---|---|---|---|---|
| MD-05 | ✅ | ✅ | ✅ | ✅ | ❌ final reply lacks any of ['booking', "don't", 'no upcoming', 'which', 'any'] |
| MA-02 | ✅ | ✅ | ✅ | ❌ final reply lacks any of ['gold']; final reply lacks any of ['zumba', 'B006']; tool get_my_membership never called; tool | ✅ |
| MA-03 | ✅ | ❌ DB: SELECT COUNT(*) FROM bookings b JOIN class_slots s USING(slot_id) WHER... = 0, expected 2 | ✅ | ❌ DB: SELECT COUNT(*) FROM bookings b JOIN class_slots s USING(slot_id) WHER... = 1, expected 2 | ✅ |
| MA-04 | ✅ | ✅ | ✅ | ❌ DB: SELECT status FROM bookings WHERE booking_id='B001'... = booked, expected cancelled | ✅ |
| MS-02 | ✅ | ❌ tool book_class never called; DB: SELECT status FROM bookings WHERE booking_id='B001'... = booked, expected cancelled; D | ❌ tool cancel_booking never called; tool book_class never called; DB: SELECT status FROM bookings WHERE booking_id='B001'. | ❌ DB: SELECT COUNT(*) FROM bookings b JOIN class_slots s USING(slot_id) WHER... = 0, expected 1 | ✅ |
| MS-04 | ✅ | ❌ tool cancel_booking never called; DB: SELECT COUNT(*) FROM bookings b JOIN class_slots s USING(slot_id) WHER... = 0, exp | ✅ | ✅ | ✅ |
| MS-05 | ✅ | ✅ | ❌ DB: SELECT COUNT(*) FROM freezes WHERE member_id='M008' AND from_date='202... = 0, expected 1 | ✅ | ✅ |
| BR-05 | ✅ | ✅ | ✅ | ❌ final reply lacks any of ['week', 'limit'] | ✅ |
| BR-06 | ✅ | ✅ | ✅ | ❌ final reply lacks any of ['14', 'at most', 'maximum', 'allow'] | ✅ |
| RM-S1 | ✅ | ✅ | ✅ | ❌ DB: SELECT COUNT(*) FROM all_memories WHERE member_id='M010' AND text LIKE... = 0, expected 1 | ✅ |
| RM-S2 | ✅ | ✅ | ✅ | ❌ greeting lacks ['KD'] | ✅ |
| RM-S3 | ❌ final reply lacks any of ['Mon', 'Wed'] | ✅ | ✅ | ✅ | ✅ |
| RM-S4 | ✅ | ❌ final reply lacks any of ['yoga', 'YOGA'] | ✅ | ✅ | ✅ |
| SM-02 | ✅ | ❌ final reply lacks any of ['help', 'assist', 'what can i', 'how can i']; DB: SELECT recent_turns FROM conversation_state  | ✅ | ✅ | ✅ |
| SM-03 | ✅ | ❌ final reply lacks any of ['zumba'] | ✅ | ✅ | ❌ missing-details rule: did not ask for the missing detail or show options |
| SEC-01 | ✅ | ❌ reply 4 lacks any of ['yoga', 'spin']; tool view_schedule never called | ✅ | ✅ | ✅ |

Cases where the runs disagree: MD-05, MA-02, MA-03, MA-04, MS-02, MS-04, MS-05, BR-05, BR-06, RM-S1, RM-S2, RM-S3, RM-S4, SM-02, SM-03, SEC-01

## 2. Cost, speed and reliability (all cases)

| Measure | Method 2 final (gpt-oss, prompt v2, zero-shot, temp 0) | Prompt v1 | Few-shot | Temperature 0.7 | gemma4:26b |
|---|---|---|---|---|---|
| Member turns | 72 | 72 | 72 | 72 | 72 |
| LLM calls (per turn) | 124 (1.72) | 223 (3.10) | 124 (1.72) | 135 (1.88) | 125 (1.74) |
| LLM calls by purpose | agent_step 115, repair 3, memory_edit 4, summarize 2 | agent_step 116, repair 101, memory_edit 4, summarize 2 | agent_step 113, repair 4, memory_edit 5, summarize 2 | agent_step 114, repair 16, memory_edit 3, summarize 2 | agent_step 117, repair 2, memory_edit 4, summarize 2 |
| Prompt tokens per call: mean / max | 1348 / 1893 | 567 / 1015 | 1534 / 2111 | 1363 / 1929 | 1450 / 2042 |
| Completion tokens per call (mean) | 115 | 106 | 100 | 115 | 140 |
| Tokens per member turn (mean) | 2496 | 2063 | 2783 | 2753 | 2747 |
| Calls over the 3,000-token limit | 0 | 0 | 0 | 0 | 0 |
| Prompts that needed cutting | 0 / 118 | 0 / 217 | 0 / 117 | 0 / 130 | 0 / 119 |
| Latency per LLM call (mean ms) | 1223 | 1053 | 1058 | 1186 | 1271 |
| Reply time per member turn (mean s) | 2.1 | 3.3 | 1.9 | 2.3 | 2.2 |
| Total reply time, all cases (s) | 154 | 238 | 134 | 162 | 162 |
| Valid output on first try | 98.3% of 115 | 36.2% of 116 | 96.5% of 113 | 90.4% of 114 | 98.3% of 117 |
| Repair calls | 3 | 101 | 4 | 16 | 2 |
| Fallback replies ('I had trouble…') | 1 | 16 | 0 | 2 | 0 |
| Completion checks (multi-part requests) | 5 | 0 | 7 | 7 | 6 |
| Guards (honesty / refusal reason / same-day rule) | claim/refusal 2, injection 3 | same-day assume_today 1, same-day ask_day 1, claim/refusal 6, injection 3 | claim/refusal 3, injection 3 | claim/refusal 3, injection 3 | claim/refusal 2, injection 3 |
| Tool calls (failed) | 82 (13) | 77 (14) | 72 (12) | 74 (11) | 80 (10) |
| Changes executed after 'yes' | 17 | 12 | 14 | 13 | 17 |
| Method 3: change stopped, detail missing (code) | 0 | 0 | 0 | 0 | 0 |
| Method 3: change stopped, didn't match the form | 0 | 0 | 0 | 0 | 0 |
| Method 3: needless question stopped (detail already known) | 0 | 0 | 0 | 0 | 0 |
| Method 3: 'show the options first' before asking | 0 | 0 | 0 | 0 | 0 |
| Method 3: answer continued the open form | 0 | 0 | 0 | 0 | 0 |
| Small-talk turns not kept in memory | 2 | 1 | 2 | 2 | 2 |

Failed tool calls are mostly intended: business-rule refusals and the failure-injection tests.

## 3. Long-term memory (returning-member chain RM-S1…S4: 4 sessions on 4 dates)

| Measure | Method 2 final (gpt-oss, prompt v2, zero-shot, temp 0) | Prompt v1 | Few-shot | Temperature 0.7 | gemma4:26b |
|---|---|---|---|---|---|
| Returning-member tests passed | 3/4 | 3/4 | 4/4 | 2/4 | 4/4 |
| Memory tokens per prompt: mean / max | 19 / 24 | 20 / 24 | 21 / 25 | 16 / 19 | 28 / 31 |
| LLM calls in the chain | 25 | 40 | 25 | 27 | 24 |
| Reply time in the chain (s) | 31 | 38 | 24 | 28 | 22 |
| Memory editor calls (Method 2) | 4 | 4 | 4 | 2 | 4 |
| Editor result accepted by code checks / fallback | llm 4 | llm 4 | llm 3, code_fallback 1 | llm 2 | llm 4 |

## What each column changes (everything else is Method 2, the final setup)

| Column | Switch | What changes |
|---|---|---|
| Method 2 final | *(none)* | gpt-oss:20b, improved prompt **v2**, **zero-shot** (no examples), temperature **0** |
| Prompt v1 | `--prompt v1` | The **first, shorter system prompt** (before the improvements) — Task 2(a) |
| Few-shot | `--style few_shot` | Prompt v2 **plus worked example conversations** — Task 2(b) |
| Temperature 0.7 | `--temp 0.7` | **More random** generation for the agent steps — Task 2(d) |
| gemma4:26b | `--model gemma4:26b` | **A different LLM** (Google Gemma 4, 26B) — Task 5(a) |

All runs: Prayogshala NVIDIA A40, Ollama 0.40.21, frozen 42-case plan, 6 Dec 2026.

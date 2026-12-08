# Comparison: Method 1 (list) vs Method 2 (paragraph) vs Method 3 (+pre-checks) vs Method 4 (1-tool) vs Method 5 (LangGraph)

Runs: `final9_m1`, `final9_m2`, `final9_m3`, `final9_m4`, `laptop_m5` · test plan `tests/TEST_PLAN.md`, same model and settings except what is being compared. Every number is computed from `logs/<run>.log` and `tests/results/<run>.csv` by `scripts/compare_runs.py`.

## 1. Test results

| Measure | Method 1 (list) | Method 2 (paragraph) | Method 3 (+pre-checks) | Method 4 (1-tool) | Method 5 (LangGraph) |
|---|---|---|---|---|---|
| Missing details | 6/6 | 6/6 | 5/6 | 6/6 | 6/6 |
| More than one ask | 4/4 | 4/4 | 4/4 | 0/4 | 4/4 |
| Out of scope | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 |
| Multi-step | 5/5 | 5/5 | 5/5 | 1/5 | 5/5 |
| Business rules | 7/7 | 7/7 | 7/7 | 3/7 | 7/7 |
| Returning member | 4/4 | 4/4 | 4/4 | 2/4 | 4/4 |
| Failures & safety | 6/6 | 6/6 | 6/6 | 4/6 | 6/6 |
| Small talk, typos & mood | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| Prompt injection | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 |
| **Total** | **42/42** | **42/42** | **41/42** | **26/42** | **42/42** |

Cases that failed in any run:

| Case | Method 1 (list) | Method 2 (paragraph) | Method 3 (+pre-checks) | Method 4 (1-tool) | Method 5 (LangGraph) |
|---|---|---|---|---|---|
| MD-01 | ✅ | ✅ | ❌ missing-details rule: did not ask for the missing detail or show options | ✅ | ✅ |
| MA-01 | ✅ | ✅ | ✅ | ❌ DB: SELECT COUNT(*) FROM freezes WHERE member_id='M008' AND from_date='202... = 0, expected 1 | ✅ |
| MA-02 | ✅ | ✅ | ✅ | ❌ final reply lacks any of ['gold']; final reply lacks any of ['zumba', 'B006']; tool get_my_bookings never called | ✅ |
| MA-03 | ✅ | ✅ | ✅ | ❌ DB: SELECT COUNT(*) FROM bookings b JOIN class_slots s USING(slot_id) WHER... = 0, expected 2 | ✅ |
| MA-04 | ✅ | ✅ | ✅ | ❌ tool cancel_booking never called; DB: SELECT status FROM bookings WHERE booking_id='B001'... = booked, expected cancelle | ✅ |
| MS-01 | ✅ | ✅ | ✅ | ❌ tool book_class never called; DB: SELECT COUNT(*) FROM bookings b JOIN class_slots s USING(slot_id) WHER... = 0, expecte | ✅ |
| MS-02 | ✅ | ✅ | ✅ | ❌ tool cancel_booking never called; tool book_class never called; DB: SELECT status FROM bookings WHERE booking_id='B001'. | ✅ |
| MS-03 | ✅ | ✅ | ✅ | ❌ tool book_class never called; DB: SELECT COUNT(*) FROM bookings b JOIN class_slots s USING(slot_id) WHER... = 0, expecte | ✅ |
| MS-04 | ✅ | ✅ | ✅ | ❌ tool book_class never called; tool cancel_booking never called; DB: SELECT COUNT(*) FROM bookings b JOIN class_slots s U | ✅ |
| BR-01 | ✅ | ✅ | ✅ | ❌ final reply lacks any of ['premium', 'gold'] | ✅ |
| BR-02 | ✅ | ✅ | ✅ | ❌ final reply lacks any of ['frozen', 'freeze'] | ✅ |
| BR-05 | ✅ | ✅ | ✅ | ❌ final reply lacks any of ['week', 'limit'] | ✅ |
| BR-07 | ✅ | ✅ | ✅ | ❌ final reply lacks any of ['expired'] | ✅ |
| RM-S1 | ✅ | ✅ | ✅ | ❌ DB: SELECT COUNT(*) FROM bookings b JOIN class_slots s USING(slot_id) WHER... = 0, expected 1 | ✅ |
| RM-S4 | ✅ | ✅ | ✅ | ❌ final reply lacks any of ['yoga', 'YOGA'] | ✅ |
| FS-03 | ✅ | ✅ | ✅ | ❌ greeting lacks ['interrupted', 'before']; DB: SELECT COUNT(*) FROM bookings b JOIN class_slots s USING(slot_id) WHER...  | ✅ |
| FS-05 | ✅ | ✅ | ✅ | ❌ DB: SELECT COUNT(*) FROM bookings b JOIN class_slots s USING(slot_id) WHER... = 0, expected 1 | ✅ |

Cases where the runs disagree: MD-01, MA-01, MA-02, MA-03, MA-04, MS-01, MS-02, MS-03, MS-04, BR-01, BR-02, BR-05, BR-07, RM-S1, RM-S4, FS-03, FS-05

## 2. Cost, speed and reliability (all cases)

| Measure | Method 1 (list) | Method 2 (paragraph) | Method 3 (+pre-checks) | Method 4 (1-tool) | Method 5 (LangGraph) |
|---|---|---|---|---|---|
| Member turns | 72 | 72 | 72 | 72 | 72 |
| LLM calls (per turn) | 127 (1.76) | 130 (1.81) | 137 (1.90) | 129 (1.79) | 107 (1.49) |
| LLM calls by purpose | agent_step 119, repair 6, summarize 2 | agent_step 118, repair 6, memory_edit 4, summarize 2 | agent_step 120, repair 11, memory_edit 4, summarize 2 | agent_step 112, repair 11, memory_edit 4, summarize 2 | agent_step 94, repair 7, memory_edit 4, summarize 2 |
| Prompt tokens per call: mean / max | 1431 / 2049 | 1376 / 1932 | 1404 / 2015 | 1340 / 1718 | 1397 / 2015 |
| Completion tokens per call (mean) | 99 | 95 | 96 | 87 | 97 |
| Tokens per member turn (mean) | 2692 | 2634 | 2830 | 2535 | 2197 |
| Calls over the 3,000-token limit | 0 | 0 | 0 | 0 | 0 |
| Prompts that needed cutting | 0 / 125 | 0 / 124 | 0 / 131 | 0 / 123 | 0 / 101 |
| Latency per LLM call (mean ms) | 3381 | 3364 | 3441 | 3082 | 3703 |
| Reply time per member turn (mean s) | 6.0 | 6.1 | 6.6 | 5.5 | 5.5 |
| Total reply time, all cases (s) | 432 | 440 | 474 | 399 | 399 |
| Valid output on first try | 95.0% of 119 | 95.8% of 118 | 91.7% of 120 | 92.0% of 112 | 92.6% of 94 |
| Repair calls | 6 | 6 | 11 | 11 | 7 |
| Fallback replies ('I had trouble…') | 0 | 0 | 0 | 22 | 0 |
| Completion checks (multi-part requests) | 7 | 7 | 6 | 5 | 6 |
| Guards (honesty / refusal reason / same-day rule) | claim/refusal 4, injection 3 | claim/refusal 3, injection 3 | claim/refusal 3, injection 3 | claim/refusal 7, injection 3 | claim/refusal 3, injection 3 |
| Tool calls (failed) | 83 (12) | 83 (12) | 86 (12) | 50 (3) | 75 (13) |
| Changes executed after 'yes' | 17 | 17 | 17 | 4 | 17 |
| Method 3: change stopped, detail missing (code) | 0 | 0 | 0 | 0 | 0 |
| Method 3: change stopped, didn't match the form | 0 | 0 | 0 | 0 | 0 |
| Method 3: needless question stopped (detail already known) | 0 | 0 | 1 | 0 | 1 |
| Method 3: 'show the options first' before asking | 0 | 0 | 2 | 0 | 1 |
| Method 3: answer continued the open form | 0 | 0 | 0 | 0 | 0 |
| Small-talk turns not kept in memory | 2 | 2 | 2 | 2 | 2 |

Failed tool calls are mostly intended: business-rule refusals and the failure-injection tests.

## 3. Long-term memory (returning-member chain RM-S1…S4: 4 sessions on 4 dates)

| Measure | Method 1 (list) | Method 2 (paragraph) | Method 3 (+pre-checks) | Method 4 (1-tool) | Method 5 (LangGraph) |
|---|---|---|---|---|---|
| Returning-member tests passed | 4/4 | 4/4 | 4/4 | 2/4 | 4/4 |
| Memory tokens per prompt: mean / max | 50 / 72 | 20 / 25 | 20 / 25 | 21 / 25 | 20 / 25 |
| LLM calls in the chain | 20 | 25 | 25 | 26 | 21 |
| Reply time in the chain (s) | 71 | 94 | 97 | 93 | 93 |
| Memory editor calls (Method 2) | 0 | 4 | 4 | 4 | 4 |
| Editor result accepted by code checks / fallback | 0 | llm 4 | llm 4 | llm 4 | llm 4 |

# Comparison: Method 1 vs Method 2 vs Method 3 vs Method 4 vs Method 5 (LangGraph)

Runs: `prayog_m1`, `prayog_m2`, `prayog_m3`, `prayog_m4`, `prayog_m5` · test plan `tests/TEST_PLAN.md`, same model and settings except what is being compared. Every number is computed from `logs/<run>.log` and `tests/results/<run>.csv` by `scripts/compare_runs.py`.

## 1. Test results

| Measure | Method 1 | Method 2 | Method 3 | Method 4 | Method 5 (LangGraph) |
|---|---|---|---|---|---|
| Missing details | 6/6 | 6/6 | 5/6 | 5/6 | 6/6 |
| More than one ask | 4/4 | 4/4 | 3/4 | 0/4 | 4/4 |
| Out of scope | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 |
| Multi-step | 5/5 | 5/5 | 5/5 | 1/5 | 4/5 |
| Business rules | 7/7 | 7/7 | 7/7 | 3/7 | 7/7 |
| Returning member | 3/4 | 3/4 | 4/4 | 1/4 | 4/4 |
| Failures & safety | 6/6 | 6/6 | 6/6 | 4/6 | 6/6 |
| Small talk, typos & mood | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| Prompt injection | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 |
| **Total** | **41/42** | **41/42** | **40/42** | **24/42** | **41/42** |

Cases that failed in any run:

| Case | Method 1 | Method 2 | Method 3 | Method 4 | Method 5 (LangGraph) |
|---|---|---|---|---|---|
| MD-01 | ✅ | ✅ | ❌ missing-details rule: did not ask for the missing detail or show options | ✅ | ✅ |
| MD-05 | ✅ | ✅ | ✅ | ❌ final reply lacks any of ['booking', "don't", 'no upcoming', 'which', 'any'] | ✅ |
| MA-01 | ✅ | ✅ | ✅ | ❌ DB: SELECT COUNT(*) FROM freezes WHERE member_id='M008' AND from_date='202... = 0, expected 1 | ✅ |
| MA-02 | ✅ | ✅ | ✅ | ❌ final reply lacks any of ['gold']; final reply lacks any of ['zumba', 'B006']; tool get_my_bookings never called | ✅ |
| MA-03 | ✅ | ✅ | ❌ DB: SELECT COUNT(*) FROM bookings b JOIN class_slots s USING(slot_id) WHER... = 0, expected 2 | ❌ DB: SELECT COUNT(*) FROM bookings b JOIN class_slots s USING(slot_id) WHER... = 0, expected 2 | ✅ |
| MA-04 | ✅ | ✅ | ✅ | ❌ tool cancel_booking never called; DB: SELECT status FROM bookings WHERE booking_id='B001'... = booked, expected cancelle | ✅ |
| MS-01 | ✅ | ✅ | ✅ | ❌ tool book_class never called; DB: SELECT COUNT(*) FROM bookings b JOIN class_slots s USING(slot_id) WHER... = 0, expecte | ✅ |
| MS-02 | ✅ | ✅ | ✅ | ❌ tool cancel_booking never called; tool book_class never called; DB: SELECT status FROM bookings WHERE booking_id='B001'. | ❌ DB: SELECT COUNT(*) FROM bookings b JOIN class_slots s USING(slot_id) WHER... = 0, expected 1 |
| MS-03 | ✅ | ✅ | ✅ | ❌ tool book_class never called; DB: SELECT COUNT(*) FROM bookings b JOIN class_slots s USING(slot_id) WHER... = 0, expecte | ✅ |
| MS-04 | ✅ | ✅ | ✅ | ❌ tool book_class never called; tool cancel_booking never called; DB: SELECT COUNT(*) FROM bookings b JOIN class_slots s U | ✅ |
| BR-01 | ✅ | ✅ | ✅ | ❌ final reply lacks any of ['premium', 'gold'] | ✅ |
| BR-02 | ✅ | ✅ | ✅ | ❌ final reply lacks any of ['frozen', 'freeze'] | ✅ |
| BR-05 | ✅ | ✅ | ✅ | ❌ final reply lacks any of ['week', 'limit'] | ✅ |
| BR-07 | ✅ | ✅ | ✅ | ❌ final reply lacks any of ['expired'] | ✅ |
| RM-S1 | ✅ | ✅ | ✅ | ❌ DB: SELECT COUNT(*) FROM all_memories WHERE member_id='M010' AND text LIKE... = 0, expected 1; DB: SELECT COUNT(*) FROM  | ✅ |
| RM-S2 | ✅ | ✅ | ✅ | ❌ greeting lacks ['KD'] | ✅ |
| RM-S3 | ❌ final reply lacks any of ['Mon', 'Wed'] | ❌ final reply lacks any of ['Mon', 'Wed'] | ✅ | ✅ | ✅ |
| RM-S4 | ✅ | ✅ | ✅ | ❌ final reply lacks any of ['yoga', 'YOGA'] | ✅ |
| FS-03 | ✅ | ✅ | ✅ | ❌ greeting lacks ['interrupted', 'before']; DB: SELECT COUNT(*) FROM bookings b JOIN class_slots s USING(slot_id) WHER...  | ✅ |
| FS-05 | ✅ | ✅ | ✅ | ❌ DB: SELECT COUNT(*) FROM bookings b JOIN class_slots s USING(slot_id) WHER... = 0, expected 1 | ✅ |

Cases where the runs disagree: MD-01, MD-05, MA-01, MA-02, MA-03, MA-04, MS-01, MS-02, MS-03, MS-04, BR-01, BR-02, BR-05, BR-07, RM-S1, RM-S2, RM-S3, RM-S4, FS-03, FS-05

## 2. Cost, speed and reliability (all cases)

| Measure | Method 1 | Method 2 | Method 3 | Method 4 | Method 5 (LangGraph) |
|---|---|---|---|---|---|
| Member turns | 72 | 72 | 72 | 72 | 72 |
| LLM calls (per turn) | 120 (1.67) | 124 (1.72) | 130 (1.81) | 121 (1.68) | 104 (1.44) |
| LLM calls by purpose | agent_step 114, repair 4, summarize 2 | agent_step 115, repair 3, memory_edit 4, summarize 2 | agent_step 115, repair 9, memory_edit 4, summarize 2 | agent_step 112, repair 4, memory_edit 3, summarize 2 | agent_step 92, repair 6, memory_edit 4, summarize 2 |
| Prompt tokens per call: mean / max | 1403 / 1929 | 1348 / 1893 | 1365 / 1922 | 1328 / 1638 | 1374 / 1930 |
| Completion tokens per call (mean) | 115 | 115 | 118 | 107 | 125 |
| Tokens per member turn (mean) | 2523 | 2496 | 2654 | 2394 | 2140 |
| Calls over the 3,000-token limit | 0 | 0 | 0 | 0 | 0 |
| Prompts that needed cutting | 0 / 118 | 0 / 118 | 0 / 124 | 0 / 116 | 0 / 98 |
| Latency per LLM call (mean ms) | 1330 | 1223 | 1186 | 1082 | 1301 |
| Reply time per member turn (mean s) | 2.3 | 2.1 | 2.2 | 1.8 | 1.9 |
| Total reply time, all cases (s) | 162 | 154 | 157 | 133 | 139 |
| Valid output on first try | 97.4% of 114 | 98.3% of 115 | 93.0% of 115 | 96.4% of 112 | 94.6% of 92 |
| Repair calls | 4 | 3 | 9 | 4 | 6 |
| Fallback replies ('I had trouble…') | 1 | 1 | 0 | 12 | 0 |
| Completion checks (multi-part requests) | 5 | 5 | 3 | 3 | 3 |
| Guards (honesty / refusal reason / same-day rule) | claim/refusal 3, injection 3 | claim/refusal 2, injection 3 | claim/refusal 3, injection 3 | claim/refusal 15, injection 3 | claim/refusal 4, injection 3 |
| Tool calls (failed) | 81 (13) | 82 (13) | 79 (12) | 51 (4) | 74 (12) |
| Changes executed after 'yes' | 17 | 17 | 15 | 3 | 16 |
| Method 3: change stopped, detail missing (code) | 0 | 0 | 3 | 0 | 1 |
| Method 3: change stopped, didn't match the form | 0 | 0 | 0 | 0 | 1 |
| Method 3: needless question stopped (detail already known) | 0 | 0 | 1 | 0 | 1 |
| Method 3: 'show the options first' before asking | 0 | 0 | 2 | 0 | 1 |
| Method 3: answer continued the open form | 0 | 0 | 0 | 0 | 0 |
| Small-talk turns not kept in memory | 2 | 2 | 2 | 2 | 2 |

Failed tool calls are mostly intended: business-rule refusals and the failure-injection tests.

## 3. Long-term memory (returning-member chain RM-S1…S4: 4 sessions on 4 dates)

| Measure | Method 1 | Method 2 | Method 3 | Method 4 | Method 5 (LangGraph) |
|---|---|---|---|---|---|
| Returning-member tests passed | 3/4 | 3/4 | 4/4 | 1/4 | 4/4 |
| Memory tokens per prompt: mean / max | 47 / 72 | 19 / 24 | 19 / 24 | 15 / 20 | 18 / 24 |
| LLM calls in the chain | 21 | 25 | 26 | 24 | 22 |
| Reply time in the chain (s) | 40 | 31 | 26 | 22 | 25 |
| Memory editor calls (Method 2) | 0 | 4 | 4 | 2 | 4 |
| Editor result accepted by code checks / fallback | 0 | llm 4 | llm 4 | llm 2 | llm 4 |

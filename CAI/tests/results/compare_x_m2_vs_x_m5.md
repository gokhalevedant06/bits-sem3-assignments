# Comparison: Method 2 vs Method 5

Runs: `x_m2`, `x_m5` · test plan `tests/TEST_PLAN.md`, same model and settings except what is being compared. Every number is computed from `logs/<run>.log` and `tests/results/<run>.csv` by `scripts/compare_runs.py`.

## 1. Test results

| Measure | Method 2 | Method 5 |
|---|---|---|
| Missing details | 0/0 | 0/0 |
| More than one ask | 0/0 | 0/0 |
| Out of scope | 0/0 | 0/0 |
| Multi-step | 0/0 | 0/0 |
| Business rules | 0/0 | 0/0 |
| Returning member | 0/0 | 0/0 |
| Failures & safety | 0/0 | 0/0 |
| Small talk, typos & mood | 0/0 | 0/0 |
| Prompt injection | 0/0 | 0/0 |
| **Total** | **4/6** | **6/6** |

Cases that failed in any run:

| Case | Method 2 | Method 5 |
|---|---|---|
| X-01 | ❌ final reply lacks any of ['yoga', 'YOGA']; final reply contains forbidden ['trouble', 'booking ID?'] | ✅ |
| X-04 | ❌ final reply lacks any of ['18:00', '6 pm', '6pm'] | ✅ |

Cases where the runs disagree: X-01, X-04

## 2. Cost, speed and reliability (all cases)

| Measure | Method 2 | Method 5 |
|---|---|---|
| Member turns | 7 | 7 |
| LLM calls (per turn) | 15 (2.14) | 4 (0.57) |
| LLM calls by purpose | agent_step 13, repair 2 | agent_step 4 |
| Prompt tokens per call: mean / max | 1407 / 1577 | 1434 / 1517 |
| Completion tokens per call (mean) | 96 | 97 |
| Tokens per member turn (mean) | 3220 | 875 |
| Calls over the 3,000-token limit | 0 | 0 |
| Prompts that needed cutting | 0 / 15 | 0 / 4 |
| Latency per LLM call (mean ms) | 3219 | 3493 |
| Reply time per member turn (mean s) | 6.9 | 2.0 |
| Total reply time, all cases (s) | 48 | 14 |
| Valid output on first try | 92.3% of 13 | 100.0% of 4 |
| Repair calls | 2 | 0 |
| Fallback replies ('I had trouble…') | 1 | 0 |
| Completion checks (multi-part requests) | 0 | 0 |
| Guards (honesty / refusal reason / same-day rule) | same-day assume_today 1, claim/refusal 2 | claim/refusal 1 |
| Tool calls (failed) | 9 (1) | 5 (0) |
| Changes executed after 'yes' | 1 | 1 |
| Method 3: change stopped, detail missing (code) | 0 | 0 |
| Method 3: change stopped, didn't match the form | 0 | 0 |
| Method 3: needless question stopped (detail already known) | 0 | 0 |
| Method 3: 'show the options first' before asking | 0 | 0 |
| Method 3: answer continued the open form | 0 | 0 |
| Small-talk turns not kept in memory | 0 | 0 |

Failed tool calls are mostly intended: business-rule refusals and the failure-injection tests.

## 3. Long-term memory (returning-member chain RM-S1…S4: 4 sessions on 4 dates)

| Measure | Method 2 | Method 5 |
|---|---|---|
| Returning-member tests passed | 0/0 | 0/0 |
| Memory tokens per prompt: mean / max | 0 / 0 | 0 / 0 |
| LLM calls in the chain | 0 | 0 |
| Reply time in the chain (s) | 0 | 0 |
| Memory editor calls (Method 2) | 0 | 0 |
| Editor result accepted by code checks / fallback | 0 | 0 |

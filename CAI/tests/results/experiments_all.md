# Experiments: all

One fixed long session (20 member messages, member M006, 2026-12-08), then 2 questions about things said early in the chat. Each row = one configuration; numbers come from `logs/exp_<name>.log`.

| Configuration | Settings | LLM calls | Prompt tokens mean / max | Over 3,000? | Total tokens | Prompts with cuts | Pieces cut by type | Facts remembered |
|---|---|---|---|---|---|---|---|---|
| stm_window | stm_strategy=window, stm_window=4 | 65 | 1478 / 1849 | 0 | 101879 | 0/65 | none | 0/2 |
| stm_summary | stm_strategy=summary, stm_window=4 | 94 | 1164 / 1920 | 0 | 106080 | 0/65 | none | 2/2 |
| budget_priority | stm_strategy=window, stm_window=50, budget_strategy=priority | 60 | 1769 / 2586 | 0 | 111900 | 5/60 | turn 16 | 2/2 |
| budget_fifo | stm_strategy=window, stm_window=50, budget_strategy=fifo | 61 | 1785 / 2551 | 0 | 114730 | 6/61 | memory 16, turn 13 | 1/2 |

## Probe answers

**stm_window**

- ❌ forgot *When is my race, and what kind of classes did I say I want?* → I’m not sure when your race is or what classes you like. Could you let me know the race date and the types of classes you’re interested in?
- ❌ forgot *Which class did I book first in this chat?* → The first class you booked in this chat was ZUMBA on Monday, 14 Dec at 18:00 in Studio B with trainer Divya.

**stm_summary**

- ✅ *When is my race, and what kind of classes did I say I want?* → Your race is on 3 January, and you’re looking for cardio‑heavy classes like HIIT, SPIN, CROSSFIT, and ZUMBA.
- ✅ *Which class did I book first in this chat?* → The first class you booked in this chat was the 8:00 AM SPIN class on Wednesday, 9 Dec.

**budget_priority**

- ✅ *When is my race, and what kind of classes did I say I want?* → Your half‑marathon race is on 3 January, and you’re looking for cardio‑heavy classes like HIIT, ZUMBA, or SPIN. Let me know if you’d like to book any of those!
- ✅ *Which class did I book first in this chat?* → The first class you booked in this chat was the 8 am Spin on Wednesday, 9 Dec (booking B010).

**budget_fifo**

- ❌ forgot *When is my race, and what kind of classes did I say I want?* → Your half‑marathon race is on 3 January 2027. What type of classes are you looking for?
- ✅ *Which class did I book first in this chat?* → Your first booking in this chat was the 8 am Spin class on Wednesday, 9 Dec.

## What was cut, prompt by prompt

Every prompt that went over the input budget (from the BUDGET lines of each log). `turn-N` = chat message N (even = member, odd = ServiceMate), `memory:x` = a long-term memory, `summary` = rolling summary, `obs` = a tool result. *Shrunk* = kept but shortened.

**stm_window**: nothing cut (65 prompts all fitted).

**stm_summary**: nothing cut (65 prompts all fitted).

**budget_priority**: 5 of 60 prompts needed cutting

| Prompt # | Time | Tokens used / limit | Cut | Shrunk |
|---|---|---|---|---|
| 56 | 00:11:30 | 2386 / 2432 | turn-5,turn-3,turn-1 | - |
| 57 | 00:11:37 | 2376 / 2432 | turn-3 | - |
| 58 | 00:11:48 | 2310 / 2380 | turn-11,turn-9,turn-7,turn-5,turn-3,turn-1 | - |
| 59 | 00:11:55 | 2332 / 2380 | turn-5,turn-3,turn-1 | - |
| 60 | 00:12:04 | 2347 / 2380 | turn-9,turn-5,turn-3 | - |

**budget_fifo**: 6 of 61 prompts needed cutting

| Prompt # | Time | Tokens used / limit | Cut | Shrunk |
|---|---|---|---|---|
| 56 | 00:14:40 | 2389 / 2432 | memory:event:b012,memory:event:b011,memory:event:b010 | - |
| 57 | 00:14:48 | 2396 / 2432 | memory:event:b012 | - |
| 58 | 00:14:56 | 2395 / 2432 | memory:event:b012,memory:event:b011,memory:event:b010,turn-0,turn-1,turn-2,turn-3 | - |
| 59 | 00:15:06 | 2390 / 2432 | memory:event:b012,memory:event:b011,memory:event:b010 | - |
| 60 | 00:15:15 | 2399 / 2432 | memory:event:b012,memory:event:b011,memory:event:b010,turn-0,turn-1,turn-2,turn-3,turn-4,turn-5,turn-6,turn-7 | - |
| 61 | 00:15:24 | 2409 / 2432 | memory:event:b012,memory:event:b011,memory:event:b010,turn-0 | - |

## The long session

1. Hi! I'm training for a half marathon on 3 January, so I want cardio-heavy classes.
2. What classes are on Wednesday?
3. Book the 8am spin on Wednesday
4. yes
5. What's on Friday?
6. And what about Saturday?
7. Book the Saturday 10am crossfit
8. yes
9. What does my membership include?
10. Show me Monday 14 December
11. Book the Monday 6pm zumba
12. yes
13. What are all my bookings now?
14. What's on Tuesday 15 December?
15. And Wednesday 16 December?
16. And Thursday 17 December?
17. Which of those are good for cardio?
18. How many bookings can I still make this week?
19. What classes are on Sunday?
20. What is on Friday 18 December?

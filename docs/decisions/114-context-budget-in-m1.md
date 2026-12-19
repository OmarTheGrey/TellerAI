# 114: The context budget, brought forward into M1

**Context.** The HANDOFF gives each model call at most 16,000 input tokens. The M1 pilot's single
agent re-sent its whole history, ten full documents per search, reaching about 205,000 tokens in one
call (M1 review I7, cost lever 3). That line is an M5 acceptance check; the coordinator asked for it
to hold now if plan 02's interfaces allow.

**Options.** Summarise old turns with a model (a paid call per turn, and outside M1's interfaces);
compress deterministically in code; truncate blindly.

**Evidence.** `tests/core/test_context.py`: no call in a long scripted conversation of large searches
goes over 16,000 estimated tokens; earlier turns' search results shrink to IDs and titles and lose the
timing line; the top k is honoured; the prompt is append-only within a turn; tool-call pairs stay
valid when messages are dropped. `test_instructions_and_policy_fit_their_section` checks the fixed
section against its 3,000 tokens. `tests/hosts/test_tau.py::test_tool_results_pass_through_unchanged`
checks the host still hands the core the benchmark's results untouched.

**Decision.** `src/teller/core/context.py` builds the prompt from the log (the log itself is never
changed):

- At the start of a customer turn, earlier turns' search results become document IDs and titles, and
  other results their first 600 characters. Within the turn that prefix doesn't change, so the
  provider's prompt cache keeps working.
- In the current turn a search result keeps the top `k` documents asked for (default 5) without the
  benchmark's timing line, and any result is cut at 12,000 characters.
- The conversation part may use `plan_and_state + facts + recent_turns` (10,000) tokens, never more
  than the total leaves after instructions and tools. Past that, this turn's oldest results shrink,
  then earlier turns are left out (with a note in the instructions), then this turn's oldest calls;
  if nothing fits, the core escalates (`context_budget`). A model error (for example a context
  window) escalates as `model_unavailable` instead of crashing.

**What holds and what doesn't.** The 16,000-token total and the 3,000-token instructions section hold
by the code's estimate (one token per three characters of JSON, high for English; the new pilot's
billed prompt sizes are the check). The 1,500-token **tool-schema section does not hold**: the 15
visible tool schemas take about 2,900 estimated tokens, and showing only the tools relevant to a step
needs M5's planner. The facts, recent-turn and plan sections are budgeted together, not one by one,
because the single agent has no separate plan or facts. Lessons and exemplars arrive in M8.

**What would change it.** M5's planner (per-step tool selection, separate plan and facts); a
tokenizer for the models in use instead of the estimate.

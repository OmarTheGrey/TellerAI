# 110: More request options in the replay key; one source of variation found

**Context.** Contracts section 3 keys a recording on the model, the messages, the tool schemas "and
any option that changes the reply". Plan 01 fixed a shorter field list, and the M0 review (M6)
found it missed options that change a reply. M1 built the model client that sends requests to the
replay endpoint, so it closes the gap now.

**Options.** Keep the plan's list and accept that two requests differing only in, say, `stop` share
a recording; or add every OpenAI-compatible option that changes a reply.

**Evidence.** `tests/recorded/test_keys.py::test_options_that_change_the_reply_change_the_key`
covers each added field.

**Decision.** `KEY_FIELDS` adds `stop`, `max_completion_tokens`, `parallel_tool_calls`,
`reasoning_effort`, `n`, `presence_penalty`, `frequency_penalty` and `logit_bias`. No recording set
exists yet, so nothing has to be re-recorded.

**Found while building M1, for M3.** The benchmark's `KB_search` output ends with a timing line
(`[Timing: retrieval=…ms, total=…ms]`). The benchmark host passes tool results through untouched,
so that text reaches the next model request and makes replayed requests differ run to run. The bank
server's `search_policy` has no timing line. M3, which records traffic, must account for it (for
example by recording through the web host, or by replacing the benchmark's search in M4 as planned).

**What would change it.** A provider option outside this list that changes replies.

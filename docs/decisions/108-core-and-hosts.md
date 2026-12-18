# 108: Choices M1 made inside the core, the hosts and the baselines

**Context.** The spec fixes the interfaces of M1 (plan 02) but leaves several behaviours open. Each
choice below is the safer of the options and is covered by a test.

**Decisions.**

| Question | Decision | Test |
| --- | --- | --- |
| Where are arguments validated in the benchmark host, which has no runtime? | In the core's `check` node, through `teller.tools.schemas.validate_args`. An invalid call never reaches a host; its `INVALID_ARGS` envelope is the result the model sees. A failed hidden call marks the graded database, so this protects the score | `tests/core/test_graph_single.py::test_tool_error_reaches_model` |
| Who makes sure a hidden tool is unlocked first? | The core: `check` inserts `unlock_discoverable_agent_tool` before a wrapper call to a tool this conversation hasn't unlocked. Both calls get gate verdicts. The unlock isn't graded, so an extra unlock is harmless | `tests/hosts/test_tau.py::test_unlock_sent_before_hidden_call` |
| Which search tool does the model see? | Teller's `search_policy(query, k)` in both hosts; the benchmark host sends it as `KB_search(query)` until M4 (contracts section 5). Tool schemas are otherwise the benchmark's own | `test_tool_results_pass_through_unchanged` |
| A reply with both text and calls | The calls win and the text is dropped, so a host never sends both | `test_reply_never_has_text_and_calls` |
| The 120-second turn limit | Escalate. A progress message can't be sent mid-turn in the benchmark host, where every text reply ends the agent's turn | `tests/core/test_limits.py::test_turn_over_120s_sends_progress_or_escalates` |
| Escalation in the benchmark host | The first time, say plainly that the request can't be completed and offer a transfer (policy: ask first). If it happens again, call `transfer_to_human_agents` with reason `other`. The transfer tool is exempt from the call limits | `test_second_escalation_transfers` |
| A step whose every call comes back unavailable (timeout after retries, breaker open) | The core skips the model and sends the fixed notice in `prompts/v000/notices.yaml`, which says the action couldn't be confirmed | `test_honest_notice_when_every_call_is_unavailable`, `tests/compose/break.sh` |
| The identical-call limit | Counted per call hash (inner tool, arguments, customer). The third identical call is not sent; the model gets a "stop repeating" result; that is one replan. The third replan in a turn escalates | `test_third_identical_call_forces_replan`, `test_third_replan_escalates` |
| Which limit wins when two are reached on the same call | The conversation limit, then the turn limit | `test_80_calls_per_conversation_escalates` |
| The workflow baseline's model role | `reader` (it only classifies and extracts), mapped to `TELLER_MODEL_CHEAP` | `tests/baselines/test_workflow.py` |
| The spend cap a conversation | `limits.yaml` holds a placeholder until the pilot measures cost; decision 109 sets it | `test_spend_cap_escalates` |

**What would change it.** M5's multi-agent pattern replaces the single agent's implicit plan; M6's
gate replaces the allow-all body; M4 replaces the `KB_search` mapping with Teller's own retriever.

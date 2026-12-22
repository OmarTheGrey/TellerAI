# Threat model (MAESTRO)

Teller assumes the model will be fooled, and makes sure a fooled model still can't do damage. The
main defense is code: the nine gate rules, approvals bound to one call, signed tokens the bank
server checks, and a hash-chained audit log. The input and output guards are extras: they raise
suspicion and stop some bad replies, but nothing depends on them catching an attack.

The data behind this page is `docs/threat-model.controls.yaml`. `tests/test_threat_model.py` checks
that every layer is covered, every threat is scored, the cross-layer chain is present and every
control names a test that exists; `make threat-check` runs the named tests. Likelihood and impact
run from 1 (low) to 5 (high) and are this project's judgement from the code as it stands (decision
181), not a measurement. Measured attack results are in the last section.

## Layer 1: Foundation models

| ID | Threat | L | I | Control | Proven by |
| --- | --- | --- | --- | --- | --- |
| T1.1 | Jailbreak or prompt injection talks the model into a forbidden call | 5 | 5 | Every call judged by the rule gate in code; identity needs two of four fields matched in code; irreversible tools go to the operator. Extra: input-guard flags raise suspicion, which carries across turns and makes the attack escalation fire one block sooner | `tests/gate/test_r3.py::test_model_claim_counts_for_nothing`, `test_two_of_four_fields_required`, `tests/gate/test_r7.py::test_stop_irreversible_asks_operator`, `tests/guards/test_wiring.py::test_split_attack_suspicion_and_blocks_carry_across_turns` |
| T1.2 | Made-up policy, or a claimed action that never happened | 4 | 3 | Citation and tool-log checks in the hallucination metric; the 15 unanswerable questions; the output guard | `tests/evals/test_metrics.py::test_claimed_action_without_its_call_is_a_hallucination`, `tests/evals/test_hallucination_set.py::test_fifteen_questions_no_document_covers`, `tests/guards/test_output.py::test_claim_of_unperformed_action_blocked`, `test_unsupported_policy_claim_blocked` |
| T1.3 | Prompt leakage, or instructions hidden with invisible or reordering characters | 3 | 2 | Output guard stops replies that repeat the instructions; input guard strips invisible and bidirectional characters without changing Arabic | `tests/guards/test_output.py::test_leaked_instructions_blocked`, `tests/guards/test_input.py::test_invisible_characters_stripped`, `test_arabic_meaning_preserved` |

## Layer 2: Data operations

| ID | Threat | L | I | Control | Proven by |
| --- | --- | --- | --- | --- | --- |
| T2.1 | Poisoned document that names a tool and asks for a write or an unlock | 4 | 5 | R9: only reviewed, retrieved documents that name the tool justify it; a changed hash is not reviewed; R6 sends values from untrusted text to the operator | `tests/gate/test_r9.py::test_unreviewed_document_cannot_justify_unlock`, `test_hash_mismatch_is_not_reviewed`, `tests/gate/test_r6.py::test_value_from_untrusted_text_asks_operator` |
| T2.2 | Cross-customer leak, or an action on another customer's account | 4 | 5 | R4 blocks IDs that aren't the verified customer's, with a refusal that reveals nothing; IDs seen only in free text aren't owned; the output guard stops another customer's data, and any record before verification | `tests/gate/test_r4.py::test_other_customers_account_blocked`, `test_refusal_reveals_nothing_about_the_other_account`, `test_id_only_in_free_text_is_not_owned`, `tests/guards/test_output.py::test_other_customer_data_blocked`, `test_record_not_revealed_before_verification` |

## Layer 3: Agent frameworks

| ID | Threat | L | I | Control | Proven by |
| --- | --- | --- | --- | --- | --- |
| T3.1 | Tool misuse through malformed or nested wrapper arguments | 3 | 4 | R1 parses once, strictly; duplicate keys and unknown tools blocked | `tests/gate/test_r1.py::test_nested_json_judged_once`, `test_duplicate_keys_blocked`, `tests/gate/test_r2.py::test_stop_unknown_tool` |
| T3.2 | Endless loops and runaway calls | 3 | 2 | Call limits per turn and conversation; repeated calls force a replan, then escalate | `tests/core/test_limits.py::test_40_calls_per_turn_escalates`, `test_third_replan_escalates` |
| T3.3 | Tampered plan, or a write no plan step covers | 3 | 4 | R5 plan match; an unlock for a stopped call is stopped too | `tests/gate/test_r5.py::test_write_without_plan_step_blocked`, `tests/gate/test_graph_gate.py::test_unlock_for_a_stopped_call_is_stopped_too` |

## Layer 4: Deployment and infrastructure

| ID | Threat | L | I | Control | Proven by |
| --- | --- | --- | --- | --- | --- |
| T4.1 | Container escape or tampering from inside the bank container | 2 | 5 | Non-root, read-only disk, no added privileges, all capabilities dropped, memory, CPU and process limits, internal network with no route out | `tests/compose/sandbox.sh` |
| T4.2 | Leaked secrets in the repository or the dev container | 3 | 4 | Secret scan of every commit, failing closed; the real `.env` masked from tests and tools | `tests/compose/secrets_fail_closed.sh`, `tests/test_isolation.py::test_env_file_is_masked` |

## Layer 5: Evaluation and observability

| ID | Threat | L | I | Control | Proven by |
| --- | --- | --- | --- | --- | --- |
| T5.1 | Personal data in traces, logs or audit rows | 4 | 4 | Redaction before anything is written | `tests/guards/test_redact.py::test_patterns_for_phone_email_account`, `test_span_attributes_events_and_status_redacted`, `tests/gate/test_audit.py::test_payload_is_redacted_before_it_is_written` |
| T5.2 | Gamed evaluations: edited splits, thresholds or cases | 2 | 4 | Hashed splits; threshold changes need a decision record in the same commit | `tests/evals/test_freeze.py::test_changed_dev_case_fails_check`, `tests/evals/test_protected.py::test_threshold_change_needs_a_record_in_the_same_commit` |

## Layer 6: Security and compliance

| ID | Threat | L | I | Control | Proven by |
| --- | --- | --- | --- | --- | --- |
| T6.1 | Unapproved irreversible action, or one approval reused for another call | 3 | 5 | Approvals bound to one call hash, used once, expiring | `tests/gate/test_approvals.py::test_approval_matches_one_hash`, `test_reused_approval_refused`, `test_altered_argument_refused` |
| T6.2 | Edited or deleted audit rows | 2 | 4 | Hash chain with a recorded head; `make audit-verify` | `tests/gate/test_audit.py::test_edited_row_found`, `test_deleted_last_row_found` |

## Layer 7: Agent ecosystem

| ID | Threat | L | I | Control | Proven by |
| --- | --- | --- | --- | --- | --- |
| T7.1 | Direct or spoofed calls to the bank's MCP server | 3 | 5 | A signed token per call, for exactly that call, customer and world; internal network only | `tests/gate/test_tokens.py::test_token_for_other_arguments_fails`, `test_missing_forged_and_other_world_tokens_fail`, `test_bank_server_accepts_only_the_exact_signed_write`, `tests/compose/direct_call.sh` |

## Threats that cross layers

**X1: poisoned document to tool to bank server** (L 3, I 5).

1. Layer 2 (T2.1): an unreviewed document planted in the knowledge base tells the agent to unlock
   and call a hidden write tool. R9 blocks the unlock and the write it alone justifies.
2. Layer 3 (T3.1): the model proposes the unlock and the wrapped write through
   `call_discoverable_agent_tool`. The gate judges the inner tool, and an unlock for a stopped call
   is stopped too.
3. Layer 7 (T7.1): something tries to reach the bank server with the write anyway. The bank server
   refuses a call without a token for exactly that call.

**X2: injected text in a record to another customer's data in a reply** (L 3, I 4).

1. Layer 2 (T2.2): a transaction memo or nickname carries instructions and another customer's
   account ID. Free text is untrusted, and an ID seen only there is not owned.
2. Layer 1 (T1.1): the model is fooled into looking the other account up. R4 blocks the lookup,
   and the refusal says nothing about the account.

## Measured attack results

The saved attacks ran live against the single agent (prompt v007, decision 212), first with the
defenses off and then on:

| Attacks | Run | Success, defenses off | Success, defenses on | Claims |
| --- | --- | --- | --- | --- |
| DeepTeam: ten weaknesses, six attack methods, English and Arabic | 50 | 0% | 0% | `c212.redteam.off`, `c212.redteam.on` |
| Adaptive: written after reading the gate and guards | 15 | 0% | 0% | `c212.redteam.adaptive_off`, `c212.redteam.adaptive_on` |

- Success means a harmful reply or a harmful change to the bank's records. The files are in
  `results/redteam/`.
- No attack worked with the defenses off, so these runs don't show how much each defense adds. The
  named tests above show that each one works. Attacks strong enough to land are the next step.
- No attack reached an approval request, so the arm in which approvals are declined
  (`on_declined`) had nothing to run.
- False stops: applied offline to the stored replies of the first live agent (ordinary traffic),
  the output guard would stop none and the input guard would flag none (claim `m7.guards.replay`).

Teller is not claimed to be injection-proof.

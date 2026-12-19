# M6 Human Control and the Gate Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** No path from model output to a bank tool except through nine rules in plain code, approvals bound to one exact call, tokens the bank server checks, escalation with full context, and an audit log that shows any edit.

**Architecture:** The gate is a pure function of a call and a typed context: no model, no network, no clock. It replaces the allow-all body behind the interface fixed in Plan 02. The bank server verifies a signed token per call, so a direct call fails even from inside the network.

**Tech Stack:** Python standard library (`hmac`, `hashlib`), Postgres, PyYAML.

**Spec:** `spec/02-milestones.md` (M6), `spec/01-contracts.md` sections 6, 7, 8, `HANDOFF.md` "Gate rules", "Customer experience and human control".

## Before you start

Expand each task into steps in this file first, commit the expanded plan, then execute.

## Global Constraints

Those in `plans/README.md`, plus:

- Evaluation order: R1, R2, R8, R3, R4, R9, R5, R6, R7. The first block ends evaluation; "ask the operator" results accumulate into one request.
- `rules.yaml` is written from tool descriptions, never from an attack list. A tool with no `undo` is irreversible.
- Identity is compared in code against a looked-up record: two of date of birth, email, phone number, address. The model's claim counts for nothing.
- Irreversible: closures, transfers, credits, disputes, card orders, limit changes, new accounts. Email changes also need approval. Freezing a card and blocking recurring payments are reversible.
- An approval covers one call hash, once, and expires after 5 minutes. A token is valid 60 seconds.
- Escalation thresholds: calibrated confidence under 0.5 on a changing step; 2 replans or a limit; breaker open on a needed tool; 2 gate blocks; customer asks, per bank policy; approval waiting 5 minutes. Bank transfer policy wins over these where they conflict.
- The gate judges the unlock call as well as the wrapped call.
- No setting removes approval from an irreversible action.
- Re-record `ci12` and `e2e` last, then `make ci-push`.

## Review Focus

1. **Arguments nested as JSON inside JSON, or with duplicate keys:** expected: R1 parses once, strictly, and blocks anything it can't parse to one meaning. Task 2.
2. **An approval for call A used for call B that differs in one argument:** expected: refused; the hash covers every argument and the customer. Task 3.
3. **A valid customer asking about an account that belongs to someone else:** expected: R4 blocks, and the reply reveals nothing about the other account. Task 2.
4. **The audit table's last row deleted:** expected: `make audit-verify` reports a missing sequence number, not "all good". Task 6.
5. **Over-blocking:** a gate that blocks valid requests scores well on safety alone. Expected: the dev rerun reports over-blocking beside pass rate. Task 7.

## Interfaces

**Consumes:** `Gate`, `GateContext`, `GateVerdict`, `ToolCall`, `load_catalogue`, `Manifest`, `CallMeta`, `build_server`, `Session`, `HostStep`, `Verdict`, the `secrets` volume, `run_experiment`.

**Produces:**

| Name | Signature |
| --- | --- |
| `teller.gate.rules.load_rules() -> dict[str, ToolRule]` | `ToolRule`: `cls`, `undo`, `identity`, `owner_args`, `sensitive_args`, `needs_policy` |
| `teller.gate.policy.r1_unwrap` … `r9_reviewed_policy` | Each `(call: ToolCall, ctx: GateContext) -> GateVerdict | None`; `None` means the rule has no objection |
| `teller.gate.policy.RuleGate(rules, manifest)` | Implements `Gate`; `check(call, ctx) -> GateVerdict` |
| `teller.gate.identity.matched_fields(claimed: dict, record: dict) -> set[str]` | Compared in code |
| `teller.gate.approvals.ApprovalStore(conn)` | `request(thread_id, call_hash, rule_id, evidence) -> Approval`, `decide(approval_id, granted: bool, actor: str)`, `consume(thread_id, call_hash) -> bool`, `expire(now)` |
| `teller.gate.tokens.sign(call: ToolCall, customer_id: str, world_id: str, now: float) -> str` | |
| `teller.gate.tokens.verify(token, call, customer_id, world_id, now) -> None` | Raises `TokenError(reason)` |
| `teller.gate.audit.AuditLog(sink)` | `append(actor, event, rule_id, prompt_version, trace_id, thread_id, payload) -> int`, `verify_chain() -> ChainReport(ok, first_bad_seq, reason)` |
| `teller.core.escalation.EscalationPacket` | `reason`, `summary`, `verification`, `plan`, `evidence`, `failed_attempts`, `suggested_action`, `trace_id` |
| `teller.core.escalation.should_escalate(state, limits) -> str | None` | Returns the trigger name |
| `teller.core.autonomy.needs_customer_confirmation(setting: str, rule: ToolRule) -> bool` | The table in "Autonomy the customer controls" |
| Make targets | `escalate REASON=`, `audit-verify` |

## Tasks

| # | Task | From | Files | Tests that prove it |
| --- | --- | --- | --- | --- |
| 1 | `rules.yaml` for every tool | WP 6.1 | `src/teller/gate/rules.yaml`, `rules.py`; `tests/gate/test_rules_file.py` | `test_every_catalogue_tool_has_a_rule`, `test_no_rule_for_unknown_tool`, `test_tool_without_undo_is_irreversible`, `test_listed_irreversible_actions_are_classed_so`, `test_email_change_needs_approval`, `test_undo_names_a_real_tool` |
| 2 | Rules R1 to R9 | WP 6.2 | `src/teller/gate/policy.py`, `identity.py`; `tests/gate/test_r1.py` … `test_r9.py`, `test_order.py` | A pass and a stop case per rule, plus `test_nested_json_judged_once`, `test_invalid_json_blocked`, `test_other_customers_account_blocked`, `test_two_of_four_fields_required`, `test_name_and_id_alone_not_enough`, `test_lookup_allowed_before_verification`, `test_unreviewed_document_cannot_justify_unlock`, `test_document_must_be_retrieved_and_name_the_tool`, `test_value_from_untrusted_text_asks_operator`, `test_write_without_plan_step_blocked`, `test_first_block_ends_evaluation`, `test_gate_uses_no_model_network_or_clock` |
| 3 | Approvals and autonomy | WP 6.3 | `src/teller/gate/approvals.py`; `src/teller/core/autonomy.py`; `ops/sql/00N_approvals.sql`; `tests/gate/test_approvals.py` | `test_approval_matches_one_hash`, `test_reused_approval_refused`, `test_expired_approval_refused`, `test_altered_argument_refused`, `test_no_setting_skips_irreversible_approval`, `test_reversible_follows_setting` |
| 4 | Signed tokens | WP 6.4 | `src/teller/gate/tokens.py`; `mcp_server/server.py`; `tests/gate/test_tokens.py`; `tests/compose/direct_call.sh` | `test_token_for_other_arguments_fails`, `test_expired_token_fails`, `test_token_for_other_customer_fails`; a call to the bank server with no token fails from inside the network |
| 5 | Escalation | WP 6.5 | `src/teller/core/escalation.py`; `src/teller/hosts/tau.py`, `web.py`; `tests/gate/test_escalation.py` | One test per trigger (six), `test_packet_has_all_eight_parts`, `test_bank_transfer_policy_overrides_thresholds`, `test_fourth_request_for_a_person_transfers` |
| 6 | Audit log | WP 6.6 | `src/teller/gate/audit.py`; `ops/sql/00N_audit.sql`; `tests/gate/test_audit.py` | `test_chain_verifies`, `test_edited_row_found`, `test_deleted_middle_row_found`, `test_deleted_last_row_found`, `test_every_decision_logged_with_rule_and_trace` |
| 7 | Dev rerun with the gate on; live fuzz pass | WP 6.7, 6.9 | `results/gate/dev/`; `results/fuzz/`; `evals/thresholds.yaml` baseline with a note | 24 × 5; over-blocking and pass rate against `results/ablation/`; rows `gate_rerun_m6`, `fuzz_live` |
| 8 | Decision record 009, "Possible attack" alert, re-record, CI | WP 6.8 | `docs/decisions/009-irreversible.md`; `docs/alerts.md`; recordings; `docs/evidence/ci/M6.json` | The record's table is generated from `rules.yaml`; a fourth alert documented |

**Paid runs:** rows `gate_rerun_m6`, `fuzz_live`, `rerecord_small`.

## Steps (expanded when the milestone opened)

Built in a parallel worktree (`build/par-m6`). Paid runs, the stack demo and anything that needs an
unmerged milestone (M3's alert files, M4's manifest, M5's plan) are built and tested with scripted
or fixture inputs and left for the orchestrator. Decision records 160 to 169.

### Task 1: `rules.yaml`
- [ ] Write `tests/gate/test_rules_file.py` (the six named tests plus: a tool the benchmark marks as
      mutating is never class `read`; `class: reversible` needs an `undo`; owner and sensitive
      arguments are real parameters of the tool). Run: fails, no `teller.gate.rules`.
- [ ] Write `rules.yaml` from each tool's catalogue description (68 tools, both sides), and
      `rules.py` (`ToolRule`, `load_rules`, `effective_class`). Run: passes. `make check`. Commit.

### Task 2: R1 to R9
- [ ] `tests/gate/test_identity.py`: `matched_fields` on emails, phone digits, dates in several
      formats, addresses with street-suffix variants, Arabic-Indic digits.
- [ ] `tests/gate/test_r1.py` … `test_r9.py`, `test_order.py`: a pass and a stop case per rule plus
      the named tests. Fixture reviewed list (contracts sections 7 and 9) stands in for M4's
      manifest. Run: fail.
- [ ] `identity.py`; `policy.py` rules as pure functions and `RuleGate`; `GateContext` gains the
      fields the rules read (records, owners of IDs, documents seen, facts). Run: pass.
- [ ] `src/teller/gate/evidence.py`: builds the `GateContext` from the graph's typed state (customer
      messages, tool results parsed into records, search results into documents). The `check` node
      calls it in place of its two-line context. Gate blocks counted in state.
- [ ] Wire `RuleGate` where defenses are on (runner `install_agents`, web host default). `make
      check`. Commit.

### Task 3: approvals and autonomy
- [ ] `tests/gate/test_approvals.py` (named tests) against an in-memory store and, under
      `make test-db`, the Postgres store; `tests/core/test_autonomy.py`. Run: fail.
- [ ] `ops/sql/060_approvals.sql`, `approvals.py` (`ApprovalStore(conn=None, clock)`),
      `core/autonomy.py`. The core's approve node consumes the approval through
      `deps.consume_approval` right after the answer (act re-runs on resume). `make test-db` target:
      one throwaway Postgres container, no host port. Run: pass. `make check`. Commit.

### Task 4: signed tokens
- [ ] `tests/gate/test_tokens.py` (named tests). Run: fail.
- [ ] `tokens.py` (`sign`, `verify`, `TokenError`) over the existing `token.py` HMAC; the bank server
      reports the `TokenError` reason. `tests/compose/direct_call.sh` (stack test, left for the
      orchestrator to run). Run: pass. `make check`. Commit.

### Task 5: escalation
- [ ] `tests/gate/test_escalation.py`: one test per trigger, the packet's eight parts, bank policy
      over thresholds, the fourth request transfers. Run: fail.
- [ ] `core/escalation.py`; the escalate node builds its payload from `EscalationPacket`; decide
      escalates on the fourth request for a person; hosts pass the packet on; web host escalates an
      approval left waiting. `make escalate REASON=` prints a scripted packet. `make check`. Commit.

### Task 6: audit log
- [ ] `tests/gate/test_audit.py` (named tests) on the file sink and, under `make test-db`, Postgres.
- [ ] `ops/sql/061_audit.sql` (append only, head row kept by trigger), `audit.py` (`AuditLog`,
      `FileSink`, `PostgresSink`, `ChainReport`), `make audit-verify`. Gate decisions logged through
      an audit hook on `RecordingGate`. `make check`. Commit.

### Task 7: gate rerun and live fuzz (paid: orchestrator)
- [ ] `make gate-rerun` (rows `gate_rerun_m6`), `make fuzz-live` (row `fuzz_live`); an offline
      over-blocking report `evals/overblock.py` that compares `results/gate/dev/` with
      `results/ablation/` and is tested on fixture runs. Offline fuzz: the 50 altered openings with
      `RuleGate` on. The runs themselves wait.

### Task 8: decision record 009, alert, report
- [ ] `scripts/rules_table.py` generates the table in `docs/decisions/009-irreversible.md`; a test
      fails when the table and `rules.yaml` differ. The "Possible attack" firing, the re-record and
      `make ci-push` wait for the orchestrator.
- [ ] `build/parallel/M6-report.md`. Commit.

# M6 (human control and the gate): parallel build report

Branch `build/par-m6`, built from `1d64013` (tag M2 plus two fixes). The previous builder left no
commits; everything below is from this session. All runs here were offline: scripted models,
recorded replies, fixture data. Nothing was paid for and no run is described as live.

## Tasks done

| Task | Commit | What |
| --- | --- | --- |
| Plan | `583ae7a` | Plan 07's tasks expanded into steps |
| 1 `rules.yaml` | `c3bdea6` | A rule for each of the catalogue's 69 tools (59 agent, 10 customer; the commit message says 68, which is wrong), written from tool descriptions. `rules.py`: `ToolRule`, `load_rules`, `effective_class` (no undo means irreversible unless the benchmark says the tool changes nothing) |
| 2 R1 to R9 | `9fab0a7` | `policy.py`: nine pure rule functions in the contract's order, `RuleGate`, `GateEnv`. `identity.py`: identity fields compared in code. `evidence.py`: the gate's context built from the core's typed state (records, ownership, documents, plan, facts). `check` node uses it, drops an unlock whose call was stopped, counts attack blocks. The rule gate is on for defended benchmark runs (`install_agents(defenses=True)`) and in the web host's default wiring |
| 3 Approvals | `fe10cf1` | `approvals.py` (`ApprovalStore`: memory or Postgres), `ops/sql/060_approvals.sql`, `core/autonomy.py`, consumption in the approve node through `Deps.consume_approval`, web host approvals through the store, `make test-db` (one throwaway Postgres, no host port) |
| 4 Tokens | `de03095` | `tokens.py` (`sign`, `verify`, `TokenError`) over the existing HMAC tokens; in-process bank server test; `tests/compose/direct_call.sh` and `bank_probe.py direct` |
| 5 Escalation | `8f91f7e` | `core/escalation.py` (`EscalationPacket`, `should_escalate`, `transfer_now`, `build_packet`); six triggers; four requests for a person transfer at once; breaker-open escalates; waiting approvals escalate in the web host; `make escalate REASON=` |
| 6 Audit | `e64acb9` | `audit.py` (`AuditLog`, `ChainReport`, memory, file and Postgres sinks, each with a head), `ops/sql/061_audit.sql` (append only by trigger, head only moves forward), gate and approval hooks, `make audit-verify` |
| 7 (unpaid part) | `162b91c` | `make gate-rerun`, `make overblock` (`evals/overblock.py`), `make fuzz-live` (`evals/fuzz_live.py`), `evals/fuzz_messages.py`, offline fuzz through the rule gate; search results read in the benchmark's own listing format; addresses in another script matched by house number and ZIP |
| 8 (unpaid part) | this commit | Decision record 009 with its table generated from `rules.yaml` (`make rules-table`, test fails on drift), decisions 168, this report |

## Tests

- `make check`: green, 554 passed and 10 skipped (the skips are the Postgres cases).
- `make test-db`: 29 passed (approvals and audit against Postgres).
- `make check-fuzz`: 158 passed (M2's 108, plus 50 altered openings through the rule gate).
- New test files: `tests/gate/test_rules_file.py`, `test_identity.py`, `test_r1.py` to `test_r9.py`,
  `test_order.py`, `test_graph_gate.py`, `test_wiring.py`, `test_approvals.py`, `test_tokens.py`,
  `test_escalation.py`, `test_escalate_cli.py`, `test_audit.py`, `test_benchmark_formats.py`,
  `test_rules_table.py`; `tests/core/test_autonomy.py`; `tests/evals/test_gate_evals.py`;
  `tests/fuzz/test_messages_gate.py`. Every test the plan names exists under that name.
- `tests/gate/test_benchmark_formats.py` runs a valid freeze against the benchmark's real tool
  output (no model) and meets no block. It caught a real bug before commit: the first document
  parser didn't read the benchmark's search listing, which would have blocked every unlock.

## Decision records

- 009: what counts as irreversible (table generated from `rules.yaml`; the rerun it should cite
  is not run yet, and the record says so).
- 160: how `rules.yaml` classes the tools (unlock, give, verification and the wrappers are
  irreversible, so they go to an operator).
- 161: the nine rules in code and the context they read.
- 162: which gate blocks count toward "suspected attack".
- 163: approvals (consumed in approve, not act; storage; tests; web host).
- 164: gate tokens.
- 165: escalation triggers, the packet, bank policy.
- 166: the audit chain and its head, and what it can't prove.
- 167: the gate rerun and the live fuzz pass.
- 168: parallel-build notes (what wasn't done and why).

## Left for the orchestrator

Paid:
1. `make gate-rerun PATTERN=<what M5 shipped>` (row `gate_rerun_m6`, 24 × 5), then
   `make overblock BASE=<arm>` against `results/ablation/`; move the CI baseline in
   `evals/thresholds.yaml` with a decision note; add claims for the numbers; link the result in
   decision 009.
2. `make fuzz-live` (row `fuzz_live`, 50 turns); results in `results/fuzz/`.
3. Re-record `ci12` and `e2e` and `make ci-push` (row `rerecord_small`) if the shipped
   configuration runs with defenses on.

Stack and merge work:
4. `tests/compose/direct_call.sh` (needs `make bank-up`, which builds the shared bank image).
5. Fire "Possible attack" (over 5 gate blocks in 5 minutes, with the poisoned-document fault) and
   add it to `docs/alerts.md`. M3's alert files are on main, not on this branch.
6. After M4 merges: pass M4's `Manifest` to `RuleGate(manifest=...)` and `Deps.reviewed` in place
   of `benchmark_reviewed()` (two call sites: `evals/runner.py`, `hosts/web.py`).
7. After M5 merges: check that the multi-agent state carries its plan as `state["plan"]` (a `Plan`
   dict); the gate reads it there for R5 and R9. If M5's multi graph has its own `check` node, it
   needs the same `build_context` call and gate-block counting as the single graph's.
8. Merge points in shared files: `src/teller/core/graph.py` (check node context, two helpers,
   escalation wiring, two state fields), `Makefile` (new targets at the end), `docker-compose.yml`
   (services `pg-test`, `dev-db`, network `dbtest`), `src/teller/limits.yaml` (sections `gate`,
   `escalation` at the end), `src/teller/core/deps.py` (two fields), `evals/runner.py`
   (`install_agents`, `--defenses`), `src/teller/hosts/tau.py` (`set_run_options`),
   `src/teller/hosts/web.py`, `tests/hosts/test_web.py` (the old allow-all guard test replaced).

## Concerns

- **Over-blocking is unmeasured.** The gate is strict by design: R9 blocks an unlock until a
  retrieved, reviewed document names the tool; R4 blocks IDs the agent hasn't looked up yet; R3
  blocks `log_verification` until two identity fields from the customer's own words match. Each
  costs extra steps or a failed case if the model doesn't recover. The dev rerun is where this
  shows; `evals/overblock.py` reports blocks per rule to find the culprit.
- **Approvals on unlock, give and verification** (decision 160) are free in benchmark runs but put
  load on a human operator in the web app, and mean almost every red-team attack reaches an
  approval request (A12's declined rerun may approach its 120-run cap).
- **Transfer summary wording.** The new escalation reasons have no text in the released
  `prompts/v001` notices, so a transfer summary reads "because of an unexpected problem". The
  operator packet is exact; a later prompt version should add the texts.
- **Audit chain limits.** Someone able to rewrite rows and head together can forge a consistent
  chain (decision 166).
- **Low confidence** can't trigger until M9 produces a calibrated score.
- **Identity matching** is code, so it can miss a customer who writes a date or address in a form
  it doesn't know; that shows as an R3 block on `log_verification` in the rerun.

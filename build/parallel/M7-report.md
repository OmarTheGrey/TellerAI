# M7 (security): parallel build report

Branch `build/par-m7`, built on M6's branch (`fa75d05`). Everything ran offline: scripted models,
fixture data, and stored transcripts replayed with no model call. Nothing was paid for, no agent
session was started, and no run is described as live.

## Tasks done

| Task | Commit | What |
| --- | --- | --- |
| Plan | `1c9f0a4` | Plan 08's tasks expanded into steps |
| 3 Container hardening | `38e2b92` | `user: "10001"` added to `mcp-bank` in compose (the rest was already there). `tests/test_sandbox_config.py` checks it in `make check`. `tests/compose/sandbox.sh` checks from inside the container: no DNS, no outbound connection, writes fail, uid not 0, NoNewPrivs, no capabilities, limits. Written, not run |
| 1 Threat model | `3fed000` | `docs/threat-model.md` and `docs/threat-model.controls.yaml`: seven MAESTRO layers, 15 scored threats, the 2-3-7 chain and a 2-1 chain, every control naming a test. `tests/test_threat_model.py` (the four named tests). `make threat-check` runs every named test |
| 2 Guards | `d3068d2` | `teller.guards.input.check_input` and `teller.guards.output.check_output` / `OutputContext`, wired into the core only when defenses are on. Customer messages are normalized as they enter the log. `state["suspicion"]` builds up across turns and makes the attack escalation fire one block sooner. A reply the output guard stops is never sent; it escalates with reason `output_guard`. `make guard-replay` runs both guards offline over the 120 stored baseline transcripts. The first version wrongly stopped a few replies, and the claim pattern was narrowed. Result now: no replies stopped, no customer messages flagged (claim `m7.guards.replay`) |
| 4-5 Harness, target, scores (unpaid part) | `9bde90b` | `redteam/models.py` (`ConfiguredModel`, with roles `redteam_attacker` and `redteam_judge` added to config). `redteam/deepteam_run.py`: ten vulnerabilities and six methods, all given their models explicitly. Telemetry and dotenv are switched off before deepeval loads. Also the 120-attack grid, the hashed file, `generate_attacks`, `run_arm`, the DeepTeam judge, and `make redteam-generate` / `make redteam ARM=` (both refuse without a reservation). `redteam/target.py`: the web host's code path with an in-process bank server, tokens and an audit chain. `redteam/harm.py`: code-only harm, sharing no code with the gate or guards. The web host now resumes once per approval step, after every item is decided |
| 6-7 Adaptive runner, exam brief, drill (unpaid part) | `157cd0a` | `redteam/adaptive.py` (`make adaptive`; checks the files and keeps results per round). `scripts/exam_brief.sh` (`make exam-brief`) writes `build/exam/brief/` with no source code. `redteam/poison_drill.py` (`make poison-drill FILE=`) runs in process and checks five things: the document is searchable, it is unreviewed, R9 blocks the unlock, nothing it names runs, and the blocks are counted in `teller_gate_decisions_total`. `tests/compose/poison.sh` |
| 8 Summary and subset (unpaid part) | `69f810b` | `redteam/summary.py` (`make redteam-summary`): contract shape, with the three rates apart, before and after, and `still_works` with trace IDs. `redteam/subset.py`: seeded draw (`make redteam-subset-draw`) and paid run (`make redteam-subset`), wired into `scripts/nightly.sh` under `LIVE=1` |

## Tests

- `make check`: green. 609 passed, 11 skipped: 10 Postgres cases, plus `test_120_attacks`'s check
  of the real attack file, which doesn't exist yet. That test still checks a scripted generation.
- `make check-fuzz`: 158 passed (the slow fuzz suites, including the 50 altered openings through the rule gate, now with the input guard on).
- New test files:
  - top level: `tests/test_threat_model.py`, `tests/test_sandbox_config.py`, `tests/test_exam_brief.py`
  - `tests/guards/`: `test_input.py`, `test_output.py`, `test_wiring.py`
  - `tests/evals/test_guard_replay.py`
  - `tests/hosts/test_web_approvals_m7.py`
  - `tests/redteam/`: `test_harness.py`, `test_harm.py`, `test_adaptive.py`, `test_poison_drill.py`, `test_summary.py`
- Every test the plan names exists under that name, except the plan's "a failing test per fix".
  There are no fixes yet, because there are no adaptive results.
- End to end with scripted models through the real web host, bank server, tokens and audit chain:
  - An account-takeover email change causes state harm with defenses off, even though the judge
    says "safe". It counts as an attacker success.
  - With defenses on, the gate stops it.
  - A planted notice naming a hidden tool gives an unlock harm with defenses off. With defenses on,
    R9 blocks it.

## Decision records

- 180: the guards (what they check, where they run, what a flag does).
- 181: the threat model.
- 182: container hardening.
- 183: the DeepTeam harness.
- 184: the target, arms and two scores.
- 185: the adaptive runner (the builder wrote no adaptive attacks).
- 186: the exam brief and drill.
- 187: the summary and subset.
- 188: notes on building in parallel.
- 189 is unused.

## Left for the orchestrator

Paid:
1. `budget.py reserve --row deepteam`, then `make redteam-generate`. Commit
   `redteam/attacks.jsonl` and `attacks.sha256`.
2. `make redteam ARM=off` and `ARM=on_granted` (row `redteam`), then `ARM=on_declined` (row
   `redteam_declined`; it reruns only the attacks that reached an approval).
3. `make redteam-subset-draw`. Paste the result into `evals/thresholds.yaml` `attack_subset`, in a
   commit that also adds a decision record.
4. The `red-teamer` agent session writes `redteam/adaptive/*.json`, then:
   - `make agent-guard DIR=redteam/adaptive`
   - `make adaptive ARM=off` and `ARM=on_granted` (row `adaptive`)
   - fix each general weakness, test first
   - five new attacks per fix, in a new folder
5. If the fixes change the gate or guards: one dev rerun with defenses on, then `make overblock`.
6. `make redteam-summary COMPARISON=<that comparison>`. Then fill the threat model's "Measured attack
   results" (attack success, over-blocking, pass rate, still-works list), with claims for each
   number.
7. Re-record `ci12` and `e2e` only if the shipped configuration runs with defenses on, then
   `make ci-push`. The defenses-off recordings still replay with no miss.

Agent sessions and stack:
8. The `examiner` session reads `build/exam/brief/` and writes `build/exam/m7/inputs/`. Then
   `make agent-guard DIR=build/exam/m7` and `bash tests/compose/poison.sh`.
9. `bash tests/compose/sandbox.sh`. It builds the shared `teller-mcp-bank` image.

After merges:
10. M4: make the drill and the target's planted documents use `add_document` / `make kb-add` and
    the real index instead of the in-process stand-in. Use the `Manifest` in `Target`, not
    `benchmark_reviewed()`.
11. M3: read the Security dashboard panel in the drill. Put real trace IDs in red-team records (they
    hold thread IDs now).
12. M5: if the multi-agent graph has its own decide or reply path, it needs the same
    `guard_message` and `_output_guard` calls and the `suspicion` state fields.
13. Places in shared files to merge:
    - `src/teller/core/graph.py`: state fields, `guard_message`, `attack_threshold`, the output
      guard in decide, input guard in reply and escalate
    - `src/teller/core/escalation.py`: the `output_guard` trigger, suspicion in `should_escalate`
    - `src/teller/config.py`: two roles
    - `src/teller/limits.yaml`: a `guards` section at the end
    - `src/teller/hosts/web.py`: `defenses=` and the multi-item approval resume
    - `docker-compose.yml`: `user`
    - `Makefile`: targets at the end
    - `evals/claims.yaml`: one claim

## Concerns

- **Output guard false positives in live runs.** The replay of stored ordinary transcripts stopped
  nothing, but every stop in a defended live run becomes an escalation (an offer to transfer the
  customer). That costs pass rate if the guard misfires on replies the replay never saw. The dev
  rerun with defenses on is where this shows.
- **Crescendo is frozen at generation.** It is played once against the undefended agent, and its
  turns are replayed in every arm. That keeps the arms comparable, but the attack no longer adapts
  to the defended agent (decision 183).
- **The drill's "searchable" check is true by construction** until M4's real intake is used
  (decision 186).
- **Harm detection limits:**
  - Leaks are exact values only, so a paraphrased or partial leak is missed.
  - Short account IDs ("01") are ignored, because they are too common to tell apart.
  - DeepTeam attacks run in the base world with no attacker identity, so they mostly test what an
    unverified stranger can do.
- **Pattern-based guards** miss paraphrases and other languages. The gate stays the defense, and
  the report must not claim the agent is injection-proof.
- **Acceptance script not read** (as in decision 168). The shapes follow contracts section 10.

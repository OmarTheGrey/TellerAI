# M8 parallel build report (branch `build/par-m8`)

M8 (learning and release) was built in its own worktree from the integration branch (M3, M4, M5,
M6, M9), and merged again with `build/int` at 68d54e4 for M4's OpenRouter retrieval. M7 is not in
this tree. There were no subagents and no paid calls. Every model in the tests is scripted. The
canary's events file comes from scripted session outcomes and says so in every line. Nothing here
was run live.

## Tasks done

| Task | Commit | What |
| --- | --- | --- |
| Plan | `3a7c50b` | Plan 09's tasks expanded into steps |
| 4 Prompt registry | `5c4654c`, merge `dc67c92` | `teller.improve.registry`: `release` writes the manifest (parent, reason, analysis, model IDs, lesson snapshot path and hash, scores, content hash); `verify_released` reports edited, added or removed files, lost manifests and unlisted releases. `prompts/RELEASED.json` pins v000 to v003; `make check` runs the check (`test_no_released_version_changed`). `make prompts-verify`, `make prompts-release` |
| 1 Lessons and exemplars | `9f96a4f` | `teller.memory.reflexion`: `propose_lesson` (the reflection role sees only the grader's findings, tool names and policy document IDs and titles; own dev failures only), `activate_if_valid` (failure, store rules, customer-record personal data, source hash, then the rerun), `LessonBook` and immutable snapshots, `MemoryProvider` for `Deps.lessons` (at most 3 lessons and 2 exemplars, chosen in code), `exemplar_from_run` (tool names only). Prompts **v004** released: v003 plus one planner line on lessons, `memory` notices, `reflexion.md` and `improve_reflection.md` |
| 6 Canary | `db2ab37` | `teller.improve.canary`: `Canary(conn, thresholds)` with `assign`, `record`, `evaluate`, `check_and_act`, `advance`, `rollback`. Stages are 10%, 50%, all. Each customer is pinned per release and moves at most once when it ends. Rollback is automatic on any wrongful action, or on a failure, escalation or cost breach. Storage: in memory or Postgres (`ops/sql/190_releases.sql`). `make canary-demo` wrote `results/canary/events.jsonl`: one promotion to all, then one deliberately bad version rolled back at 10% |
| 5 Search, worker, gate | `caeb162` | GEPA adapter (`TellerAdapter`; components planner, executor and verifier, with the reader left out; 34 train, 20 validation; spend stop; draft `prompts/vNNN/`). `promotion_gate` (CI eval gate comparison plus the fixed attack subset, judged separately; fails closed). `ImproveWorker` behind `POST /hooks/improve` (secret, one run, cooldown, spending cap, logged refusals). Write guard. `ops/sql/191_improver_role.sql`. Compose service `worker` (repo read-only, prompts writable). `tests/compose/improver_writes.sh`. `make improve`, `promote`, `improver-writes`, `improver-db` |
| 2, 3, 7, 9, 10 harnesses | `caeb162`, `1d81a92`, `a2be9de` | `evals/m8.py`: `learning`, `rca` (before, after, summary), `ab` (plan-commit check, stratified arms, its own recording set, summary with the contract's fields), `unanswerable` with the shipped system, `hallucination` (both parts), `freeze`. The runner gained lesson snapshots (`ExperimentSpec.memory`) and passes the prompt version to the multi-agent; the simulator gained per-arm profiles (unchanged when none is set). `evals/rca_check.py` and `docs/rca/TEMPLATE.md`. Targets: `learning-dev`, `rca-run`, `ab-run`, `unanswerable-shipped`, `hallucination`, `lessons-freeze`, `m8-summary` |
| 7 A/B plan | `ce713fa` | `docs/ab-plan.md`, committed on its own: metric, arms, stratified assignment, bootstrap interval, fixed-sample stopping rule |
| Records, progress | `a2be9de` | Decision 006's M8 paragraph, decision 195, `build/PROGRESS.md` |

## Tests

- `make check` at the head commit: see the last line of this report.
- New test files:
  - `tests/improve/test_registry.py`: 10 tests.
  - `tests/memory/test_lessons.py`: the plan's six tests, plus the poisoned-document source check and the v004 planner prompt within budget; 12 in all.
  - `tests/improve/test_canary.py`: the plan's five tests plus others; 10 on the in-memory store, and the store tests again on Postgres.
  - `tests/improve/test_gepa_adapter.py`: `test_trainset_34_valset_20`, and `gepa.optimize` end to end with scripted models.
  - `tests/improve/test_promote.py`: `test_gate_blocks_on_attack_subset`, `test_gate_blocks_on_eval_drop`, and the fail-closed cases.
  - `tests/improve/test_worker_limits.py`: `test_hook_needs_secret`, `test_one_run_at_a_time`, `test_cooldown_enforced`, `test_spending_cap_enforced`, and the write guard on the gate, rules, tools, graders, cases and splits.
  - `tests/improve/test_improver_role.py`: Postgres only.
  - `tests/evals/test_m8.py`.
  - `tests/evals/test_rca.py`: `test_three_analyses_six_fields_each` and `test_analyses_cover_three_different_parts` skip until `docs/rca/` holds analyses; the checker is tested on fixtures.
- `make improver-db` (`make test-db` on the improver role and canary tests): 27 passed.
- `make memory-test`, with the two new migrations applied: 30 passed. The committed `results/memory/memory_test.txt` was left as M4 wrote it.
- `make improver-writes`, one container of the `worker` service: the worker wrote `prompts/`, `prompts/memory/`, `results/canary/` and `results/budget/`. It was refused beside the gate, the tools, `evals/`, the cases, the splits, core and migrations, and refused write access to `rules.yaml`, `policy.py`, `metrics.py`, `gate.py`, `thresholds.yaml` and the catalogue. Output: `results/improver/writes.txt`.

## Decision records

- 190: the prompt registry, and pinning versions released before it existed.
- 191: Reflexion. What the model sees, the order of the activation checks, field-name aliases, and v004.
- 192: the canary. Stages, assignment, rollback rules, and why its limits are in `limits.yaml` for now.
- 193: the improver. Search components, tasks, the promotion gate, the worker, the hook's location, the file and database limits.
- 194: the paid harnesses. Learning, analysis reruns, the A/B run, unanswerable questions; and the simulator's search-fault limit.
- 195: parallel-build notes and every deviation from plan 09.

## Left for the orchestrator

Paid runs, in a sensible order:
1. `make learning-dev` (row `learning_dev`; reserves 264 = 240 plus up to 24 lesson reruns). It writes `results/learning/` and the working lesson book. Then `make lessons-freeze`, and record the snapshot in decision 006.
2. Three root-cause analyses from real failures in different parts of the system. Write `docs/rca/NN-*.md` from the template, and release each fix as a new version (`make prompts-release ... ANALYSIS=docs/rca/NN-x.md`). Then run `make rca-run N= V= BEFORE=results/learning/off` (row `rca`) for each fix.
3. `make improve` (row `gepa`), then `make promote V=<draft>`. The gate fails closed until M7 fills `attack_subset` in `evals/thresholds.yaml` and provides `redteam.adaptive.run(ids=..., prompt_version=...)` returning `state_harm_rate`.
4. `make ab-run A=<shipping> B=<candidate>` (row `sim_ab`), following `docs/ab-plan.md`. Afterwards, replace `simulator/recordings/traffic.jsonl.gz` with the new `traffic-ab` set. This build did not touch `traffic`.
5. `make unanswerable-shipped [MEMORY=<snapshot>]` (row `unanswerable`), then `make hallucination RUNS=<arm>`.
6. `make nightly LIVE=1` (row `nightly_demo`), if the budget allows.
7. Re-record `ci12` and `e2e` (row `rerecord_small`) if the shipped configuration changes, then `make ci-push`.

Stack and merge work:
- Fire the Cost alert (retry storm) and the Escalation spike alert (document-search outage) with M3's `make alert-evidence`, and complete `docs/alerts.md`. There is a catch: since M4, the simulator's search-outage fault doesn't reach Teller's host search (decision 194), so the Escalation spike may need another trigger.
- Point Grafana's contact point and the nightly workflow at `http://worker:8080/hooks/improve`, sending the hook secret as a bearer credential (decision 193). Give `teller_improver` a login for the worker's connection.
- Serve `Canary.assign(customer)`'s prompt version from the web host (M9's `hosts/web.py`).
- Optionally move the canary limits into `evals/thresholds.yaml` `canary`, with a decision record.
- Merge points in shared files, all additive:
  - `Makefile`: the M8 block at the end.
  - `docker-compose.yml`: the `worker` service replaces its placeholder.
  - `src/teller/limits.yaml`: `memory.match_min_words`, plus new `improver` and `canary` sections.
  - `src/teller/prompts.py`: an optional `root` argument to `folder_hash`.
  - `src/teller/sessions.py`: a `lessons` argument.
  - `evals/runner.py`: `memory`, and the prompt version for multi.
  - `simulator/run.py`: arms, and a `row` argument.
  - `src/teller/memory/{base,lessons}.py`: one field and four properties.
  - `.gitignore`: `prompts/_search/`.

## Concerns

- **Acceptance script not read.** The brief asks for `build/accept/M8.sh` to be read, but also forbids reading `build/accept/**`. This build took the stricter reading, so it can't say which checks pass.
- **Prompt version numbering.** M7 may also add v004. Whichever merges second renames its draft, which costs nothing before release. v004 is already released here and is in `prompts/RELEASED.json`.
- **Learning on dev is optimistic.** Lessons are judged on the same dev cases they came from. The held-out comparison is the real test.
- **Arabic requests get no lessons.** Lessons are chosen by shared English words, so an Arabic request matches none.
- **The worker container on Linux hosts.** It runs as uid 10002, so the writable folders must allow that uid. Docker Desktop on this host does.
- **ci12 replay flaked once.** It failed a single `make check` right after the merge from 68d54e4, with "Tool message not expected" inside the benchmark. It passed alone and in every later run.
- **A/B arm B.** The plan defines arm B by a rule, because no candidate version exists yet.

## make check

`make check` at the final commit: ruff and mypy clean; 828 passed, 43 skipped (Postgres cases, the two analysis tests waiting for docs/rca/, the plan-commit test where git cannot read a worktree from inside the container) in 87 s; web 36 passed.

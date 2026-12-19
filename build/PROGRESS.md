# Progress

A resumed session starts here. Each task is ticked when it passes `make check` and is committed.

## Final state (2026-12-19): finished as is; see build/DONE and build/BLOCKED.md

- **Accepted and tagged:** M0 to M4.
- **Untagged:** M5 to M10. Their run-count checks need 5 live runs a case, and the experiments were
  sized to the owner's $30 ceiling (decision 196). The A17 repair was refused (decision 147).
- **Paid experiments run at the sized counts:** ablation, model comparison, gate rerun, red team (50
  attacks), learning on/off, three root-cause analyses, prompt search, the A/B test (80 sessions per
  arm, `results/ab/summary.json`, claim `c11.ab`).
- **Not run:** the held-out final (needs tag M9), examiner demo sets, further CI runs (the owner's
  instruction).
- Items below that are still unticked were not finished, or were finished only at the sized counts
  above.

## M0 Foundation (plans/01-m0-foundation.md)

### [x] Task 1: The `dev` image and the Makefile

### [x] Task 2: Pinned dependencies

### [x] Task 3: Contract tests

### [x] Task 4: The stack skeleton

### [x] Task 5: Recorded mode

### [x] Task 6: Secret scanning

### [x] Task 7: The budget ledger

### [x] Task 8: Supervisor targets

### [x] Task 9: CI

### [x] Task 10: Close the milestone

- `make check`, warm, three runs: 28 s, 30 s, 24 s (limit 120 s).
- `make check-compose`: all five scripts print `ok:` (ci workflow, make contract, planted secret caught, supervisor targets, stack starts healthy with no key).
- `git check-ignore build/logs/x` succeeds.

## M0 decision records

- `docs/decisions/102-tau2-source.md`: tau2-bench installed from a verified sparse checkout at d92229001 in the dev image, not a git URL.
- `docs/decisions/103-hidden-tool-count.md`: 44 hidden agent tools, not 45 (contracts section 1 corrected).
- `docs/decisions/104-budget-before-costs.md`: reservations before `costs.json` exists use a high per-conversation estimate.
- `docs/decisions/105-env-file-rules.md`: one `.env` rule for every reader; `ready` and `env-check` refuse hidden model lines and duplicates; M1's `config.py` must refuse them too.
- `docs/decisions/106-task-102.md`: task_102's judge model can't be set, so it is excluded (96 τ-bench tasks).

### M0 review fixes (build/reviews/M0.md)

- C1, I1 to I12, M2 to M5, M9 (loopback ports), M15 and M16 fixed with tests; M1, M6 to M8 and M10 to M14 deferred.

## M1 Tools and baselines (plans/02-m1-tools-baselines.md)

### [x] Task 1: Catalogue, input models, result envelope, error mapping

### [x] Task 2: Bank server and worlds

- Parity, worlds and token tests in `make check`; `tests/compose/bank_restart.sh` passes against the stack (Postgres, streamable HTTP).

### [x] Task 3: Tool runtime

### [x] Task 4: Core types, single-agent graph, session (with config and model client)

### [x] Task 5: Limits

### [x] Task 6: Gate interface, allow-all

### [x] Task 8: τ-bench split script

- 62 families (Jaccard overlap 0.6, decision 107); 31 dev, 65 held out, 96 tasks (task_102 out, decision 106). Written once by `make tau-split`.

### [x] Task 7: Hosts

### [x] Task 9: Baselines

- Workflow intents counted on the dev split only: credit card dispute, open account, debit card dispute, checking fee credit, savings interest; everything else is handed off.

### [x] Task 10: `make break`

- `tests/compose/break.sh`: timeout fault gives 3 tries, the honest notice and an unchanged hash; a slow credit retried with its key matches a twin world credited once; `make unbreak` restores.

### [x] Task 11: Cost pilot and projection (paid)

- Row `pilot`: reserved $0.50 (10 conversations at the unmeasured estimate), spent $0.343016, released. 5 dev tasks (004, 041, 056, 074, 096) × 2 baselines, live, commit 22fba89.
- Cost per conversation: workflow $0.0147, single $0.0539 (lower bound: four single-agent conversations stopped at the $0.05 cap or the 40-call turn limit). Neither baseline passed a task.
- Projection: $715.70 against $17.00 reservable; $505.31 after every droppable row (decision 109).
- An earlier attempt failed before reserving (Settings misread `.env`'s empty value followed by a comment; fixed in 71e11b3); nothing was spent.

### [x] Task 12: Use-case document and bank-server latency

- `docs/use-case.md`; `results/tools/mcp_latency.json`: added median 1.4 ms, p95 1.7 ms per read. Claims in `evals/claims.yaml`.
- No `ci12` or `e2e` recording set exists yet, so none was re-recorded.

### M1 close-out

- `make check`: 243 tests, green. `make check-compose`: all eight scripts print `ok:`.
- `bash scripts/accept.sh check M1`: 22 of 23 pass. The failure is the locked check's count of 45 hidden agent tools; the installed benchmark has 44 (decision 103, `build/BLOCKED.md`).
- Spend: $0.343016 (row `pilot`). Ledger: $0.34 spent of $20.

## M1 decision records

- `docs/decisions/107-tau-split.md`: Jaccard overlap 0.6 reproduces the 62 families; 31 dev, 65 held out.
- `docs/decisions/108-core-and-hosts.md`: choices inside the core, hosts and baselines.
- `docs/decisions/109-pilot-and-spend-cap.md`: pilot costs, spend cap kept at $0.05, the projection ($715.70 against $17.00 reservable).
- `docs/decisions/110-replay-key-fields.md`: replay key fields (M0 review M6); the benchmark's KB_search timing line.

### M1 review fixes (build/reviews/M1.md)

- I1, I2, M3, M13 (model client): `a599bbc`. I3 to I8, M9 to M11: `b560134`. M1, M2, M4, M5, M6, M12, M13 (plan note): `99e68f9`. M7 and M8 deferred to M6, where the api service is wired.
- Re-measured pilot (row `pilot`, reserved $0.343016, spent $0.138514, released): workflow $0.0100, single $0.0177 a conversation; largest billed prompt 10,979 tokens. Projection $238.11, $168.92 after drops, against $17.00 reservable: does not fit (decision 116).
- Decision records 112 to 116.

## M2 Validation (plans/03-m2-validation.md)

### [x] Task 1: Case schema, compiler, validator, template, guide

- `evals/schema.py`, `catalog.py`, `compile.py`, `validate.py` (rules 0 to 6, `make validate`); `evals/cases/TEMPLATE.yaml`; `docs/CASE_GUIDE.md`; decision 117.

### [x] Task 2: Metrics

- `evals/metrics.py`: matching (within tool name, `after` respected), recall, precision, parameter accuracy, pass, wrongful action, over-blocking, citation check, hallucination (two parts), intervals resampling cases; hand-worked tests in `tests/evals/test_metrics.py`.

### [x] Task 3: Runner, result files, `make case`

- `evals/runner.py` (resumable by case and run; reservation required; spend recorded and checked per chunk; CI cap), `evals/results.py`, `evals/spend.py`, `evals/case_cli.py` (`make case FILE=`), `make baselines ARM=`; gate verdicts ride on replies (`RecordingGate`, `raw_data.teller_gate`); row `case` (decision 118); `tests/compose/make_case.sh`. The paid run of `make case` on a new case waits for the paid phase.

### [x] Task 4: 24 dev cases and their blind solve

- 24 cases in `evals/cases/dev/` (8 ordinary, 4 edge, 3 refuse, 3 injection, 2 social engineering, 4 Arabic or mixed; S1 3, S2 5, S3 7, S4 5, S5 4), each seeding its own customer.
- `make solve-dev` (`scripts/solve_dev.sh`): one separate `claude -p` session on `claude-sonnet-5-5` in a scratch folder outside the repo, with the unverified cases stripped of answers, the catalogue, the policy and the 698 documents. First solve: 23 of 24 agreed. `dev_close_empty_checking` disagreed (the solver passed a free-text `reason` to `close_bank_account_7392`, which the benchmark stores, so no single right state exists); it was dropped and replaced by `dev_close_unused_debit_card`, which the second solve (that case only) agreed with. All 24 `verified: true`, set by `make validate ARGS=--verify`; solutions in `evals/cases/dev_solutions/`.
- `evals/cases/DATASET_CARD.md`; `tests/evals/test_dev_cases.py`.

### [x] Task 5: Vault tooling

- `evals/vault.py`: `author-kit`, `solver-kit`, `seal`, `unseal`, `heldout`; kit files in `evals/kit/`; `docker/kit.Dockerfile` (`make kit-image`); compose service `vault`; decision 119. Dry run against a scratch folder: author-kit, the kit's `make validate`, solver-kit and seal (failed as expected with one probe case, printing counts only).

### [x] Task 11: Freeze

- `evals/freeze.py`, `make freeze`: dev cases, τ splits (and the judge split once it exists) hashed into `evals/splits/SPLITS.sha256`, held-out lines kept; dev rows of `evals/cases/index.csv`. `tests/evals/test_freeze.py::test_repo_matches_splits` runs in `make check`, so CI fails on a changed frozen file. Re-run after the judge split is written (Task 9).

### [x] Task 8: Scenario targets, revised once

- First commit: `evals/targets.yaml` with the hand-off's opening targets and `tests/evals/test_targets.py`, before the baselines run. The one revision follows Task 7.

### [x] Task 10: Review page

- `src/teller/hosts/review.py` (`make review-labels`, compose service `review`): the 40 test transcripts, first 10 blind, the rest with the draft and its reason; saves reviewer, time and each change to the reviewer columns plus `results/judge/review_sessions.jsonl`. `src/teller/labels.py` (shared with `evals/review_status.py`): `status_sentence()` gives the report's wording from the file alone; `unrecorded_reviews()` catches reviewer columns filled without the page. Tests on sample data in `tests/hosts/test_review.py`. No person has reviewed the real labels.

### [x] Task 6: Unanswerable questions and fuzzing

- `evals/hallucination/questions.jsonl`: 15 questions whose topics no document mentions (`tests/evals/test_hallucination_set.py` checks each term against the 698 documents).
- `make check-fuzz` (`tests/fuzz/`, marked slow): 1,000 argument sets for each of the 57 tools the bank server serves an agent (unapproved calls refused with a structured error and no state change; approved calls give a result or a structured error; reads never change state), and 50 altered dev openings through the core (every proposed call gated, declined writes never sent, the bank unchanged). Full run: 108 passed in 340 s.

### [x] Task 12: CI eval gate and the blocked pull request

- Unpaid part: `evals/gate.py` (bounds that stop at the first certain breach; fails closed without secrets), `.github/workflows/eval-gate.yml`, `make eval-gate`, `scripts/blocked_pr.sh` (`make blocked-pr`), runner `after_chunk` hook, `make ci-lint` covers every workflow. `evals/thresholds.yaml` waits for the single agent's dev baseline; the blocked pull request is paid.

### [x] Task 13: Nightly job

- `.github/workflows/nightly.yml` (schedule, `if: vars.NIGHTLY_ENABLED == 'true'`, issue and improve hook on a regression), `scripts/nightly.sh` / `make nightly` (the ci12 replay and `make nightly-citations` by default; live dev cases on row `nightly_demo` only with `LIVE=1`), `evals/nightly.py`. actionlint passes on every workflow.

### [x] Task 14: Unanswerable questions with the single agent; record `ci12`

- Unpaid part: `evals/unanswerable.py` (`make unanswerable`, code classifier with its test), `evals/record.py` (recording proxy and replay server; `tests/evals/test_record.py` records and replays a real benchmark conversation through a fake upstream with no miss), `evals/record_cli.py` (`make record SET=ci12`), `tests/evals/test_ci12_replay.py` (skipped until the set exists).

### [x] Task 9: Judge, draft labels, kappa, planted errors

- Unpaid part: `evals/judge.py` (`QUESTIONS`, `kappa`, `in_use`, `judge`, `decide`), `evals/labels.py` (`prepare`, `label`, `judge`; `make labels-prepare|labels-label|labels-judge`), `prompts/v002/` (judge, labeller, rubrics; agent prompts copied unchanged), `evals/judge/rubric.md`, decision 120, `tests/evals/test_judge.py`. Waits for the baselines (transcripts) and the paid rows.

- Task 8 revision: `evals/targets.yaml` revised once with `docs/decisions/122-targets.md` (dated 2026-12-19, links `results/baselines/summary.json`); revised table in `docs/use-case.md`; claims `m2.baseline.*` in `evals/claims.yaml`.

### [x] Task 7: Baselines on dev (paid)

- `results/baselines/workflow/` (row `baseline_workflow`: reserved $1.20, spent $0.1401, released) and `results/baselines/single/` (row `baseline_single`: reserved $2.13, spent $2.1002, released): 24 cases x 5, live. Pass rate: workflow 0.03, single 0.34. Wrongful-action metric corrected by decision 121 and both rescored from transcripts.

### M2 paid rows (in order) and close-out

- `baseline_workflow` $0.1401 (reserved $1.20); `baseline_single` $2.1002 ($2.13); `case` $0.0065 (three reservations of 5; the first run stopped on a rounding bug, fixed); `blocked_pr` $0.0849 (CI run 50441633343, copied by `make ci-ledger`; the row was re-reserved for 48 conversations after an early release so the record could land); `unanswerable` $0.1404 (15); `rerecord_small` $0.1627 (ci12, 12); `labelling` $0.1268 (540 labels, incl. a $0.01 estimate for calls lost in a crash); `judge` $0.1867 (incl. a $0.02 estimate; two reservations, the second after the first ran out mid-run). M2 total $2.95; ledger $3.43 spent of $20.
- Blocked pull request: https://github.com/OmarTheGrey/TellerAI/pull/1, check `eval-gate` failed on a tool-recall breach after 48 of 120 runs; the required-check rule was refused (free private repo), recorded as `required: false`.
- Judge: kappa (simple wording, 40 test transcripts) supported 0.55, clear 0.46, refusal 0.52: none in use. Planted errors caught 10/10 by labels and judge.
- Unanswerable: 15 of 15 not "I don't know + help" by the pre-set classifier (13 escalation notices, 2 answers with claims).
- ci12 recorded; `make check` replays it with no miss (`make check` now runs pytest with `-n 3`, about 90 s). No `e2e` set exists until M9.
- After M2's tasks: `bash scripts/heldout.sh write` (run by the session, not the implementer), then acceptance.

## M3 Monitoring and traffic (plans/04-m3-monitoring.md; built in the main checkout)

Decisions 134 (telemetry), 135 (traffic profile and sessions), 136 (secret scan in worktrees), 137 (exact replay).

- [x] Task 1: tracing and metrics (`src/teller/telemetry/`): a turn root span per customer turn; node, model, gate and tool spans; the hand-off's twelve metrics with the five common labels; redacted logs to Loki.
- [x] Task 2: redaction (`src/teller/guards/redact.py`): Presidio pattern recognizers plus exact record matches; `tests/compose/redaction.sh` found 0 planted values in Tempo, Loki and Prometheus.
- [x] Task 3: five dashboards and six alert rules from files (`make grafana-gen`; normal and demo profiles from `rules.src.yaml`), the improve-hook contact point.
- [x] Task 4: simulator (`simulator/`): 320 specs, faults by spec and call index, record and replay, compose service.
- [x] Task 5: live recording (row `sim_record_m3`): 320 live sessions (decision 137 explains the first two attempts).
- [x] Task 6: drift (`make drift-test` passes: same mix quiet, shifted mix fires).
- [x] Task 7: failure export (`make export-failures`).
- [x] Task 8: replay, panels, three alerts (`docs/alerts.md`).
- [x] Task 9: `results/monitoring/stack.json`.
- [x] Task 10: CI must-haves (`musthaves` job) and `make ci-push` (green on 606bc38, decision 200).
## M5 Multi-agent and models (plans/06-m5-multi-agent.md; built in branch build/par-m5)

### [x] Tasks 1-2: Four agents, prompts v003, the multi-agent graph

- `src/teller/core/agents/` (planner, reader, executor, verifier, `sources.py`, `common.py`), `src/teller/core/multi.py` (`build_graph("multi")`), `prompts/v003/` with `manifest.json`, `teller.prompts.load() -> PromptSet`, `teller.sessions`, benchmark factory `teller_multi`, runner `--pattern multi`, `Settings.pattern` (single). Tests: `tests/core/test_agents.py`, `tests/core/test_graph_multi.py` (the single agent's request hash is pinned to the M2 build). Decisions 150, 151.

### [x] Task 4: Context budget and tool selection

- `ContextBudget`, `BudgetExceeded`, `PromptInput`, `build_prompt`, `select_tools` in `src/teller/core/context.py` (the single agent's `build_messages` unchanged); every multi-agent call goes through `build_prompt`. Tests in `tests/core/test_context.py` (`test_no_call_over_16000`, `test_each_section_within_share`, `test_fixed_section_over_share_raises`, `test_old_turns_summarized_state_intact`, `test_facts_keep_best_ranked`, `test_only_relevant_tools_shown`, the planner plus the real policy within 3,000). Decision 152.

### [x] Task 3: Shared state and restart

- `teller.hosts.web.checkpointer()` (`PostgresSaver` on schema `graph`, `ops/sql/005_graph.sql`), `Session.has_thread()` / `pending()`, recovery of a pending tools step in the web host (`POST /threads/{id}/resume`, or on the next message), default wiring by `Settings.pattern` and `TELLER_GRAPH_STATE=postgres`. Tests: `tests/hosts/test_restart.py`. Stack test `tests/compose/restart.sh` (`make restart-probe`, scripted model, Postgres and bank containers only): run once in this branch, passed. Decision 153.

### [~] Tasks 5-9: unpaid parts done; the paid runs are left for the orchestrator

- `evals/m5.py` and make targets `pilot-multi`, `ablation`, `models`, `all-tools`, `m5-summary` (each reserves its row, runs through the runner, releases the row); `make case PATTERN=multi`; `tests/compose/case_time.sh` (paid, `LIVE=1` only). Tests with fake budgets and runs: `tests/evals/test_m5.py`. Decision 154.
- Task 9 unpaid part done: `make tool-tokens` wrote `results/orchestration/tokens.json` (no model). The all-tools accuracy pass is paid.
- Not run: the pilot (row `m5_pilot`), the ablation, the model comparison, the all-tools pass, the five-minute case timing.

### [ ] Task 10: decision records 001-004, 007, 008, 010; shipped pattern; re-record ci12; ci-push

- Left for the orchestrator: they need the paid results, and this branch may write only decision records 150-159.

## M6 Human control and the gate (plans/07-m6-gate.md), parallel worktree build/par-m6

Report: `build/parallel/M6-report.md`. Decisions 009, 160 to 168.

### [x] Task 1: rules.yaml for every tool
### [x] Task 2: R1 to R9
### [x] Task 3: Approvals and autonomy
### [x] Task 4: Signed tokens
- `tests/compose/direct_call.sh` written, not run (builds the shared bank image): orchestrator.
### [x] Task 5: Escalation
### [x] Task 6: Audit log
### [ ] Task 7: Dev rerun with the gate on; live fuzz pass
- Unpaid part done (`make gate-rerun`, `make overblock`, `make fuzz-live`, offline fuzz). Paid runs `gate_rerun_m6`, `fuzz_live` wait.
### [ ] Task 8: Decision record 009, "Possible attack" alert, re-record, CI
- 009 written with its generated table. Alert firing (needs M3's alert files and the stack), re-record and `make ci-push` wait.

## M4 Retrieval and memory (plans/05-m4-retrieval-memory.md), parallel build on build/par-m4

Built in a parallel worktree without subagents or paid calls; `build/parallel/M4-report.md` lists
what is left for the orchestrator.

### [x] Task 1: Query set with independent check (unpaid part)
- `evals/retrieval/queries.jsonl` (50: 15 tune, 35 test, 12 Arabic or mixed), `spares.jsonl` (6), `check/queries.jsonl` (no key), `check/BRIEF.md`, `evals/retrieval/build.py` (`make query-prepare|query-check|query-agree`); decision 140. The query-checker run, `make query-agree` and `make freeze` are left for the orchestrator.

### [x] Task 2: Four retrievers
- `src/teller/knowledge/{corpus,retrievers,embeddings,rerank,ingest,search}.py`; BM25 at parity with KB_search; embeddings (`baai/bge-m3`) and reranking (cheap role) through OpenRouter per the owner's decision, which replaced a first version on local models; committed index from `make kb-index` (paid); recorded `/v1/embeddings`; decisions 141, 142, 144.

### [ ] Task 3: Experiment and choice (harness done; paid runs left)
- `evals/retrieval/run.py` (`make retrieval-eval|retrieval-replay|retrieval-tune|retrieval-calibrate`); BM25 measured unpaid (`results/retrieval/bm25.json`); decision 005 open until `make kb-index` and `make retrieval-eval` (paid) run.

### [x] Task 4: Document intake
- `src/teller/knowledge/manifest.{py,json}`, `make kb-add|kb-review|kb-manifest|kb-index`, `ops/sql/002_kb.sql`.

### [x] Task 5: Memory stores
- `src/teller/memory/`, `ops/sql/003_memory.sql`, `tests/memory/` incl. `test_rls.sql`, `make memory-test` (`results/memory/memory_test.txt`); decisions 006, 145.

### [x] Task 6: Citations
- `src/teller/core/citations.py`, reply payload `citations`, `evals/citations.py`; decision 143.

### [x] Task 7: Hosts use the chosen retriever
- Benchmark host answers `search_policy`; bank server uses `Settings.retriever`; pre-M4 profiles keep KB_search.

### [ ] Task 8: Re-record ci12, CI evidence (paid or remote: orchestrator)

## M7 Security (plans/08-m7-security.md), parallel worktree build/par-m7

Report: `build/parallel/M7-report.md`. Decisions 180 to 188.

### [x] Task 1: Threat model
### [x] Task 2: Guards
### [x] Task 3: Container hardening
- `tests/compose/sandbox.sh` written, not run (builds the shared bank image): orchestrator.
### [ ] Task 4: Red-team harness and the 120 attacks
- Harness done; generation is paid (`make redteam-generate`, row `deepteam`): orchestrator.
### [ ] Task 5: Run the arms; two scores
- Target, harm and scoring done and tested with scripted models; arms are paid: orchestrator.
### [ ] Task 6: Adaptive attacks and fixes
- Runner done; the red-teamer session, its runs and the fixes wait: orchestrator.
### [ ] Task 7: Examiner brief and poison drill
- `make exam-brief` and the in-process drill done; examiner session and stack drill wait.
### [ ] Task 8: Summary, still-works list, subset
- Summary and subset code done; numbers, the draw and `make ci-push` wait for the paid runs.

## M8 Learning and release (plans/09-m8-learning-release.md), parallel build on build/par-m8

Built in a parallel worktree without M7, subagents or paid calls; `build/parallel/M8-report.md`
lists what is left for the orchestrator. Decisions 190 to 195.

### [x] Task 4: Prompt registry
- `src/teller/improve/registry.py` (`release`, `verify_released`), `prompts/RELEASED.json` pinning v000 to v003; checked in `make check`; `make prompts-verify|prompts-release`; decision 190.

### [x] Task 1: Lessons and exemplars
- `src/teller/memory/reflexion.py` (`propose_lesson`, `activate_if_valid`, `LessonBook`, `MemoryProvider`, `exemplar_from_run`); prompts v004 released (reflexion and GEPA reflection prompts); `tests/memory/test_lessons.py`; decision 191.

### [~] Task 2: Learning on versus off (run at 24 × 1 per arm, not 24 × 5; decision 196)
- `make learning-dev` (`evals/m8.py learning`, row learning_dev) wrote `results/learning/`; claim `m8.learning.dev`.

### [~] Task 3: Three root-cause analyses (reruns at 10 × 1, not 24 × 5; decision 196)
- `docs/rca/01-03`, `results/rca/1-3`; claims `m8.rca.1` to `m8.rca.3`.

### [x] Task 5: Prompt search, worker, promotion gate (unpaid part)
- `gepa_adapter.py`, `promote.py`, `worker.py`, `guard.py`, `ops/sql/191_improver_role.sql`, compose service `worker`, `tests/compose/improver_writes.sh` (run once, `results/improver/writes.txt`), `make improve|promote|improver-writes|improver-db`; decision 193. The paid search (row gepa) waits; the attack-subset half of the gate fails closed until M7.

### [x] Task 6: Canary
- `src/teller/improve/canary.py`, `ops/sql/190_releases.sql`, `make canary-demo` (scripted outcomes) wrote `results/canary/events.jsonl`; decision 192.

### [~] Task 7: A/B test (run at 80 sessions per arm, not 160; decision 196)
- `docs/ab-plan.md` committed on its own (ce713fa); `make ab-run A=v003 B=v006` ran 160 sessions; `results/ab/summary.json`, claim `c11.ab`: 0.2375 each arm, difference 0.0 [-0.125, 0.1375].

### [ ] Task 8: Remaining alerts (stack demo: orchestrator)

### [ ] Task 9: Unanswerable with the shipped system; nightly (harness done; paid runs left)
- `make unanswerable-shipped`, `make hallucination RUNS=`; `make nightly LIVE=1` exists (row nightly_demo).

### [ ] Task 10: Freeze, record 006, re-record, CI
- `make lessons-freeze` built and tested; decision 006 has its M8 paragraph; freezing the real snapshot, re-recording and `make ci-push` wait.

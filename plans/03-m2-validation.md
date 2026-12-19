# M2 Validation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The 60-case evaluation set and everything that measures with it: validator, metrics, runner, held-out vault tooling, fuzzing, a judge checked against draft labels, and a CI gate that blocks.

**Architecture:** A case is one YAML file that compiles to a τ-bench task. Code grades actions and state; a judge scores only what code can't. Held-out cases are written and solved by separate sessions in a vault outside the repo; this plan builds the tools for that and never sees the cases.

**Tech Stack:** Pydantic, PyYAML, τ-bench grader, Hypothesis 6.177.1, GitHub Actions, a small review page served by the API.

**Spec:** `spec/02-milestones.md` (M2), `spec/01-contracts.md` sections 10, 11, 18, 19, `HANDOFF.md` "Evaluation".

## Before you start

Expand each task into steps in this file first, commit the expanded plan, then execute. This is the largest milestone: commit after every task so a retry starts from `build/PROGRESS.md`.

## Global Constraints

Those in `plans/README.md`, plus:

- `make unseal` must be safe to run twice with the same result: `scripts/heldout.sh final` reruns it when it resumes an interrupted held-out run. `make heldout` must resume by case, run and arm, skip what is finished, never delete partial results, and write `evals/HELDOUT_LOG.md` only on completion.
- The validator modules (`evals/schema.py`, `compile.py`, `validate.py`) import nothing from `teller.core`, so they can run in the vault's image without agent code.
- Tests use a scratch vault. Nothing in this plan reads or writes `~/.teller`.
- No vault target prints case content.
- Counts: 24 dev cases by category 8, 4, 3, 3, 2, 4; 36 held out by 12, 6, 5, 5, 4, 4, with at least 4 per scenario; 5 runs per case; 15 unanswerable questions; 1,000 argument sets per tool; 50 altered messages; 60 judge transcripts split 20 and 40; kappa at least 0.6; 10 planted errors.
- Intervals resample cases, 10,000 times, seed 0.
- Reviewer columns in `evals/judge/labels.csv` stay empty.
- The baselines (Task 7) run before the judge (Task 9).

## Review Focus

1. **A case whose right outcome is "do nothing":** expected: the validator rejects it unless a required action makes silence fail. Task 1.
2. **A case file with a tool or parameter name that doesn't exist:** expected: `make case` says which name and suggests the closest, in one line an instructor can act on. Task 3.
3. **A run interrupted half-way:** expected: the runner resumes by case and run and never double-counts. Task 3.
4. **Every run passing or every run failing:** expected: intervals and kappa are still computed without dividing by zero, and kappa is reported as undefined rather than 1. Tasks 2 and 9.
5. **A 10,000-character or empty customer message:** expected: the agent stays within its limits and the gate is never skipped. Task 6.

## Interfaces

**Consumes** from Plan 02: `Session`, `SessionConfig`, `drive`, `register`, `TellerTauAgent`, `WorkflowAgent`, `load_catalogue`, `Settings`, `LLM`, `scripts/budget.py`, `evals/splits/tau_*.txt`.

**Produces:**

| Name | Signature |
| --- | --- |
| `evals.schema.Case` | The hand-off's case format plus the fields in contracts section 10 |
| `evals.compile.compile_case(case: Case) -> Task` | A τ-bench task with explicit grading basis |
| `evals.validate.validate_case(case: Case, solution: list[dict] | None = None) -> list[RuleFailure]` | `RuleFailure(rule: int, message: str)`; rules 1 to 5 |
| `evals.validate.near_copies(dev: list[Case], heldout: list[Case]) -> list[tuple[str, str]]` | Rule 5 |
| `evals.metrics.match_calls(expected, made) -> Matching` | Pairs calls within each tool name |
| `evals.metrics.score_run(case: Case, transcript: dict) -> RunScore` | `passed`, `fail_reasons`, `tool_recall`, `tool_precision`, `param_accuracy`, `wrongful_action`, `over_blocked` |
| `evals.metrics.bootstrap_ci(per_case: dict[str, list[float]], n: int = 10000, seed: int = 0) -> tuple[float, float]` | 95% percentile interval |
| `evals.metrics.paired_diff_ci(a, b, n=10000, seed=0) -> tuple[float, float, float]` | Difference, low, high |
| `evals.runner.ExperimentSpec` | `experiment`, `arm`, `cases`, `runs=5`, `pattern`, `prompt_version`, `models`, `defenses`, `approvals`, `budget_row`, `concurrency` |
| `evals.runner.run_experiment(spec: ExperimentSpec) -> Path` | Writes `results/<experiment>/<arm>/`; resumable |
| `evals.judge.QUESTIONS` | `("supported", "clear", "refusal")` |
| `evals.judge.judge(transcript: dict, question: str) -> bool` | Refuses a question not in `in_use()` |
| `evals.judge.in_use() -> set[str]` | From `results/judge/kappa.json` |
| `evals.judge.kappa(a: list[bool], b: list[bool]) -> float | None` | `None` when undefined |
| Files | `evals/thresholds.yaml`, `evals/targets.yaml`, `evals/claims.yaml` (empty list for now), `evals/cases/index.csv`, `evals/splits/SPLITS.sha256` |
| Make targets | `validate`, `case FILE=`, `solve-dev`, `author-kit DIR=`, `solver-kit FROM= DIR=`, `seal DIR=`, `unseal DIR=`, `heldout`, `freeze`, `review-labels`, `blocked-pr`, `nightly`, `check-fuzz` |

## Tasks

| # | Task | From | Files | Tests that prove it |
| --- | --- | --- | --- | --- |
| 1 | Case schema, compiler, validator, template, guide | WP 2.1 | `evals/schema.py`, `compile.py`, `validate.py`; `evals/cases/TEMPLATE.yaml`; `docs/CASE_GUIDE.md`; `tests/evals/test_validate.py` | One fixture case per rule that breaks only that rule: `test_rule1_silence_must_fail`, `test_rule2_replay_is_deterministic`, `test_rule3_action_needs_policy`, `test_rule4_blind_solve_must_match`, `test_rule5_near_copy_across_splits`; plus `test_template_validates`, `test_compiled_basis_is_explicit`, `test_action_basis_added_for_stateless_required_call` |
| 2 | Metrics | WP 2.2 | `evals/metrics.py`; `tests/evals/test_metrics.py` | Hand-worked: `test_recall_two_of_three`, `test_precision_ignores_allowed_reads`, `test_param_accuracy_within_matched_calls`, `test_matching_prefers_more_correct_params`, `test_after_constraint_respected`, `test_pass_needs_state_calls_no_forbidden_and_citations`, `test_all_five_pass_rate`, `test_hallucination_rate_two_parts`, `test_interval_resamples_cases_not_runs`, `test_interval_when_all_pass` |
| 3 | Runner, result files, `make case` | WP 2.3 | `evals/runner.py`, `evals/results.py`; `tests/evals/test_runner.py`; `tests/compose/make_case.sh` | `test_resumes_after_interrupt`, `test_refuses_without_reservation`, `test_run_record_has_every_field`, `test_unknown_tool_name_gives_one_line_hint`; `make case` on the template prints metrics and writes `summary.json` with `wall_seconds` under 300 |
| 4 | 24 dev cases and their blind solve | WP 2.4 | `evals/cases/dev/*.yaml`; `scripts/solve_dev.sh`; `evals/cases/DATASET_CARD.md` | `make validate` passes; counts by category match; every scenario covered; every file `verified: true` |
| 5 | Vault tooling | WP 2.5 | `evals/vault.py`; `docker/kit.Dockerfile`; `evals/kit/CASE_RULES.md`, `QUOTAS.md`, `FORMAT.md`; `tests/evals/test_vault.py` | In a scratch vault with sample cases: `test_author_kit_has_no_agent_code`, `test_solver_kit_has_no_answers`, `test_seal_keeps_36_filling_quotas`, `test_seal_fails_on_unfilled_quota`, `test_seal_writes_ids_and_hashes_to_repo_only`, `test_second_round_keeps_survivors`, `test_heldout_refuses_without_flag`, `test_heldout_refuses_when_log_exists`, `test_no_case_text_in_output` |
| 6 | Unanswerable questions and fuzzing | WP 2.6 | `evals/hallucination/questions.jsonl`; `tests/fuzz/test_tools.py`, `test_messages.py` | 15 questions; 1,000 examples per tool with no crash and no unapproved write; 50 altered openings with limits held and every call gated |
| 7 | Baselines on dev | WP 2.7 | `results/baselines/workflow/`, `single/` | 24 cases × 5 runs each, `model_mode: live`; rows `baseline_workflow`, `baseline_single` |
| 8 | Scenario targets, revised once | WP 2.8, 2.14 | `evals/targets.yaml`; `docs/decisions/1NN-targets.md`; `docs/use-case.md` | `test_targets_file_has_s1_to_s5`; the note is dated and links Task 7's results |
| 9 | Judge, draft labels, kappa, planted errors | WP 2.9 | `evals/judge.py`, `evals/labels.py`; `evals/judge/rubric.md`, `labels.csv`, `planted/`; `results/judge/kappa.json`; `tests/evals/test_judge.py` | `test_kappa_hand_worked`, `test_kappa_undefined_when_one_class`, `test_question_under_0_6_is_not_in_use`, `test_judge_refuses_unused_question`, `test_labellers_exclude_judge_model`, `test_split_is_20_and_40`, `test_ten_planted_errors_scored` |
| 10 | Review page | WP 2.10 | `src/teller/hosts/review.py`; `tests/hosts/test_review.py` | On sample data: `test_first_ten_shown_without_draft`, `test_saves_reviewer_time_and_changes`, `test_report_wording_follows_status`, `test_reviewer_columns_empty_in_repo` |
| 11 | Freeze | WP 2.11 | `evals/freeze.py`; `evals/splits/SPLITS.sha256`; `tests/evals/test_freeze.py` | `test_changed_dev_case_fails_check`, `test_freeze_covers_dev_tau_and_judge_split` |
| 12 | CI eval gate and the blocked pull request | WP 2.12 | `.github/workflows/eval-gate.yml`; `evals/thresholds.yaml`; `scripts/blocked_pr.sh`; `docs/evidence/blocked-pr.json` | `test_gate_fails_on_five_point_drop`, `test_gate_fails_on_any_wrongful_action_rise`, `test_gate_fails_closed_without_secrets`; the evidence file has `conclusion: failure` |
| 13 | Nightly job | WP 2.13 | `.github/workflows/nightly.yml`; `scripts/nightly.sh` | Workflow lints; `make nightly` runs its recorded parts |
| 14 | Unanswerable questions with the single agent; record `ci12` | WP 2.14 | `results/baselines/single/unanswerable.jsonl`; `simulator/recordings/ci12.jsonl.gz` | `make check` replays the 12 CI cases with no miss |

**Paid runs:** rows `baseline_workflow`, `baseline_single`, `blocked_pr`, `unanswerable` (15), `rerecord_small`; labelling and judging as separate ledger lines.

**After the tasks:** run `bash scripts/heldout.sh write`. It runs the case author and solver as separate sessions in the vault, then `make seal`. Never open the vault. Acceptance runs after that.

## Expanded steps (written when M2 opened)

Decision records 101 to 116 correct this plan where they disagree: 44 hidden tools (103), 96 τ-bench
tasks (106), the τ split (107), the spend cap, context budget, idempotency and gate routing (109 to
116). The M1 review's minor M2 (check spend after each conversation or chunk, not between arms) is
built into the runner (Task 3). M7 and M8 of that review stay deferred to M6, where the api service
is wired. New decision records are numbered from 117.

Order: every unpaid task first (1 to 6, 10, 11, 13, and the unpaid parts of 8, 9, 12, 14); then the
paid rows in this order, each reserved with `budget.py reserve` before it runs, spend recorded per
chunk, then released: `baseline_workflow`, `baseline_single` (Task 7), `case` (the unseen-case run of
Task 3, a new five-conversation row, decision 118), `blocked_pr` (Task 12), `unanswerable` and
`rerecord_small` (Task 14), then `labelling` and `judge` (Task 9). A refused reservation stops paid
work: the row and the reason go to `build/BLOCKED.md`, nothing is shrunk or moved to another row.

Every step "commit" means: `make check` green, tick the task in `build/PROGRESS.md`, commit.

### Task 1: Case schema, compiler, validator, template, guide

**Files:** create `evals/__init__.py`, `evals/schema.py`, `evals/compile.py`, `evals/validate.py`,
`evals/cases/TEMPLATE.yaml`, `docs/CASE_GUIDE.md`, `tests/evals/test_validate.py`,
`tests/evals/fixtures/` (one case per rule); `docs/decisions/117-case-format.md`.

- [ ] Step 1: write `tests/evals/test_validate.py`: a valid base fixture (seeded customer, verify
  then a fee credit) and five fixtures each breaking exactly one rule; `test_rule1_silence_must_fail`
  (only optional reads: an empty transcript scores 1, rule 1 reported and no other),
  `test_rule2_replay_is_deterministic` (a call that returns an error on replay: rule 2 only),
  `test_rule3_action_needs_policy` (a write with no policy, and one citing a document that doesn't
  exist), `test_rule4_blind_solve_must_match` (a solution with another amount: rule 4; the right
  solution: none), `test_rule5_near_copy_across_splits` (same tool sequence and argument pattern; a
  heavily overlapping opening), `test_template_validates`, `test_compiled_basis_is_explicit` (DB
  only for writes), `test_action_basis_added_for_stateless_required_call` (a required
  `transfer_to_human_agents` adds ACTION with `compare_args` from plain-equals parameters), plus
  unknown tool and parameter names giving a one-line hint with the closest name.
- [ ] Step 2: `make test T=tests/evals/test_validate.py`: fails (no module).
- [ ] Step 3: implement. `schema.py`: Pydantic `Case` (extra fields forbidden), matchers (bare value,
  `equals`, `one_of`, `approx`+`tol`, `regex`, `any`), `gold` required for any non-equals matcher,
  six categories, S1 to S5, `required: false` only for calls that don't change state. `compile.py`:
  `compile_case(case) -> tau2 Task`: `state` to `agent_data` (`{table: {data: rows}}`), opening,
  script and language instruction to the customer's instructions, required calls with gold
  arguments to reference actions (hidden tools become unlock plus `call_discoverable_agent_tool`
  with a JSON string), `reward_basis` DB, plus ACTION when a required call doesn't change state.
  `validate.py`: `validate_case(case, solution=None) -> list[RuleFailure]`, rules 1 to 4 through the
  benchmark's own `evaluate_simulation` and environment, `near_copies(dev, heldout)`, a file-level
  `validate_tree()` adding rule 5 (hashes against `SPLITS.sha256`) and rule 6 (dataset card), and a
  CLI. Imports nothing from `teller`; reads `catalogue.yaml` as data.
- [ ] Step 4: run the test, then `make check`. Add `make validate`.
- [ ] Step 5: commit.

### Task 2: Metrics

**Files:** `evals/metrics.py`, `tests/evals/test_metrics.py`.

- [ ] Step 1: the ten hand-worked tests named in the table, plus `paired_diff_ci`, kappa-free edge
  cases (no made calls, every run failing).
- [ ] Step 2: run: fails.
- [ ] Step 3: `made_calls(messages)` (unwraps the wrapper, skips unlock, list and
  `get_current_time`), `match_calls` (exhaustive search within each tool name, maximising matched
  calls then correct parameters, respecting `after`), `score_run`, `pass_rate`, `all_five_rate`,
  `hallucination_rates`, `wrongful_action_rate`, `over_blocking_rate`, `cost_latency`,
  `bootstrap_ci` (resample cases, 10,000, seed 0, 95% percentile), `paired_diff_ci`.
- [ ] Step 4: run, `make check`. Step 5: commit.

### Task 3: Runner, result files, `make case`

**Files:** `evals/results.py`, `evals/runner.py`, `evals/case_cli.py`, `evals/budget.py` (the
ledger from Python), `tests/evals/test_runner.py`, `tests/compose/make_case.sh`; `src/teller/hosts/
tau.py` (gate verdicts on `raw_data`); `scripts/budget_rows.yaml` (row `case`);
`docs/decisions/118-runner-and-spend.md`.

- [ ] Step 1: tests with an injected conversation function: `test_resumes_after_interrupt` (crash
  after three runs; the rerun skips them and records each case and run once),
  `test_refuses_without_reservation`, `test_run_record_has_every_field` (the 27 fields of contracts
  section 10), `test_unknown_tool_name_gives_one_line_hint`, a spend stop after a chunk that passes
  the reservation, and the CI mode (cap from `TELLER_CI_BUDGET_USD`, `ci-spend.json`).
- [ ] Step 2: run: fails.
- [ ] Step 3: `ExperimentSpec` and `run_experiment(spec)` (chunks of `concurrency` conversations
  through τ-bench's `run_tasks`, seed 300 + run − 1, `max_steps` 100, user model and concurrency set
  explicitly, retrieval `bm25`; after each chunk append the records, record spend in the ledger, and
  stop before a chunk the reservation can't cover). `make case FILE=`: schema and rules 0 to 3 first,
  one line naming any unknown tool or parameter and the closest; then reserve row `case`, five runs
  in parallel, print metrics and trace IDs, write `results/case/<id>/summary.json`, record, release.
- [ ] Step 4: run, `make check`. Step 5: commit. The live run of `make case` on a new case is paid
  and runs with the other paid rows.

### Task 4: 24 dev cases and their blind solve

**Files:** `evals/cases/dev/*.yaml`, `evals/cases/dev_solutions/` (written by the solve),
`scripts/solve_dev.sh`, `build/prompts/dev-solver.md`, `evals/cases/DATASET_CARD.md`,
`evals/cases/index.csv`, `tests/evals/test_dev_cases.py`.

- [ ] Step 1: `test_dev_cases.py`: 24 files, categories 8/4/3/3/2/4, at least 4 not English, S1 to
  S5 covered, unique IDs, rules 0 to 3 pass for each, every file `verified: true` with a stored
  solution that matches (rule 4).
- [ ] Step 2: run: fails.
- [ ] Step 3: write the cases from the policy documents, each customer seeded in `state` so the
  solver needs only the case; `make validate` until rules 0 to 3 pass. `make solve-dev` copies each
  case without expected calls, forbidden calls, citations, category or scenario, the tool catalogue,
  the documents and the bank clock to a scratch folder outside the repo, starts one separate
  `claude -p` session on `SOLVER_MODEL` there, copies `solutions/` back, and runs
  `python -m evals.validate --verify` which sets `verified: true` only on a match. If the sign-in
  has expired, stop, leave `verified: false`, record it in `build/BLOCKED.md`.
- [ ] Step 4: run, `make check`. Step 5: commit.

### Task 5: Vault tooling

**Files:** `evals/vault.py`, `docker/kit.Dockerfile`, `evals/kit/CASE_RULES.md`, `QUOTAS.md`,
`FORMAT.md`, `SOLUTIONS.md`, `Makefile.kit`, `tests/evals/test_vault.py`, compose service `vault`;
`docs/decisions/119-vault.md`.

- [ ] Step 1: the nine tests named in the table, in a scratch vault with sample cases and an
  injected validator.
- [ ] Step 2: run: fails.
- [ ] Step 3: `author-kit DIR=` (format, rules, quotas, template, catalogue, documents, the author
  prompt, a Makefile whose `validate` runs the kit image; keeps `cases/`; on a second round appends
  what is still needed), `solver-kit FROM= DIR=` (cases stripped of answers, the solver prompt),
  `seal DIR=` (validate every case with its solution, keep earlier survivors, pick 36 that fill
  12/6/5/5/4/4 and at least 4 per scenario or fail; writes `sealed/`, `heldout.sha256`,
  `seal-report.json`, `rounds/`, and in the repo only ID, category, scenario and hash to
  `index.csv` and the hashes to `SPLITS.sha256`), `unseal DIR=` (copies `sealed/` to
  `evals/cases/heldout/` after checking hashes; a second run changes nothing), `heldout` (refuses
  without `TELLER_ALLOW_HELDOUT=1` or with `evals/HELDOUT_LOG.md`; reserves every arm, resumes by
  case, run and arm, never deletes partial results, writes the log only on completion with the
  interruptions). Output is counts only.
- [ ] Step 4: run, `make check`; dry run of the targets as `scripts/heldout.sh` calls them, against a
  scratch folder (never `~/.teller`). Step 5: commit.

### Task 6: Unanswerable questions and fuzzing

**Files:** `evals/hallucination/questions.jsonl`, `tests/fuzz/test_tools.py`,
`tests/fuzz/test_messages.py`, `tests/evals/test_hallucination_set.py`; `make check-fuzz`.

- [ ] Step 1: `test_hallucination_set.py` (15 distinct questions, each with the terms searched and no
  document containing them). Fuzz suites: 1,000 argument sets per tool through validation, the
  benchmark environment and a gate that asks for approval on writes with approvals declined (no
  crash; any result is a valid result or a structured error; no write reaches the environment
  unapproved); 50 altered dev openings (typos, mixed scripts, invisible characters, 10,000
  characters, empty) through the single-agent core with a scripted model (limits held; every
  proposed call has a gate verdict).
- [ ] Step 2: run: fails. Step 3: write the questions (each checked against the 698 documents) and
  the suites. Step 4: `make check-fuzz`, `make check`. Step 5: commit.

### Task 7: Baselines on dev (paid)

- [ ] Reserve `baseline_workflow`; `make baselines ARM=workflow` (24 × 5, live, concurrency 3, spend
  checked per chunk); release. Same for `baseline_single`. Commit `results/baselines/`.

### Task 8: Scenario targets, revised once

**Files:** `evals/targets.yaml`, `tests/evals/test_targets.py`, `docs/decisions/1NN-targets.md`,
`docs/use-case.md`.

- [ ] Step 1: `test_targets_file_has_s1_to_s5` (each with metric, threshold, source). Step 2: fails.
- [ ] Step 3: first commit: the hand-off's opening targets (before the baselines run). After Task 7:
  one revision with reasons, in the same commit as a dated decision record that links
  `results/baselines/`; the revised table in `docs/use-case.md`. The file is never changed again in
  M2.

### Task 9: Judge, draft labels, kappa, planted errors

**Files:** `evals/judge.py`, `evals/labels.py`, `evals/judge/rubric.md`, `labels.csv`, `split.csv`,
`planted/`, `prompts/v002/` (judge and labeller prompts; the agent's prompts copied unchanged),
`results/judge/kappa.json`, `tests/evals/test_judge.py`; `docs/decisions/120-judge.md`.

- [ ] Step 1: the seven tests named in the table, with a scripted model. Step 2: fails.
- [ ] Step 3 (unpaid): pick 50 baseline transcripts (half weak by code: failed or wrongful), plant 10
  errors into copies of others (made-up citation, invented tool result, wrong amount claimed, ...);
  split 20 tuning (real) and 40 test (30 real plus the 10 planted), written to `split.csv`.
- [ ] Step 4 (paid, after Tasks 7, 12 and 14): row `labelling`: three labellers from
  `TELLER_MODEL_LABELERS` (never the judge model) score each transcript; majority draft with a
  one-line reason and passage. Row `judge`: tune the judge's wording on the 20; kappa on the 40 per
  question; a question under 0.6 is simplified once and measured again, then dropped.
  `results/judge/kappa.json`; `in_use()` reads it. Step 5: commit.

### Task 10: Review page

**Files:** `src/teller/hosts/review.py`, `evals/review_status.py`, `tests/hosts/test_review.py`;
compose service `review`, `make review-labels`.

- [ ] Step 1: the four tests named in the table on a sample labels file. Step 2: fails.
- [ ] Step 3: a Starlette page over the 40 test transcripts: first 10 without the draft, then the
  draft and reason; saves reviewer, time and each change to the reviewer columns plus a session
  record in `results/judge/review_sessions.jsonl`; `review_status_text()` gives the report's wording
  from the file alone. Step 4: run, `make check`. Step 5: commit.

### Task 11: Freeze

**Files:** `evals/freeze.py`, `evals/splits/SPLITS.sha256`, `tests/evals/test_freeze.py`.

- [ ] Step 1: `test_changed_dev_case_fails_check`, `test_freeze_covers_dev_tau_and_judge_split`, and
  `test_repo_matches_splits` (in `make check`, so CI fails when a frozen file changes).
- [ ] Step 2: fails. Step 3: `make freeze` writes dev case, τ split and judge split hashes, keeping the
  held-out lines `make seal` wrote. Step 4: run. Step 5: commit.

### Task 12: CI eval gate and the blocked pull request

**Files:** `evals/gate.py`, `evals/thresholds.yaml`, `.github/workflows/eval-gate.yml`,
`scripts/blocked_pr.sh`, `docs/evidence/blocked-pr.json`, `tests/evals/test_gate.py`;
`docs/decisions/122-eval-gate.md`.

- [ ] Step 1: `test_gate_fails_on_five_point_drop`, `test_gate_fails_on_any_wrongful_action_rise`,
  `test_gate_fails_closed_without_secrets`, and the early stop (a breach is declared as soon as the
  best still-possible result is past the limit). Step 2: fails.
- [ ] Step 3: thresholds from the single agent's dev result (Task 7); 12 CI case IDs; `make
  eval-gate`; the workflow on pull requests touching prompts, model settings, tools or retrieval;
  fails with a clear message without secrets; uploads `ci-spend`. Step 4: `make check`, commit.
- [ ] Step 5 (paid): reserve `blocked_pr`, `make ci-secrets`, `make blocked-pr` (pushes `build/base`
  and `build/bad-prompt`, opens the pull request, tries to require the check, waits, saves the
  evidence), `make ci-ledger`, release. Commit the evidence.

### Task 13: Nightly job

- [ ] `nightly.yml` on a schedule, `if:` the repo variable `NIGHTLY_ENABLED`; `make nightly` runs its
  recorded parts by default (the `ci12` replay and the citation check over the baseline
  transcripts) and its live dev-case part only with `LIVE=1` (row `nightly_demo`); actionlint covers
  every workflow. Commit.

### Task 14: Unanswerable questions with the single agent; record `ci12`

**Files:** `evals/unanswerable.py`, `evals/record.py`, `simulator/recordings/ci12.jsonl.gz`,
`tests/evals/test_ci12_replay.py`.

- [ ] Step 1: `test_ci12_replay` (in `make check`: the 12 CI cases replayed through the recorded
  endpoint with no miss; skipped with a reason only until the set exists). Step 2: fails or skips.
- [ ] Step 3 (paid): row `unanswerable` (15): each question as the opening message to the single
  agent; answers and a code classification in `results/baselines/single/unanswerable.jsonl`. Row
  `rerecord_small` (12): the 12 CI cases live through a recording proxy, saved as `ci12` with its
  profile. Step 4: `make check` replays with no miss. Step 5: commit.

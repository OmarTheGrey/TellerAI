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

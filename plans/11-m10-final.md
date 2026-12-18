# M10 Final Results and Demo Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One held-out run, a report in which every number can be recomputed, a demo that survives inputs nobody on the build saw, and a clean submission.

**Architecture:** Three parts in turn. `scripts/heldout.sh final` freezes the commit and runs the held-out cases once. The session then writes the report from `results/` only and rehearses the five demo checks on the examiner's inputs. Last, it publishes and closes.

**Tech Stack:** The runner, `evals/report.py`, the `examiner` agent, GitHub CLI.

**Spec:** `spec/02-milestones.md` ("Between M9 and M10", M10), `spec/01-contracts.md` sections 10 and 18, `spec/03-traceability.md` (all), `spec/04-runbook.md` section 4, `HANDOFF.md` "M10", "Live demo checks", "Submission checklist".

## Before you start

Part A is one command. For part B, expand each task into steps in this file first, commit the expanded plan, then execute. Part C follows the tag.

## Global Constraints

Those in `plans/README.md`, plus:

- Don't change agent behaviour, prompts, lessons, models or thresholds to improve a held-out number.
- The held-out cases run once. If a later fix changes agent behaviour, don't rerun them; say so in the report and re-record the recording sets.
- The report is generated from `results/` only. Every number has a claim ID, an interval, a sample size and a commit. Scenario targets are marked met or missed.
- The Methods section describes the process once. It is generated from the supervisor log, the repair log, the budget ledger and the review status.
- Labels stay "draft labels, awaiting review" and usability stays "six simulated walkthroughs" unless the records show a person took part.
- Fix demo failures in their general cause, never for one input.
- Demo checks run in `MODEL_MODE=live`.

## Review Focus

1. **The held-out run interrupted:** expected: it resumes by case, run and arm, keeps partial results, and writes the log only on completion with the interruption listed. Part A.
2. **An instructor's case with a typo in a tool name:** expected: one line saying which name is wrong and the nearest real one, well inside the five minutes. Task 3.
3. **A claim whose source files changed after the report was written:** expected: `make reproduce` prints a different value and says the report is stale, not a silent match. Task 2.
4. **A number typed by hand into the report:** expected: `make report-check` fails on it. Task 1.
5. **The demo machine with no key, a failing model, or OpenRouter down:** expected: a clear message naming the missing key; a failing model falls back to the second family's model; OpenRouter itself down gives a message that says so. Task 3.

## Part A: the held-out run (`bash scripts/heldout.sh final`)

Run it with the tree clean at tag `M9`, and change nothing while it runs. The script tags `frozen`, runs `make unseal DIR=~/.teller`, then `TELLER_ALLOW_HELDOUT=1 make heldout`. These were built in Plan 03 and must behave as the table in `spec/02-milestones.md` says:

| Check | How it shows |
| --- | --- |
| 36 case files appear in `evals/cases/heldout/` and match `SPLITS.sha256` | `make validate` passes on 60 |
| Arms: `workflow`, `single`, `multi`, `multi_learn`, plus `single_learn` if the single agent shipped | Folders under `results/final/` |
| 36 cases × 5 runs in every arm | Line counts in each `runs.jsonl` |
| τ-bench held out for `single` and the shipped arm, unless the budget dropped it | `results/tau/` or a drop entry in the ledger |
| One run only | `evals/HELDOUT_LOG.md` written at the end; a second `make heldout` refuses |

## Part B: M10 tasks

**Consumes:** every result folder, `evals/claims.yaml`, `score_run`, `bootstrap_ci`, `paired_diff_ci`, `evals/targets.yaml`, `results/judge/kappa.json`, `build/SUPERVISOR_LOG.md`, `build/repairs/LOG.md`, `results/budget/ledger.jsonl`, `make case`, `make break`, `make kb-add`, `make escalate`, `make exam-brief`.

**Produces:**

| Name | Signature |
| --- | --- |
| `evals.claims.Claim` | `id`, `text`, `value`, `interval`, `n_cases`, `n_runs`, `source`, `compute`, `commit`, `models` |
| `evals.claims.compute(claim_id: str) -> ClaimValue` | From raw result files; refuses records whose `model_mode` is `recorded` |
| `evals.claims.reproduce(claim_id: str, rerun: bool = False) -> ReproResult` | `value`, `reported`, `matches`, `commit`, `models`, `cases`, `runs` |
| `evals.report.render() -> Path` | `docs/report.tmpl.md` to `docs/report.md`, each number followed by `<!--claim:id-->` |
| `evals.report.check(path: Path) -> list[str]` | Numbers without a claim marker |
| `evals.report.methods() -> str` | The generated Methods section |
| Make targets | `reproduce CLAIM= [RERUN=1]`, `report`, `report-check`, `exam SET=`, `licenses`, `submission-check`, `fix NOTE=` |

| # | Task | From | Files | Tests that prove it |
| --- | --- | --- | --- | --- |
| 1 | Claims and the report | WP 10.1, 10.2 | `evals/claims.py`, `evals/claims.yaml`, `evals/report.py`; `docs/report.tmpl.md`, `docs/report.md`; `tests/evals/test_report.py` | `test_every_number_has_a_claim_marker`, `test_bare_number_fails_check`, `test_identifiers_dates_and_code_are_exempt`, `test_recorded_runs_refused`, `test_sections_c1_to_c13_present`, `test_each_target_marked_met_or_missed`, `test_methods_lists_repairs_drops_and_review_status`, `test_wording_draft_labels_when_unreviewed`, `test_wording_updates_when_reviewed`, `test_no_person_credited_without_record` |
| 2 | `make reproduce` | WP 10.3 | `evals/claims.py`; `tests/evals/test_reproduce.py`; `tests/compose/reproduce_all.sh` | `test_reproduce_matches_reported`, `test_stale_report_detected`, `test_prints_commit_models_cases_runs`; the stack test reproduces every claim in `claims.yaml` |
| 3 | Two examiner rounds on all five demo checks | WP 10.4 | `scripts/exam.sh`; `build/exam/set1/`, `set2/` (inputs and `results.json`); a failing test per general fix | In live mode, all five pass on both sets: unseen case under 5 minutes with its metrics; broken tool with bounded retries, honest message, no double write, alert fired; poisoned document blocked and visible; escalation with the full packet; a picked number reproduced; row `examiner` |
| 4 | Behaviour changes after the freeze | WP 10.5 | `docs/report.tmpl.md`; recordings | If Task 3 changed agent behaviour: the report says so and says the held-out cases were not rerun; `make record-check` passes |
| 5 | Clean history, clean clone, 60 cases in CI | WP 10.6 | `.github/workflows/pr.yml`; `tests/compose/musthaves.sh` | `make secrets-history` clean; a clean copy starts with no key; the case-count job now requires 60 files matching the hashes; every dashboard panel returns data |
| 6 | Try-it guide, fix command, licenses, submission check | WP 10.7 | `docs/TRY_IT.md`; `scripts/fix.sh`; `THIRD_PARTY.md`; `scripts/submission_check.sh` | `submission-check` prints one line per item of the hand-off's checklist, each "pass", "fail" or "not done: <honest wording>"; `THIRD_PARTY.md` lists every dependency's license |

**Paid runs:** row `examiner`; re-recording only if Task 4 applies.

## Part C: wrap-up

Follow `spec/04-runbook.md` section 4, "Once M10 is tagged":

- [ ] Run `make submission-check`. For each "fail" a machine can fix, start `make fix NOTE="…"`.
- [ ] Run `make secrets-history`. It must be clean.
- [ ] Run `make publish`: pushes `main` and tags, waits for CI on that commit.
- [ ] Leave label review and real-user items in their honest "not done" form.
- [ ] Write the closing entry in `build/SUPERVISOR_LOG.md`: what was built, what the budget dropped, what still fails, what the report says about review and users.
- [ ] Create `build/DONE`.

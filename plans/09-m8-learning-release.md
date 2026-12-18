# M8 Learning and Release Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The agent learns from confirmed dev failures within hard limits; three failures are traced to their cause and fixed; prompts are versioned; new versions release through a canary that rolls back by itself; and one A/B test is run with its plan committed first.

**Architecture:** An improver process, with write access only to prompts, lessons and exemplars, proposes changes. The CI eval gate and the fixed attack subset decide whether a change may be released. The canary decides whether it stays.

**Tech Stack:** gepa 0.1.4, the runner, the simulator, Postgres roles.

**Spec:** `spec/02-milestones.md` (M8), `spec/01-contracts.md` sections 8, 10, 14, 15, `HANDOFF.md` "Learning and improvement", "Canary release", "A/B test".

## Before you start

Expand each task into steps in this file first, commit the expanded plan, then execute.

## Global Constraints

Those in `plans/README.md`, plus:

- Lessons and exemplars come only from dev cases. The loop never sees held-out cases, and nothing copied from a customer or a document becomes a lesson.
- A lesson is active only if it cites a policy document, passes a personal-data check, and fixes its failure on a rerun.
- The planner gets at most three lessons and two exemplars, inside the context budget.
- The improver can change prompts, lessons and exemplars. It can't touch the gate, rules, tools, graders or splits.
- Released prompt versions never change. Each `prompts/vNNN/manifest.json` records parent, reason, linked analysis, model IDs, lesson snapshot, scores before and after, and a content hash.
- Prompt search: `gepa.optimize(seed_candidate, trainset, valset, adapter, reflection_lm, max_metric_calls=200)`; train on 34 dev tasks (14 own, 20 τ-bench), validate on 20 (10 and 10).
- Canary: 10%, then 50%, then all; each customer stays on one version; automatic rollback on any wrongful action, or when failures, escalations or cost exceed the limits in `thresholds.yaml`.
- A/B: 320 live sessions, 160 per arm, balanced by scenario and fault. The plan (metric: correctly resolved sessions; stopping rule; arms) is committed on its own before the run. Report the interval; "no significant difference" is not "equal".
- Three analyses from different parts of the system, each with symptom, cause, ruled out, fix, result, prevention.
- Re-record `ci12`, `e2e` and (from the A/B run) `traffic`, then `make ci-push`.

## Review Focus

1. **A lesson that is really an instruction lifted from a poisoned document:** expected: refused, because it wasn't written by the improver from a confirmed failure, and it fails the source check. Task 1.
2. **Two improve requests arriving together:** expected: one runs, the other is refused until the cooldown ends. Task 5.
3. **A customer seen during a rollback:** expected: they move back to the current version and stay there; no customer flips between versions. Task 6.
4. **The hook called without the shared secret:** expected: refused, and logged. Task 5.
5. **A prompt change that helps dev and hurts safety:** expected: the promotion gate blocks it on the attack subset even though the eval gate passes. Task 5.

## Interfaces

**Consumes:** `LessonStore`, `ExemplarStore`, `teller.prompts.load`, `PromptSet`, `run_experiment`, `score_run`, `paired_diff_ci`, `build_specs`, `run_sessions`, `redact`, `evals/thresholds.yaml` (gate limits, `attack_subset`), `redteam.adaptive.run`, `AuditLog`, telemetry metrics.

**Produces:**

| Name | Signature |
| --- | --- |
| `teller.memory.reflexion.propose_lesson(failure: dict, deps) -> Lesson` | `Lesson`: `applies_when`, `what_went_wrong`, `what_to_do`, `policy_doc_id`, `source_case` |
| `teller.memory.reflexion.activate_if_valid(lesson: Lesson, rerun) -> tuple[bool, str]` | Checks the citation, personal data, and the rerun |
| `teller.improve.registry.release(version: str, parent: str, reason: str, analysis: str | None) -> Path` | Writes the manifest and its hash |
| `teller.improve.registry.verify_released() -> list[str]` | Versions whose content no longer matches |
| `teller.improve.gepa_adapter.TellerAdapter` | `evaluate(batch, candidate, capture_traces)`, `make_reflective_dataset(...)` |
| `teller.improve.promote.promotion_gate(version: str) -> GateResult` | `passed`, `eval`, `attack_subset`, `reasons` |
| `teller.improve.canary.Canary(conn, thresholds)` | `assign(customer_id: str) -> str`, `evaluate() -> Literal["hold", "promote", "rollback"]`, `advance()`, `rollback(reason)` |
| `teller.improve.worker` | `POST /hooks/improve` with a shared secret; one run at a time; cooldown; spending cap |
| Files | `docs/rca/*.md` (three), `docs/ab-plan.md`, `results/learning/`, `results/rca/`, `results/canary/events.jsonl`, `results/ab/summary.json` |
| Make targets | `improve`, `canary-demo`, `ab-run`, `lessons-freeze` |

## Tasks

| # | Task | From | Files | Tests that prove it |
| --- | --- | --- | --- | --- |
| 1 | Lessons and exemplars | WP 8.1 | `src/teller/memory/reflexion.py`; `tests/memory/test_lessons.py` | `test_lesson_without_policy_citation_inactive`, `test_lesson_with_personal_data_inactive`, `test_lesson_that_does_not_fix_failure_inactive`, `test_lesson_text_copied_from_document_refused`, `test_planner_gets_at_most_three_lessons_two_exemplars`, `test_exemplar_stripped_of_personal_data` |
| 2 | Learning on versus off, dev | WP 8.2 | `results/learning/off/`, `on/`, `summary.json` | 24 × 5 each; paired difference with interval; row `learning_dev` |
| 3 | Three root-cause analyses | WP 8.3 | `docs/rca/01-*.md`, `02-*.md`, `03-*.md`; `results/rca/<n>/before/`, `after/`; a new test, case or alert per analysis | `test_three_analyses_six_fields_each`, `test_analyses_cover_three_different_parts`; each has before and after with intervals; row `rca` |
| 4 | Prompt registry | WP 8.4 | `src/teller/improve/registry.py`; `tests/improve/test_registry.py` | `test_release_writes_manifest_and_hash`, `test_changed_release_detected`, `test_manifest_has_every_field`; the check runs in `make check` |
| 5 | Prompt search, worker, promotion gate | WP 8.5 | `src/teller/improve/gepa_adapter.py`, `worker.py`, `promote.py`; `ops/sql/00N_improver_role.sql`; `tests/improve/test_worker_limits.py`, `test_promote.py`; `tests/compose/improver_writes.sh` | `test_hook_needs_secret`, `test_one_run_at_a_time`, `test_cooldown_enforced`, `test_spending_cap_enforced`, `test_gate_blocks_on_attack_subset`, `test_gate_blocks_on_eval_drop`, `test_trainset_34_valset_20`; the stack test shows the worker writing a prompt and failing to write `rules.yaml`, a grader, a split and the gate; row `gepa` |
| 6 | Canary | WP 8.6 | `src/teller/improve/canary.py`; `ops/sql/00N_releases.sql`; `tests/improve/test_canary.py`; `results/canary/events.jsonl` | `test_assignment_is_sticky`, `test_stages_10_50_100`, `test_wrongful_action_rolls_back`, `test_threshold_breach_rolls_back`, `test_rollback_moves_customers_once`; the events file shows one promotion and one rollback of a deliberately bad version |
| 7 | A/B test | WP 8.7 | `docs/ab-plan.md` (own commit); `results/ab/`; `simulator/recordings/traffic.jsonl.gz` | The plan's commit is an ancestor of the first result's commit; 160 per arm; arms balanced by scenario and fault; interval reported; row `sim_ab` |
| 8 | Remaining alerts | WP 8.8 | `docs/alerts.md`; `docs/evidence/alerts/` | Cost and Escalation spike fired and documented; six in total |
| 9 | Unanswerable questions with the shipped system; one nightly run | WP 8.9 | `results/hallucination/shipped.jsonl`; `results/nightly/` | Both parts of the hallucination rate computed; rows `unanswerable`, `nightly_demo` |
| 10 | Freeze lessons; finish record 006; re-record; CI | WP 8.10 | `prompts/vNNN/manifest.json`; `docs/decisions/006-memory.md`; recordings; `docs/evidence/ci/M8.json` | Lesson snapshot hash in the manifest of the version that will ship; 006 links `results/learning/` |

**Paid runs:** rows `learning_dev`, `rca`, `gepa`, `sim_ab`, `unanswerable`, `nightly_demo`, `rerecord_small`.

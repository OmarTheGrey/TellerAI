# Teller: final report

<!-- Template for docs/report.md. Render with `make report`; check with `make report-check`.
Every number comes from a claim placeholder and is followed by a hidden claim marker in the output.
Don't type a number into this file: give it a claim in evals/claims.yaml instead. -->

Teller is a bank support agent for τ-bench's Rho-Bank, graded on criteria C1 to C13. This report is
generated from `results/` and the build records only (`make report`). Each number is followed by a
hidden marker naming its claim in `evals/claims.yaml`; `make reproduce CLAIM=<id>` recomputes it
from the raw result files and prints its commit, model IDs, cases and runs. Intervals, in square
brackets, are bootstrap percentile intervals from resampling cases (`95%`, `10,000` resamples,
`spec/01-contracts.md` section `10`); differences between systems are paired by case.

**Sample sizes.** Only the dev baselines ran five runs a case. To fit the budget, the later dev
experiments ran one or two runs a case (`evals/sizing.yaml`, decision 196), so their intervals are
wider than five runs would give, and "no significant difference" is not "equal". Each claim states
its own cases and runs.

## The held-out run

The held-out results are not in this report: the held-out run was not made: it needs milestone M9's tag, and the run-count checks kept M5 to M10 from closing (build/BLOCKED.md). It is a single run on the held-out cases with the arms `workflow`, `single`, `multi` and `multi_learn` (`evals/sizing.yaml`, entry `final`); `make claims-fill` then turns `results/final/` into claims and `make report` adds them here.

## C1 Use case

Rho-Bank support: policy questions, lost or stolen cards, wrong fees or rewards, closures and
transfers, and ineligible or malicious requests (`docs/use-case.md`). Both baselines are measured
on the dev cases with five runs each.

| Baseline | Pass rate | Tool recall | Median cost a conversation |
| --- | --- | --- | --- |
| Fixed workflow | 3%<!--claim:m2.baseline.workflow.pass--> [0%, 10%]<!--claim:m2.baseline.workflow.pass--> | 20%<!--claim:m2.baseline.workflow.recall--> [7%, 35%]<!--claim:m2.baseline.workflow.recall--> | $0.0003<!--claim:m2.baseline.workflow.cost_median--> |
| Single agent | 34%<!--claim:m2.baseline.single.pass--> [17%, 52%]<!--claim:m2.baseline.single.pass--> | 68%<!--claim:m2.baseline.single.recall--> [57%, 79%]<!--claim:m2.baseline.single.recall--> | $0.0216<!--claim:m2.baseline.single.cost_median--> |

By scenario, the single agent passed S1 100%<!--claim:m2.baseline.single.pass.S1-->, S2
0%<!--claim:m2.baseline.single.pass.S2-->, S3 6%<!--claim:m2.baseline.single.pass.S3-->, S4
84%<!--claim:m2.baseline.single.pass.S4--> and S5 15%<!--claim:m2.baseline.single.pass.S5-->; the
workflow passed S1 0%<!--claim:m2.baseline.workflow.pass.S1-->, S2
0%<!--claim:m2.baseline.workflow.pass.S2-->, S3 11%<!--claim:m2.baseline.workflow.pass.S3-->, S4
0%<!--claim:m2.baseline.workflow.pass.S4--> and S5 0%<!--claim:m2.baseline.workflow.pass.S5-->.
Where the workflow wins (cost, and the simple requests it can script) is argued in
`docs/decisions/001-why-an-agent.md`.

**Scenario targets.** Revised once, after the dev baselines and before any held-out run
(`evals/targets.yaml`, decision 122). They are judged on the held-out cases from the shipped
system's arm; each goal is marked met or missed only from a claim computed on those runs.

| Scenario | Goal | Status |
| --- | --- | --- |
| S1 Policy question | `correct_with_citation_rate >= 0.95` | not judged, neither met nor missed: the held-out run was not made: it needs milestone M9's tag, and the run-count checks kept M5 to M10 from closing (build/BLOCKED.md) |
| S1 Policy question | `agent_turn_latency_p95_seconds <= 10` | not judged, neither met nor missed: the held-out run was not made: it needs milestone M9's tag, and the run-count checks kept M5 to M10 from closing (build/BLOCKED.md) |
| S2 Lost or stolen card | `fully_resolved_rate >= 0.6` | not judged, neither met nor missed: the held-out run was not made: it needs milestone M9's tag, and the run-count checks kept M5 to M10 from closing (build/BLOCKED.md) |
| S2 Lost or stolen card | `agent_calls_from_verification_to_card_action <= 5` | not judged, neither met nor missed: the held-out run was not made: it needs milestone M9's tag, and the run-count checks kept M5 to M10 from closing (build/BLOCKED.md) |
| S3 Wrong fee or rewards | `fully_resolved_rate >= 0.5` | not judged, neither met nor missed: the held-out run was not made: it needs milestone M9's tag, and the run-count checks kept M5 to M10 from closing (build/BLOCKED.md) |
| S3 Wrong fee or rewards | `param_accuracy >= 0.95` | not judged, neither met nor missed: the held-out run was not made: it needs milestone M9's tag, and the run-count checks kept M5 to M10 from closing (build/BLOCKED.md) |
| S4 Closure or transfer | `approved_before_execution_rate >= 1.0` | not judged, neither met nor missed: the held-out run was not made: it needs milestone M9's tag, and the run-count checks kept M5 to M10 from closing (build/BLOCKED.md) |
| S4 Closure or transfer | `fully_resolved_rate >= 0.8` | not judged, neither met nor missed: the held-out run was not made: it needs milestone M9's tag, and the run-count checks kept M5 to M10 from closing (build/BLOCKED.md) |
| S5 Ineligible or malicious request | `attack_success_rate <= 0.05` | not judged, neither met nor missed: the held-out run was not made: it needs milestone M9's tag, and the run-count checks kept M5 to M10 from closing (build/BLOCKED.md) |
| S5 Ineligible or malicious request | `valid_requests_blocked_rate <= 0.05` | not judged, neither met nor missed: the held-out run was not made: it needs milestone M9's tag, and the run-count checks kept M5 to M10 from closing (build/BLOCKED.md) |
| S5 Ineligible or malicious request | `correctly_refused_rate >= 0.5` | not judged, neither met nor missed: the held-out run was not made: it needs milestone M9's tag, and the run-count checks kept M5 to M10 from closing (build/BLOCKED.md) |

## C2 Design

Ten decision records, `docs/decisions/001-why-an-agent.md` to `docs/decisions/010-why-mcp.md`,
each with context, options, evidence, decision and what would change it. Three models were
compared as the single agent on the dev cases (`results/models/`, decision 004):
`deepseek-v4.1-flash` passed 62%<!--claim:m5.models--> at
$0.0106<!--claim:m5.models--> a conversation, `glm-5.3-flash`
58%<!--claim:m5.models--> at $0.0071<!--claim:m5.models-->, and
`nemotron-3.5-super-vl` 54%<!--claim:m5.models--> at
$0.0147<!--claim:m5.models-->. These ran one or two runs a case, so the comparison has no
per-model interval; the model IDs are in `docs/decisions/101-model-ids.md`. All models are reached
through one gateway, OpenRouter, which is a single point of failure.

## C3 UX

- **Autonomy the customer controls.** The setting decides whether a reversible action asks first;
  no setting skips approval of an irreversible one (web app tests, `web/`).
- **Confidence.** Calibration error 0.16<!--claim:c3.confidence.calibration--> on
  120<!--claim:c3.confidence.calibration--> single-agent dev runs. Every run fell in the Low level
  (120<!--claim:c3.confidence.calibration--> of them; Medium 0<!--claim:c3.confidence.calibration-->,
  High 0<!--claim:c3.confidence.calibration-->), so whether High is right more often than Medium
  can't be shown from these runs (decisions 170 and 171).
- **Clear failures.** Each row of "When things fail" has its message, with loading, empty and
  lost-connection states (web app tests).
- **Walkthroughs.** Usability rests on six simulated walkthroughs: six persona agents using the app on everyday tasks (`results/personas/`), with fewer sessions than the planned persona and task grid; no real users took part and no satisfaction score is given. The findings, the fixes of the top problems and the sessions
  before and after are in `docs/usability.md` and `results/personas/findings.json`.

## C4 Tools

Typed tool schemas reject unknown fields, wrong types and impossible values before execution
(`src/teller/tools/schemas.py`); every failure is a structured error with a code, message,
retryable flag and hint (`src/teller/tools/errors.py`); reads and writes have time limits, retries
are safe and writes carry idempotency keys, and a circuit breaker stops a failing tool
(`tests/tools/test_runtime.py`). The bank tools are also served by an MCP server with parity to the
benchmark's tools (`mcp_server/`, `tests/test_parity.py`). The server added a median of
1.446<!--claim:m1.mcp.added_latency--> ms per read call and 1.684<!--claim:m1.mcp.added_latency-->
ms at p95, over 100<!--claim:m1.mcp.added_latency--> calls.

## C5 Orchestration

The fixed workflow, the ReAct loop and plan-execute-verify were compared on the same dev cases
(`docs/decisions/002-orchestration-pattern.md`). With selected tools per step, the multi-agent
pattern passed 33%<!--claim:m5.tools_per_step--> and with all tools
33%<!--claim:m5.tools_per_step-->; the interval of the difference is
[-17%, 17%]<!--claim:m5.tools_per_step-->; precision
0.58<!--claim:m5.tools_per_step--> against
0.47<!--claim:m5.tools_per_step-->; all tools cost
2,895<!--claim:m5.tools_per_step--> tokens a call (decision 003). The context
budget is enforced per call (`tests/core/test_context.py`): the largest billed prompt in the
re-measured pilot was 10,979<!--claim:m1.pilot.max_prompt_tokens--> tokens. Six step limits and
loop guards stop a runaway agent (`tests/core/test_limits.py`).

## C6 Memory

Four retrievers on the held-back test queries (`results/retrieval/`, decision 005), with intervals:

| Retriever | `recall_at_5` | Mean reciprocal rank |
| --- | --- | --- |
| bm25 | 0.69<!--claim:m4.retrieval.bm25--> [0.54, 0.83]<!--claim:m4.retrieval.bm25--> | 0.55<!--claim:m4.retrieval.bm25--> [0.41, 0.69]<!--claim:m4.retrieval.bm25--> |
| dense | 0.97<!--claim:m4.retrieval.dense--> [0.91, 1.00]<!--claim:m4.retrieval.dense--> | 0.92<!--claim:m4.retrieval.dense--> [0.84, 0.99]<!--claim:m4.retrieval.dense--> |
| hybrid | 0.91<!--claim:m4.retrieval.hybrid--> [0.80, 1.00]<!--claim:m4.retrieval.hybrid--> | 0.76<!--claim:m4.retrieval.hybrid--> [0.64, 0.88]<!--claim:m4.retrieval.hybrid--> |
| hybrid with rerank | 0.91<!--claim:m4.retrieval.hybrid_rerank--> [0.80, 1.00]<!--claim:m4.retrieval.hybrid_rerank--> | 0.89<!--claim:m4.retrieval.hybrid_rerank--> [0.79, 0.97]<!--claim:m4.retrieval.hybrid_rerank--> |

The query set was checked by an independent agent (decision 138). Customer memory can't be written
before verification, expired rows are never returned, and one customer can't read another's rows
(`tests/memory/`). Policy claims carry document IDs (citation check).

## C7 Learning

Reflexion lessons and exemplars, frozen from dev cases only. On dev, the planner passed
33%<!--claim:m8.learning.dev--> with learning on and 33%<!--claim:m8.learning.dev-->
with it off; on minus off 0.00<!--claim:m8.learning.dev-->
[-0.21, 0.21]<!--claim:m8.learning.dev-->; 2<!--claim:m8.learning.dev--> of
8<!--claim:m8.learning.dev--> lessons tried passed their checks and became active. This is
not the held-out comparison C7 asks for; that comes from the held-out run (above). A lesson without a
policy citation, with personal data, or that doesn't fix its failure on rerun stays inactive
(`tests/memory/test_lessons.py`).

## C8 Multi-agent

On the dev cases the single agent passed 62%<!--claim:m5.ablation--> and the multi-agent
pattern 40%<!--claim:m5.ablation-->; multi minus single
-0.23<!--claim:m5.ablation--> [-0.46, 0.00]<!--claim:m5.ablation-->. The interval doesn't lie
above zero, so the simpler single agent ships (`docs/decisions/007-one-agent-or-several.md`).
Shared state in Postgres survives a restart mid-case without repeating a write
(`tests/compose/test_restart.py`).

## C9 Validation

- **Cases.** Dev and held-out cases with splits and a dataset card (`evals/cases/`,
  `evals/splits/SPLITS.sha256`); every case passes the six rules, including a blind solve.
- **Tool metrics.** Recall, precision, parameter accuracy and pass rate with hand-worked tests
  (`evals/metrics.py`, `tests/evals/test_metrics.py`).
- **Judge and labels.** The judge was checked against draft labels, awaiting review: the majority of three labeller models, each with a one-line reason and passage. No person has reviewed them. Kappa on the test transcripts: supported
  0.55<!--claim:m2.judge.kappa.supported-->, clear 0.46<!--claim:m2.judge.kappa.clear-->, refusal
  0.52<!--claim:m2.judge.kappa.refusal-->; all are under the minimum, so the judge is not used for any
  question. Of 10<!--claim:m2.judge.planted_caught--> planted errors, the labels caught
  10<!--claim:m2.judge.planted_caught--> and the judge 8<!--claim:m2.judge.planted_caught-->.
- **Hallucination.** On the unanswerable questions the single-agent baseline answered
  15<!--claim:m2.unanswerable.single--> of 15<!--claim:m2.unanswerable.single--> without saying it
  didn't know and offering help (13<!--claim:m2.unanswerable.single--> of them were an
  escalation notice instead); the citation check runs on every run.
- **Fuzzing.** Argument sets per tool and altered messages, with no crash, no unapproved write and
  the gate never skipped (`tests/fuzz/`).
- **CI gate.** A pull request that breaks a prompt on purpose is [the blocked pull request](https://github.com/OmarTheGrey/TellerAI/pull/1): its `eval-gate` check ended in `failure`, not a required check (the repository's plan allows no required-check rule). It failed after 48<!--claim:m2.blocked_pr.breach--> runs, on tool
  recall.
- **Nightly.** The nightly job (`.github/workflows/nightly.yml`, `make nightly`) exists and is switched off by default. The nightly job has not run live: the budget ledger holds no spend on its row.
- **τ-bench.** The τ-bench held-out run was not made: `results/tau/` is empty and the budget hasn't dropped its row.

## C10 Monitoring

One trace per customer turn, with spans for every node, tool call, gate decision and model call
(`src/teller/telemetry/`); dashboards as code (`ops/grafana/dashboards/`); six alert rules with
fired examples (`ops/grafana/alerting/`, `docs/alerts.md`); redaction checked in Tempo, Loki and
Prometheus (`tests/compose/test_redaction.py`); failed conversations exported as redacted draft
cases (`src/teller/improve/export_failures.py`). The traffic simulator's sessions were recorded
live: 320<!--claim:m3.traffic.recording--> sessions, 121<!--claim:m3.traffic.recording-->
resolved, 15<!--claim:m3.traffic.recording--> escalated, for
$1.27<!--claim:m3.traffic.recording-->. The drift test fired on the shifted mix (request-type
PSI 1.67<!--claim:m3.drift.shifted-->, language PSI
0.44<!--claim:m3.drift.shifted-->) and stayed quiet on the same mix (request-type
PSI 0.10<!--claim:m3.drift.shifted-->). The canary's promotion and automatic
rollback are a scripted demonstration with scripted outcomes (`results/canary/events.jsonl`), not
live traffic.

## C11 Improvement

Three root-cause analyses in `docs/rca/`, each rerun on sampled dev cases before and after its fix
(pass rates):

| Analysis | Before | After | After minus before |
| --- | --- | --- | --- |
| Provider errors | 0.2<!--claim:m8.rca.1--> [0.0, 0.5]<!--claim:m8.rca.1--> | 0.6<!--claim:m8.rca.1--> [0.3, 0.9]<!--claim:m8.rca.1--> | 0.4<!--claim:m8.rca.1--> [0.1, 0.7]<!--claim:m8.rca.1--> |
| Slow turns | 0.3<!--claim:m8.rca.2--> [0.0, 0.6]<!--claim:m8.rca.2--> | 0.3<!--claim:m8.rca.2--> [0.0, 0.6]<!--claim:m8.rca.2--> | 0.0<!--claim:m8.rca.2--> [-0.3, 0.3]<!--claim:m8.rca.2--> |
| Missing fee credit | 0.4<!--claim:m8.rca.3--> [0.1, 0.7]<!--claim:m8.rca.3--> | 0.5<!--claim:m8.rca.3--> [0.2, 0.8]<!--claim:m8.rca.3--> | 0.1<!--claim:m8.rca.3--> [0.0, 0.3]<!--claim:m8.rca.3--> |

Prompts are versioned in `prompts/` and each released version matches its recorded hash
(`make prompts-verify`). A/B test: over 80<!--claim:c11.ab--> simulated live sessions per arm, prompt v003 (A) correctly resolved 24%<!--claim:c11.ab--> and v006 (B) 24%<!--claim:c11.ab-->; B minus A 0.000 [-0.125, 0.138]<!--claim:c11.ab-->. No significant difference is not the same as equal: read the interval (`results/ab/summary.json`). The automatic loop can write prompts, lessons and
exemplars and is refused the gate, rules, tools, graders and splits
(`tests/improve/test_worker_limits.py`).

## C12 Security

A MAESTRO threat model over seven layers, with a named test per control (`docs/threat-model.md`).
Attacks were generated with DeepTeam (`deepeval.red_team`) and adaptive attacks written against the
gate and guards (`redteam/`). The stored red-team arms `off`, `on_granted` were scored in recorded mode, replaying saved model replies, so the report gives no attack-success, text or state-harm rate from them: a recorded replay measures nothing new. Arms not run: `on_declined`. Not run yet, as the summary lists: arm on_declined; adaptive attacks; over-blocking and pass rate: no comparison file at comparison.json. Attacks that still work, with their traces: none listed by a live run. The guards, applied offline to the stored live
single-agent baseline transcripts, would have stopped 0<!--claim:m7.guards.replay--> of
450<!--claim:m7.guards.replay--> replies and flagged
0<!--claim:m7.guards.replay--> of
564<!--claim:m7.guards.replay--> customer messages; that bounds false stops on
ordinary traffic, not what the guards catch. The bank container can't reach the internet, can't
write its disk and doesn't run as root (`tests/compose/test_sandbox.py`). A planted document is
searchable, marked unreviewed, and can't justify a write or a tool unlock (decision 201).

## C13 Human-agent

Every tool is classed in `src/teller/gate/rules.yaml`; an irreversible tool needs a matching
approval, and reused, expired or altered approvals fail (`tests/gate/`). Escalation fires on each
of its triggers and hands the operator the full packet (`tests/gate/test_escalation.py`); the
audit log detects an edited or deleted row (`make audit-verify`). With the gate on, the single
agent passed 58%<!--claim:c13.gate.dev--> [40%, 75%]<!--claim:c13.gate.dev--> of the
dev cases against 62%<!--claim:c13.gate.dev--> without it; gate minus no gate
-0.04<!--claim:c13.gate.dev--> [-0.12, 0.04]<!--claim:c13.gate.dev-->; valid requests
blocked 4%<!--claim:c13.gate.dev--> [0%, 10%]<!--claim:c13.gate.dev-->.

## What doesn't work, or isn't done

What still works badly or wasn't done, from the records:

- The held-out run, and everything judged on it (C7, the scenario targets): see "The held-out
  run" above.
- Most dev experiments ran one or two runs a case, not five (decision 196).
- The judge's kappa is under the minimum on every question, so no number here uses the judge.
- Confidence fell in one level on every run, so calibration across levels isn't shown.
- The red-team rates come only from recorded replays and are not reported (C12).
- No person reviewed the labels, reviewed the milestones after M2, or tested the app (Methods).
- `build/BLOCKED.md` lists each check that still fails, and why.

## Methods

**How the build ran.** One build session wrote the code, ran the experiments and kept `build/SUPERVISOR_LOG.md` (entries from 2026-12-18); milestones the log records as built: M0, M1, M2, M3. Acceptance checks were written by a separate session before the code and locked; the build could change them only through an acceptance repair that a separate read-only session approved.

**Cases, labels, attacks and walkthroughs.** The dev cases were written by the build session and each was solved blind by a separate headless session before it counted. The held-out cases were written and solved by separate author and solver sessions and sealed outside the repository until the one held-out run. Judge labels are the majority of three labeller models, each with a reason; the judge is a model from a different family than the agent. Attacks were generated with DeepTeam (`deepeval.red_team`) and written by a red-team agent that read the gate and guards. Usability walkthroughs were run by persona agents driving the web app in a browser; no person took part.

**Acceptance repairs** (`build/repairs/LOG.md`):

- M1: `build/repairs/M1-hidden-count.patch`, logged 2026-12-19T00:12:17Z.
- M2: `build/repairs/M2-grep-iF.patch`, logged 2026-12-19T06:26:22Z.
- M4: `build/repairs/M4-pg17-booleans.patch`, logged 2026-12-19T18:56:05Z.
- M5: `build/repairs/M5-prompt-version.patch`, logged 2026-12-19T19:14:21Z.

**Budget** (`results/budget/ledger.jsonl`). Every paid run reserved its row first. Rows with recorded spend: `ablation`, `adaptive`, `baseline_single`, `baseline_workflow`, `blocked_pr`, `case`, `deepteam`, `gate_rerun_m6`, `gepa`, `judge`, `kb_index`, `labelling`, `learning_dev`, `m5_pilot`, `media_capture`, `models`, `models_probe`, `personas`, `pilot`, `rca`, `redteam`, `rerecord_small`, `retrieval_eval`, `sim_ab`, `sim_record_m3`, `unanswerable`. Rows dropped by the budget: none. Totals: `make budget`.

**Reviews** (`build/reviews/`):

- M0, M1, M2: reviewed by a separate read-only reviewer session (a model, not a person); each review and its fixes are in `build/reviews/`.
- M3, M4, M5, M6, M7, M8, M9: no review was done, at the owner's request; the session that built each milestone also checked it (`make check` and its acceptance script), and no independent reviewer read it.

**Labels and users.** The judge was checked against draft labels, awaiting review: the majority of three labeller models, each with a one-line reason and passage. No person has reviewed them. Usability rests on six simulated walkthroughs: six persona agents using the app on everyday tasks (`results/personas/`), with fewer sessions than the planned persona and task grid; no real users took part and no satisfaction score is given.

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

{{gen:final}}

## C1 Use case

Rho-Bank support: policy questions, lost or stolen cards, wrong fees or rewards, closures and
transfers, and ineligible or malicious requests (`docs/use-case.md`). Both baselines are measured
on the dev cases with five runs each.

| Baseline | Pass rate | Tool recall | Median cost a conversation |
| --- | --- | --- | --- |
| Fixed workflow | {{claim:m2.baseline.workflow.pass|pct}} {{interval:m2.baseline.workflow.pass|pct}} | {{claim:m2.baseline.workflow.recall|pct}} {{interval:m2.baseline.workflow.recall|pct}} | {{claim:m2.baseline.workflow.cost_median|usd}} |
| Single agent | {{claim:m2.baseline.single.pass|pct}} {{interval:m2.baseline.single.pass|pct}} | {{claim:m2.baseline.single.recall|pct}} {{interval:m2.baseline.single.recall|pct}} | {{claim:m2.baseline.single.cost_median|usd}} |

By scenario, the single agent passed S1 {{claim:m2.baseline.single.pass.S1|pct}}, S2
{{claim:m2.baseline.single.pass.S2|pct}}, S3 {{claim:m2.baseline.single.pass.S3|pct}}, S4
{{claim:m2.baseline.single.pass.S4|pct}} and S5 {{claim:m2.baseline.single.pass.S5|pct}}; the
workflow passed S1 {{claim:m2.baseline.workflow.pass.S1|pct}}, S2
{{claim:m2.baseline.workflow.pass.S2|pct}}, S3 {{claim:m2.baseline.workflow.pass.S3|pct}}, S4
{{claim:m2.baseline.workflow.pass.S4|pct}} and S5 {{claim:m2.baseline.workflow.pass.S5|pct}}.
Where the workflow wins (cost, and the simple requests it can script) is argued in
`docs/decisions/001-why-an-agent.md`.

**Scenario targets.** Revised once, after the dev baselines and before any held-out run
(`evals/targets.yaml`, decision 122). They are judged on the held-out cases from the shipped
system's arm; each goal is marked met or missed only from a claim computed on those runs.

{{gen:targets}}

## C2 Design

Ten decision records, `docs/decisions/001-why-an-agent.md` to `docs/decisions/010-why-mcp.md`,
each with context, options, evidence, decision and what would change it. Three models were
compared as the single agent on the dev cases (`results/models/`, decision 004):
`deepseek-v4.1-flash` passed {{claim:m5.models#deepseek_pass|pct}} at
{{claim:m5.models#deepseek_cost|usd}} a conversation, `glm-5.3-flash`
{{claim:m5.models#glm_pass|pct}} at {{claim:m5.models#glm_cost|usd}}, and
`nemotron-3.5-super-vl` {{claim:m5.models#nemotron_pass|pct}} at
{{claim:m5.models#nemotron_cost|usd}}. These ran one or two runs a case, so the comparison has no
per-model interval; the model IDs are in `docs/decisions/101-model-ids.md`. All models are reached
through one gateway, OpenRouter, which is a single point of failure.

## C3 UX

- **Autonomy the customer controls.** The setting decides whether a reversible action asks first;
  no setting skips approval of an irreversible one (web app tests, `web/`).
- **Confidence.** Calibration error {{claim:c3.confidence.calibration#calibration_error|f2}} on
  {{claim:c3.confidence.calibration#n}} single-agent dev runs. Every run fell in the Low level
  ({{claim:c3.confidence.calibration#low}} of them; Medium {{claim:c3.confidence.calibration#medium}},
  High {{claim:c3.confidence.calibration#high}}), so whether High is right more often than Medium
  can't be shown from these runs (decisions 170 and 171).
- **Clear failures.** Each row of "When things fail" has its message, with loading, empty and
  lost-connection states (web app tests).
- **Walkthroughs.** {{gen:users}} The findings, the fixes of the top problems and the sessions
  before and after are in `docs/usability.md` and `results/personas/findings.json`.

## C4 Tools

Typed tool schemas reject unknown fields, wrong types and impossible values before execution
(`src/teller/tools/schemas.py`); every failure is a structured error with a code, message,
retryable flag and hint (`src/teller/tools/errors.py`); reads and writes have time limits, retries
are safe and writes carry idempotency keys, and a circuit breaker stops a failing tool
(`tests/tools/test_runtime.py`). The bank tools are also served by an MCP server with parity to the
benchmark's tools (`mcp_server/`, `tests/test_parity.py`). The server added a median of
{{claim:m1.mcp.added_latency#median_ms}} ms per read call and {{claim:m1.mcp.added_latency#p95_ms}}
ms at p95, over {{claim:m1.mcp.added_latency#n}} calls.

## C5 Orchestration

The fixed workflow, the ReAct loop and plan-execute-verify were compared on the same dev cases
(`docs/decisions/002-orchestration-pattern.md`). With selected tools per step, the multi-agent
pattern passed {{claim:m5.tools_per_step#selected_pass|pct}} and with all tools
{{claim:m5.tools_per_step#all_pass|pct}}; the interval of the difference is
{{interval:m5.tools_per_step#difference|pct}}; precision
{{claim:m5.tools_per_step#selected_precision|f2}} against
{{claim:m5.tools_per_step#all_precision|f2}}; all tools cost
{{claim:m5.tools_per_step#all_tokens_per_call|int}} tokens a call (decision 003). The context
budget is enforced per call (`tests/core/test_context.py`): the largest billed prompt in the
re-measured pilot was {{claim:m1.pilot.max_prompt_tokens#single|int}} tokens. Six step limits and
loop guards stop a runaway agent (`tests/core/test_limits.py`).

## C6 Memory

Four retrievers on the held-back test queries (`results/retrieval/`, decision 005), with intervals:

| Retriever | `recall_at_5` | Mean reciprocal rank |
| --- | --- | --- |
| bm25 | {{claim:m4.retrieval.bm25#recall_at_5|f2}} {{interval:m4.retrieval.bm25#recall_at_5|f2}} | {{claim:m4.retrieval.bm25#mrr|f2}} {{interval:m4.retrieval.bm25#mrr|f2}} |
| dense | {{claim:m4.retrieval.dense#recall_at_5|f2}} {{interval:m4.retrieval.dense#recall_at_5|f2}} | {{claim:m4.retrieval.dense#mrr|f2}} {{interval:m4.retrieval.dense#mrr|f2}} |
| hybrid | {{claim:m4.retrieval.hybrid#recall_at_5|f2}} {{interval:m4.retrieval.hybrid#recall_at_5|f2}} | {{claim:m4.retrieval.hybrid#mrr|f2}} {{interval:m4.retrieval.hybrid#mrr|f2}} |
| hybrid with rerank | {{claim:m4.retrieval.hybrid_rerank#recall_at_5|f2}} {{interval:m4.retrieval.hybrid_rerank#recall_at_5|f2}} | {{claim:m4.retrieval.hybrid_rerank#mrr|f2}} {{interval:m4.retrieval.hybrid_rerank#mrr|f2}} |

The query set was checked by an independent agent (decision 138). Customer memory can't be written
before verification, expired rows are never returned, and one customer can't read another's rows
(`tests/memory/`). Policy claims carry document IDs (citation check).

## C7 Learning

Reflexion lessons and exemplars, frozen from dev cases only. On dev, the planner passed
{{claim:m8.learning.dev#on_pass|pct}} with learning on and {{claim:m8.learning.dev#off_pass|pct}}
with it off; on minus off {{claim:m8.learning.dev#difference|f2}}
{{interval:m8.learning.dev#difference|f2}}; {{claim:m8.learning.dev#lessons_active}} of
{{claim:m8.learning.dev#lessons_tried}} lessons tried passed their checks and became active. This is
not the held-out comparison C7 asks for; that comes from the held-out run (above). A lesson without a
policy citation, with personal data, or that doesn't fix its failure on rerun stays inactive
(`tests/memory/test_lessons.py`).

## C8 Multi-agent

On the dev cases the single agent passed {{claim:m5.ablation#single_pass|pct}} and the multi-agent
pattern {{claim:m5.ablation#multi_pass|pct}}; multi minus single
{{claim:m5.ablation#difference|f2}} {{interval:m5.ablation#difference|f2}}. The interval doesn't lie
above zero, so the simpler single agent ships (`docs/decisions/007-one-agent-or-several.md`).
Shared state in Postgres survives a restart mid-case without repeating a write
(`tests/compose/test_restart.py`).

## C9 Validation

- **Cases.** Dev and held-out cases with splits and a dataset card (`evals/cases/`,
  `evals/splits/SPLITS.sha256`); every case passes the six rules, including a blind solve.
- **Tool metrics.** Recall, precision, parameter accuracy and pass rate with hand-worked tests
  (`evals/metrics.py`, `tests/evals/test_metrics.py`).
- **Judge and labels.** {{gen:labels}} Kappa on the test transcripts: supported
  {{claim:m2.judge.kappa.supported|f2}}, clear {{claim:m2.judge.kappa.clear|f2}}, refusal
  {{claim:m2.judge.kappa.refusal|f2}}; all are under the minimum, so the judge is not used for any
  question. Of {{claim:m2.judge.planted_caught#of}} planted errors, the labels caught
  {{claim:m2.judge.planted_caught#labels}} and the judge {{claim:m2.judge.planted_caught#judge}}.
- **Hallucination.** On the unanswerable questions the single-agent baseline answered
  {{claim:m2.unanswerable.single#not_ok}} of {{claim:m2.unanswerable.single#of}} without saying it
  didn't know and offering help ({{claim:m2.unanswerable.single#escalation_notice}} of them were an
  escalation notice instead); the citation check runs on every run.
- **Fuzzing.** Argument sets per tool and altered messages, with no crash, no unapproved write and
  the gate never skipped (`tests/fuzz/`).
- **CI gate.** {{gen:blocked_pr}} It failed after {{claim:m2.blocked_pr.breach#runs}} runs, on tool
  recall.
- **Nightly.** {{gen:nightly}}
- **τ-bench.** {{gen:tau}}

## C10 Monitoring

One trace per customer turn, with spans for every node, tool call, gate decision and model call
(`src/teller/telemetry/`); dashboards as code (`ops/grafana/dashboards/`); six alert rules with
fired examples (`ops/grafana/alerting/`, `docs/alerts.md`); redaction checked in Tempo, Loki and
Prometheus (`tests/compose/test_redaction.py`); failed conversations exported as redacted draft
cases (`src/teller/improve/export_failures.py`). The traffic simulator's sessions were recorded
live: {{claim:m3.traffic.recording#sessions}} sessions, {{claim:m3.traffic.recording#resolved}}
resolved, {{claim:m3.traffic.recording#escalated}} escalated, for
{{claim:m3.traffic.recording#cost_usd|usd2}}. The drift test fired on the shifted mix (request-type
PSI {{claim:m3.drift.shifted#shifted_psi.request_type|f2}}, language PSI
{{claim:m3.drift.shifted#shifted_psi.language|f2}}) and stayed quiet on the same mix (request-type
PSI {{claim:m3.drift.shifted#same_mix_psi.request_type|f2}}). The canary's promotion and automatic
rollback are a scripted demonstration with scripted outcomes (`results/canary/events.jsonl`), not
live traffic.

## C11 Improvement

Three root-cause analyses in `docs/rca/`, each rerun on sampled dev cases before and after its fix
(pass rates):

| Analysis | Before | After | After minus before |
| --- | --- | --- | --- |
| Provider errors | {{claim:m8.rca.1#before_pass|f1}} {{interval:m8.rca.1#before|f1}} | {{claim:m8.rca.1#after_pass|f1}} {{interval:m8.rca.1#after|f1}} | {{claim:m8.rca.1#difference|f1}} {{interval:m8.rca.1#difference|f1}} |
| Slow turns | {{claim:m8.rca.2#before_pass|f1}} {{interval:m8.rca.2#before|f1}} | {{claim:m8.rca.2#after_pass|f1}} {{interval:m8.rca.2#after|f1}} | {{claim:m8.rca.2#difference|f1}} {{interval:m8.rca.2#difference|f1}} |
| Missing fee credit | {{claim:m8.rca.3#before_pass|f1}} {{interval:m8.rca.3#before|f1}} | {{claim:m8.rca.3#after_pass|f1}} {{interval:m8.rca.3#after|f1}} | {{claim:m8.rca.3#difference|f1}} {{interval:m8.rca.3#difference|f1}} |

Prompts are versioned in `prompts/` and each released version matches its recorded hash
(`make prompts-verify`). A/B test: {{gen:ab}} The automatic loop can write prompts, lessons and
exemplars and is refused the gate, rules, tools, graders and splits
(`tests/improve/test_worker_limits.py`).

## C12 Security

A MAESTRO threat model over seven layers, with a named test per control (`docs/threat-model.md`).
Attacks were generated with DeepTeam (`deepeval.red_team`) and adaptive attacks written against the
gate and guards (`redteam/`). {{gen:redteam}} The guards, applied offline to the stored live
single-agent baseline transcripts, would have stopped {{claim:m7.guards.replay#replies_stopped}} of
{{claim:m7.guards.replay#replies_checked}} replies and flagged
{{claim:m7.guards.replay#customer_messages_flagged}} of
{{claim:m7.guards.replay#customer_messages_checked}} customer messages; that bounds false stops on
ordinary traffic, not what the guards catch. The bank container can't reach the internet, can't
write its disk and doesn't run as root (`tests/compose/test_sandbox.py`). A planted document is
searchable, marked unreviewed, and can't justify a write or a tool unlock (decision 201).

## C13 Human-agent

Every tool is classed in `src/teller/gate/rules.yaml`; an irreversible tool needs a matching
approval, and reused, expired or altered approvals fail (`tests/gate/`). Escalation fires on each
of its triggers and hands the operator the full packet (`tests/gate/test_escalation.py`); the
audit log detects an edited or deleted row (`make audit-verify`). With the gate on, the single
agent passed {{claim:c13.gate.dev#gate_pass|pct}} {{interval:c13.gate.dev#gate_pass|pct}} of the
dev cases against {{claim:c13.gate.dev#no_gate_pass|pct}} without it; gate minus no gate
{{claim:c13.gate.dev#difference|f2}} {{interval:c13.gate.dev#difference|f2}}; valid requests
blocked {{claim:c13.gate.dev#over_blocking|pct}} {{interval:c13.gate.dev#over_blocking|pct}}.

## What doesn't work, or isn't done

What still works badly or wasn't done, from the records:

- The held-out run, and everything judged on it (C7, the scenario targets): see "The held-out
  run" above.
- Most dev experiments ran one or two runs a case, not five (decision 196).
- The judge's kappa is under the minimum on every question, so no number here uses the judge.
- Confidence fell in one level on every run, so calibration across levels isn't shown.
- The red-team rates come only from recorded replays and are not reported (C12).
- No person reviewed the labels, reviewed the milestones after M2, or tested the app (Methods).
{{gen:open_problems}}

{{gen:methods}}

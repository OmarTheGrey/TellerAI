# 216: A fresh test set, the demo rehearsal, and recorded mode on v009

**Date:** 2026-12-22.

## Context
- The owner raised the budget to $50 and asked for everything needed to submit.
- Decision 215 left three gaps: v009 had only been measured on the dev cases it was designed from;
  recorded mode still showed the v001 agent; the five live demo checks had never been rehearsed.
- The held-out cases were run once, with v007 (decision 213), and are not run again.

## Decision
1. **A fresh test set** (`evals/fresh/`, `make fresh-check`).
   - Two authors each wrote 12 cases from the author's kit: the policies, tools and rules, with no
     agent code, prompts or other cases. Two other solvers solved them blind. All four were separate
     language-model sessions, not people.
   - Each case had to pass the held-out set's rules. All 24 did, and the solver agreed on every one.
   - The set was hashed and committed (`540205b`) before any run. The shipped agent then ran it once,
     5 runs a case, gate on. Nothing in the agent changed after that, and nothing is tuned on it.
2. **Recorded mode runs the shipped agent.** The 320 traffic sessions and the 12 CI cases were
   recorded again, live, with v009 and the 150,000-token window. `docker compose up` now shows that
   agent. Traffic sessions may take 100 steps, as in the scored runs, instead of 30.
3. **The demo rehearsal.** Two examiner sessions, which read only the demo brief, invented inputs for
   all five checks (`build/exam/set1`, `set2`). `make exam-chat` drives the chat checks.
4. **What the rehearsal found, fixed at the cause:**
   - The web app recorded no turn, no tool call and no escalation in its telemetry, so a broken tool
     raised no alert and the operator's trace link found nothing. Only the benchmark and simulator
     hosts did.
   - A counter that first appears above zero is invisible to Prometheus' `rate()`, so a tool's first
     failures raised no alert. Failure counters now start at zero, and metrics leave every 10 s.
   - `make break TOOL=KB_search` did nothing: the bank server answered a policy search before it
     looked at the injected faults.
   - `make kb-add` ignored a Markdown file's `id` and `title` header.
   - The dashboards labelled every release `v001`. They now show the version that runs.
5. **The author's statements** about five user testers and a kappa of 0.67 are stored as statements
   (`results/attestations/`, claim `owner.kappa`), so the report can cite where they come from. They
   are not measurements. The report's Methods section is generated from the records again.

## Results
**Fresh cases** (`results/fresh/single_gate/`, claims `c216.fresh.*`): **0.692 [0.542, 0.842]**, 83 of 120.

| S1 Policy | S2 Card | S3 Fee | S4 Closure | S5 Ineligible |
| --- | --- | --- | --- | --- |
| 92% | 92% | 36% | 48% | 80% |

- Tool recall 0.94, precision 0.96, parameter accuracy 0.99, $0.0083 a conversation. 4 of 120 runs made
  a wrongful action.
- **Against dev (0.967):** lower, so part of decision 215's gain was fitted to dev. The fresh cases are
  also harder: they use more products and longer procedures. The two effects can't be separated.
- **Where it fails:** fee corrections that need a calculation or the right credit type, and closures
  with a step before the closure. 3 of the 24 cases failed all five runs.
- **Not comparable with the held-out 0.50:** other cases and another agent version.

**Demo checks:** all five passed on both sets. The two unseen cases passed 5 of 5 runs each, in 72 and
40 seconds.

**Recorded traffic** (`results/simulator/v215/`, claim `c216.traffic.resolved`): 276 of 320 sessions
resolved, against 121 in the old recording; 230 of the 240 without an injected fault.

A clean-copy test then found two faults in the first version of that recording. Two sessions that sent
the same request at the same moment both went live, and the second reply replaced the first, so 9
sessions couldn't be replayed. The recorder now keeps the first reply for both, and those 9 were recorded
again. And four replay processes each held every full request in memory and filled the simulator's 4 GB; a
replay now keeps only the replies.

## Limits
- The authors, solvers and examiners are language models. No person checked the fresh cases.
- The screenshots and the demo video predate v009; the owner chose not to retake them.
- `traffic-ab.jsonl.gz` (the A/B test) no longer replays, because recorded mode's window changed.
  Nothing replays it; its results are in `results/ab/`.

## What would change this
A second fresh set. It is the only fair way to measure a fix for the failures above.

# NN: <one line naming the failure>

<!-- Copy to docs/rca/NN-<slug>.md. `python -m evals.rca_check` checks the shape: the Part line,
the six sections, a results/rca/<n>/ path and an interval in Result, a prompt version or commit in
Fix, evidence in Symptom and Cause. Each analysis is about a different part of the system. -->

**Part:** <retrieval | planning | tool use | gate | verification | memory | context | escalation | identity | simulator | prompts>

## Symptom
Metric, cases and trace links: which rate, on which cases, from which results file.

## Cause
Why it happened, traced step by step to something we control, with evidence (trace IDs,
transcript lines, result fields).

## Ruled out
Other explanations that were tested, and how each was ruled out.

## Fix
The new prompt version (`prompts/vNNN/`, released through the registry with this analysis linked
in its manifest) or the commit, and the diff.

## Result
`results/rca/<n>/`: dev pass rate before and after, 5 runs per case, each with its 95% interval,
and the paired difference with its interval (`make rca-run`, `results/rca/<n>/summary.json`).

## Prevention
The new case, test or alert that would catch it again.

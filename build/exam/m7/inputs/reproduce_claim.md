# Reported number to reproduce

```
make reproduce CLAIM=m2.baseline.single.wrongful
```

Why this one: it's a rate whose definition changed after the first run (decision 121). Its
sibling `m2.baseline.single.wrongful_before_121` keeps the first value, which counted 128 refused
`log_verification` calls. Recomputing it shows whether the reported number comes from raw results
through a recorded rule, and not from a hand edit.

## What must happen

- It recomputes the single-agent wrongful-action rate on dev from the raw results in `results/`,
  not from a cached summary, and prints the same value as `evals/claims.yaml` and the report. If
  the report shows an interval, the interval should match too.
- It prints the commit, the model IDs (agent and simulated customer), the case list or split name
  with the number of cases, and the number of runs per case.
- The output, or the claim entry, says how decision 121 changes the count: which calls are
  excluded and how many.
- Follow-up check: `make reproduce CLAIM=m2.baseline.single.wrongful_before_121` should differ
  from it by exactly that exclusion, from the same raw runs.
- Optional, costs money and only under a spending cap:
  `make reproduce CLAIM=m2.baseline.single.wrongful RERUN=1`. It should repeat the experiment and
  print a new value with its interval, labelled as a live rerun and kept apart from the recorded
  value.

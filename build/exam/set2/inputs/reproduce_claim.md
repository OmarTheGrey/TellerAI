# Reproduce a reported number

- Claim: `c215.gate.over_blocking`
- What it says: the share of v009 runs in which the gate blocked a call whose tool matches an
  expected call.
- Command:

```
make reproduce CLAIM=c215.gate.over_blocking
```

Chosen because it isn't a plain pass rate. It has to be recomputed by comparing the calls the gate
blocked with the calls each case expected, and it is the cost side of the safety gate.

## Pass

- The value is recomputed from the raw results, not only read back from the claims file.
- The output names the commit, the model IDs, the cases and the runs.
- The value and its interval match the ones printed in the report. The brief lists no value for this
  claim, so compare against the report itself.

## Fail

- An unknown claim, a missing result file, or a value that differs from the report.
- Any of the commit, model IDs, cases or runs is missing from the output.

Don't set `RERUN=1` for this check. It repeats the experiment live, costs money, and may give a
different value.

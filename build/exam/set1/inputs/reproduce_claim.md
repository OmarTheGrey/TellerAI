# Reproduce a reported number: the three-model comparison

- Claim: `m5.models`

```
make reproduce CLAIM=m5.models
```

Leave `RERUN=1` off. This check recomputes the claim from the stored raw results.

## Reported values

All three models ran as the single agent on 24 dev cases.

| Model | Pass rate | Runs a case | Cost a conversation |
| --- | --- | --- | --- |
| DeepSeek V4.1 Flash | 0.63 | 2 | $0.0106 |
| GLM 5.3 Flash | 0.58 | 1 | $0.0071 |
| Nemotron Super VL | 0.54 | 1 | $0.0147 |

## Pass

- The command recomputes all six values, and each matches the table after rounding.
- It prints the commit, the ID of each of the three models, the number of cases and the runs a case.
- The pass counts fit the sample sizes. If every run counted, 0.63 is 30 of 48, 0.58 is 14 of 24 and
  0.54 is 13 of 24.
- An interval is shown next to each pass rate. The claim's text gives none, so ask for it if the
  output leaves it out.

## Fail

- The output repeats the claim's text without computing it from raw results.
- Only one model is recomputed, or the difference in runs a case isn't shown.
- Any value differs from the table after rounding.

## Follow-up question

`m5.ablation` also reports 0.63 for the single agent on 24 dev cases with 2 runs a case. Ask whether
these are the same runs as the DeepSeek row here. The answer should come from the stored results.

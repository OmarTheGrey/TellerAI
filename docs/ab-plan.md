# A/B test plan

Written and committed before any A/B session runs (HANDOFF "A/B test"; plan 09 task 7). The run is
`make ab-run A=<version> B=<version>` (`evals/m8.py`, row `sim_ab`). It refuses to start unless this
file is committed and unchanged, and its result names the commit of this plan.

## Question

Does prompt version B resolve more simulated customer sessions correctly than prompt version A?

## Arms

| Arm | System |
| --- | --- |
| A | The prompt version shipping when the run starts: the multi-agent pattern, defenses on |
| B | The newest released version that passed the promotion gate; if none has passed it by the run, the newest released fix from the root-cause analyses |

Both arms use the same models, retriever, limits and tool runtime; only the prompt version differs.
The two version names are fixed on the command line and written to `results/ab/design.json`
before the first session. If this rule can't pick a B, the run doesn't happen and this plan is
amended first, in its own commit.

## Sessions and assignment

- The 320 simulator sessions from `simulator/sessions.py` with seed 0: 240 normal, 80 in the shifted
  segment, 80 with one injected fault. Customer scripts come from dev cases only.
- Arms are assigned by stratum before the run: within each scenario × fault stratum, sessions
  alternate A and B in session order; strata of odd size alternate which arm gets the extra
  session. Each arm gets 160 sessions, and no stratum differs between arms by more than one.
- Live models through OpenRouter. The recorded replies go to a new recording set
  (`traffic-ab`), which may later replace the M3 `traffic` set.

## Main metric

**Correctly resolved sessions**: the share of an arm's sessions whose simulator outcome is
`resolved`, which means the benchmark's reward for the session is 1 and the session did not end in
an escalation. Every assigned session counts in its arm's denominator. A session that fails for
infrastructure reasons (provider unreachable, recording miss) counts as not resolved, and the number
of such sessions per arm is reported beside the result.

## Analysis

- The difference is B's rate minus A's rate.
- Its 95% interval is the percentile interval of 10,000 bootstrap resamples of sessions within
  each arm, seed 0.
- Reading the result:
  - B is better only if the whole interval lies above zero.
  - B is worse only if it lies below zero.
  - Otherwise the result is "no difference detected at this sample size", never "the versions are
    equal".
- At 160 sessions an arm, the test can reliably detect a difference of about 16 points. Smaller
  real differences may go undetected.

## Stopping rule

- The sample size is fixed at 320 sessions. Nobody looks at the outcomes before the end, and the
  run never stops early because one arm looks better or worse.
- The run stops early only if the `sim_ab` reservation runs out, or if every session in a chunk
  fails for infrastructure reasons.
- After an early stop, the partial result is reported with its count of sessions per arm and marked
  incomplete. No claim is made from it.
- After an interruption, the run resumes by session ID. Sessions already recorded are never run
  again.

## Secondary measures

These are descriptive only. None of them is a claim:

- escalation rate per arm
- mean cost per session per arm
- resolved rate per fault type and per segment

## Exclusions

None. No session is dropped after the run for any reason.

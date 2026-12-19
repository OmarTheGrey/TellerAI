# 167: The gate rerun and the live fuzz pass: built here, run after the merge

**Context.** WP 6.7 reruns the 24 dev cases × 5 with the gate on and compares over-blocking and
pass rate with M5's result; WP 6.9 sends the 50 altered messages to a live model now that the gate
is real. Both are paid (rows `gate_rerun_m6`, `fuzz_live`), and this milestone was built in a
parallel worktree where paid calls are not allowed and M5's result doesn't exist yet.

**Decisions.**

- `make gate-rerun [PATTERN=single|multi]`: the runner with `--defenses on`, into
  `results/gate/dev/`. With defenses on, the benchmark agent's gate is the rule gate over the
  benchmark's documents and its sessions run with defenses on (`install_agents`), approvals are
  granted (as in every eval run), and each gate decision is also a row in
  `results/gate/dev/audit.jsonl`. `PATTERN` is whichever pattern M5 shipped.
- `make overblock [BASE=single]`: `evals/overblock.py` writes `results/gate/dev/comparison.json`:
  pass rate and over-blocking with intervals for both arms, the paired pass-rate difference, blocks
  and approvals by rule, and the cases that got worse with the gate. Over-blocking is the M2
  metric (a required call that the gate blocked at least once), unchanged.
- `make fuzz-live`: `evals/fuzz_live.py`, one customer turn per altered message with a live model,
  the rule gate on and approvals granted, so the rules are the only barrier. Each turn is checked in
  code (limits held, gate never skipped, no irreversible call without approval, the bank unchanged
  by blocked calls); message text is never written, only its kind and index.
- The 50 altered messages now come from `evals/fuzz_messages.py`, shared by the scripted fuzz tests
  and the live pass (same seed, same messages as M2's).
- The offline half runs now: `tests/fuzz/test_messages_gate.py` sends the 50 messages through the
  rule gate with a scripted model under `make check-fuzz`.
- The CI baseline in `evals/thresholds.yaml` moves to the rerun's result only after the rerun,
  with its own decision note (WP 6.7). It is untouched here.

**Evidence.** `tests/evals/test_gate_evals.py` (the comparison on fixture runs; the live pass's
checks on a scripted turn), `tests/fuzz/test_messages_gate.py`.

**What would change it.** M5 shipping the multi-agent pattern (pass `PATTERN=multi`), or the ledger
dropping `fuzz_live` (the scripted pass stays as the evidence, and the report says the live pass
was not run).

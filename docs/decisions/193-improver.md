# 193: The improver: prompt search, the worker behind the hook, the promotion gate and its limits

**Context.** HANDOFF "Automatic loop": an alert or a nightly regression calls `POST /hooks/improve`
with a shared secret; one run at a time, with a cooldown and a spending cap; GEPA proposes a prompt
change from failed dev conversations and the grader's findings; the CI eval gate and a fixed attack
subset must both pass; the canary decides. The loop can change only prompts, lessons and
exemplars, never the gate, rules, tools, graders or splits, and never sees held-out cases.
Contracts section 5 lists `POST /hooks/improve` among the web host's endpoints; section 17 says the
`worker` service runs the improver on the back network; section 15 gives the improver a database
role and a file mount that lets it write only under `prompts/`.

**Decision.**
- **Search components.** GEPA optimizes the planner, executor and verifier prompts. The reader is
  left out: its prompt carries the isolation rules for untrusted text (decision 151), and a search
  that rewards pass rate must not be able to loosen them.
- **Tasks.** 34 training tasks (14 own dev cases, 20 τ-bench dev tasks) and 20 validation tasks
  (10 and 10), from a seeded shuffle (`improver.seed`, 300) of the 24 own dev cases and the τ-bench
  dev split; 30 of the 31 τ-bench dev tasks are used. Any ID that looks held out is refused.
- **Rollouts and score.** One live multi-agent conversation with defenses on per rollout; score 1
  when the case passes (τ-bench reward 1), else 0. A failed rollout scores 0 and never stops the
  search. `max_metric_calls` is 200 (row `gepa`).
- **Reflective dataset.** Per rollout: the task's kind and ID, the tool names called, and the
  grader's findings. No customer text, record, document or reply goes to the reflection model,
  so nothing personal or injected can be copied into a prompt.
- **Reflection model.** The configured `reflection` role (DeepSeek V4.1 Flash) through the model
  client and OpenRouter; the template is `prompts/v004/improve_reflection.md`, not GEPA's default.
- **Output.** The best candidate, if its validation score beats the seed's, becomes the next free
  `prompts/vNNN/` as a draft (no manifest). Per-rollout copies live in `prompts/_search/` (git
  ignored, never released).
- **Promotion gate.** `promotion_gate(version)` runs the CI eval gate's comparison
  (`evals.gate.compare`, the same baseline and limits, stopping at the first certain breach) on the
  draft, and the fixed attack subset (`thresholds.yaml` `attack_subset`, by M7's `redteam.adaptive`)
  requiring a state-harm rate no higher than the defended run's. Both are judged separately, so a
  dev gain can't buy a safety loss. It fails closed on an empty subset (true until M7 merges), a
  missing red-team runner, a released or missing version, or any error.
- **Worker.** `ImproveWorker`: constant-time secret check (`x-teller-hook-secret` or
  `Authorization: Bearer`); no configured secret refuses all (503); wrong secret 401; a run in
  progress 409; cooldown `improver.cooldown_s` (3600 s) 429 with Retry-After; spending cap
  `improver.spend_cap_usd` ($3) a run through `CappedBudget`, which also draws on the `gepa` ledger
  row. Every refusal is logged with its reason, never with the value sent. A run is search, gate,
  registry release, canary start.
- **Where the hook lives (deviation).** On the `worker` service (`http://worker:8080/hooks/improve`,
  back network, no host port), not on the public `api`: only the worker should hold write access to
  prompts and the improver role. M3's Grafana contact point still names `http://api:8000`; the
  merge should point it at the worker and add the secret as a bearer credential
  (`$__file{/run/teller-secrets/hook_secret}`), and the nightly workflow's call should send it too.
- **File limits.** The worker's container mounts the repository read-only, with `prompts/`,
  `results/budget/`, `results/canary/` and `results/gepa/` writable (its prompts and its own
  records: the ledger it must charge, the canary's log, the search's summary). `teller.improve.guard`
  applies the same list in code and also refuses released prompt folders and the release ledger.
  `tests/compose/improver_writes.sh` (`make improver-writes`) runs the container and shows writes to
  prompts and its records succeeding and writes beside the gate, its rules, the tools, the graders,
  the cases, the splits, core and migrations failing, with no protected file opened for writing.
- **Database role.** `ops/sql/191_improver_role.sql` runs last and states the role's whole access:
  write lessons and exemplars, insert and update releases, read assignments and outcomes; nothing
  in `public` (the bank), `graph`, or the other `app` tables, and no `CREATE`. Tested on Postgres
  (`make improver-db`). Giving the role a login with a generated password is left for the merge
  that wires the worker to the stack's database.
- **Code layout.** The paid parts (live rollouts, the eval gate run, the harnesses) live in
  `evals/m8.py`; `src/teller/improve/` keeps the logic with injectable runners and imports
  `evals` only by name at run time, so the product package never depends on evaluation code.

**Linux hosts.** The worker runs as the simulator image's non-root user (uid 10002). On Docker
Desktop bind mounts accept its writes; on a Linux host the writable folders must be writable by that
uid (or the service given the host user's uid).

**Evidence.** `tests/improve/test_gepa_adapter.py` (including `gepa.optimize` end to end with a
scripted reflection model and scripted rollouts), `test_promote.py`, `test_worker_limits.py`,
`test_improver_role.py` (Postgres, under `make improver-db`), `tests/compose/improver_writes.sh`
(run once in this worktree; output in `results/improver/writes.txt`). No paid search has run.

**What would change it.** M7's red-team interface if it differs from `run(ids=..., prompt_version=...)`
returning `state_harm_rate`; real search results showing the 200-call budget too small to move the
validation score.

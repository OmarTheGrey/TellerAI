# 195: M8 parallel-build notes: what was built, what waits, and the deviations from plan 09

**Context.** M8 was built in its own worktree (`build/par-m8`) from the integration branch (M3, M4,
M5, M6, M9; merged again at 68d54e4 for M4's OpenRouter retrieval), without M7, without subagents
and without any paid call. The parallel brief forbids reading `build/accept/**` (it also asks to
read the milestone's acceptance script; the stricter reading was taken, as M4 did), changing
thresholds, and starting the full stack.

**Deviations from plan 09, each with its reason.**
1. **Lesson field names.** The plan's `what_went_wrong`, `what_to_do`, `policy_doc_id`,
   `source_case` are read-only properties over M4's stored fields (installed code wins; decision 191).
2. **Canary limits** are in `limits.yaml` `canary`, used until `thresholds.yaml` `canary` is filled
   (decision 192). The brief forbids changing thresholds; moving them there needs a decision record.
3. **The improve hook** is served by the `worker` service, not the public `api` (decision 193). M3's
   Grafana contact point (`http://api:8000/hooks/improve`, no credential) needs pointing at
   `http://worker:8080/hooks/improve` with the hook secret as a bearer credential; the nightly
   workflow's call needs the secret too.
4. **Writable folders.** Besides `prompts/`, the worker's container can write `results/budget/`,
   `results/canary/` and `results/gepa/`: the ledger it must charge, the canary's log and the
   search's summary. None of them is the gate, rules, tools, graders, cases or splits.
5. **Prompt version v004** holds the reflexion prompt and the GEPA reflection template alongside
   v003's agent prompts; M7 may also claim v004, and the later merge renames its draft.
6. **Test locations.** `test_three_analyses_six_fields_each` and
   `test_analyses_cover_three_different_parts` are in `tests/evals/test_rca.py` and skip until
   `docs/rca/` holds analyses. `tests/compose/improver_writes.sh` runs one container (`make
   improver-writes`), not the stack.
7. **The A/B plan's arm B** is defined by a rule (the newest version that passed the promotion
   gate, else the newest released analysis fix), because no candidate exists yet; the plan says it
   must be amended in its own commit if the rule can't pick one.
8. **The canary is not yet wired into the web host** (M9's file); `Canary.assign` is ready for it.

**Not run here.** Every paid run (rows `learning_dev`, `rca`, `gepa`, `sim_ab`, `unanswerable`,
`nightly_demo`, `rerecord_small`), firing the Cost and Escalation spike alerts (needs the stack),
the three analyses themselves (they need real failures), the release of any fix version, the frozen
snapshot for the final run, re-recording `ci12` and `e2e`, and `make ci-push`.

**Seen once.** `tests/evals/test_ci12_replay.py` failed one `make check` run right after the merge
from 68d54e4 with an infrastructure error inside the benchmark ("Tool message not expected") on
`dev_wire_fee_overcharge`, then passed alone and in every later `make check`. Nothing in this
milestone changes the single agent's requests (its pinned request hash test passes).

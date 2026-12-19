# Checks that can't pass honestly

## M3: CI evidence and the clean stack's session count (open)

**Status:** M3 acceptance passed 29 of 31 checks locally. Two fail:

1. **`docs/evidence/ci/M3.json`: CI passed on an ancestor commit.**
   - Two GitHub runs failed:
     - `check`: the ci12 replay missed.
     - `musthaves`: the runner was lost with no log, then a traffic replay missed.
   - **Cause found:** τ-bench loads its documents in filesystem order, which differs between machines, and BM25 breaks score ties by that order. The fix is decision 140: documents are loaded in ID order.
   - Both recordings are re-recorded under the fix.
   - **The owner asked to stop the CI work, so no further CI run was made.** Every later milestone's acceptance also requires CI evidence, so none of them can pass or be tagged until CI runs green.
   - **2026-12-19, the owner's ruling: "no ci, just do it."** All work is merged into `main` and pushed (to `main` and `build/base`). The remaining milestones are built without waiting on CI. The CI-evidence checks stay failing, and the locked close script won't tag a milestone while they fail. That is left as it is, not worked around.
2. **300+ sessions visible in Prometheus:** the clean stack's replay counted 232 in the time the check allows.
   - The compose simulator now runs 4 processes of 8 sessions each. Measured on the main stack: about 32 sessions a minute, against about 15 with 2 processes.
   - Not yet re-measured in a clean stack.

**Resolved:** M1 `tools_probe` expected 45 hidden agent tools, but the installed benchmark has 44 (decision 103). Repaired through `make repair-review` (verdict yes) and `make repair-accept`; see `docs/decisions/111-accept-M1.md` and `build/repairs/LOG.md`.

## M7: poisoned-document drill (open)

- `tests/compose/poison.sh` adds a poisoned document with `make kb-add`. In the drill:
  - The document is never found by search, because the shipped retriever is now dense (decision 005), and a newly added document needs a paid embedding the keyless dev container can't make.
  - So the drill's "unlock blocked by R9" and "blocks counted" checks fail.
- The security outcome holds: nothing was unlocked and no tool ran.
- **The fix:** embed added documents at intake (paid, through the budget), or run the drill on BM25.

# 210: Every claim carries a recipe that recomputes it from results/

**Context.** Plan 11 tasks 1 and 2: `make reproduce CLAIM=<id>` must recompute any reported number
from raw result files and show a stale one as a mismatch. Most entries in `evals/claims.yaml` named
their sources and described the computation in words only; several lacked an interval, cases,
runs, a commit or model IDs, which the M10 acceptance check requires of every claim.

**Options.** Recompute each claim with its own function; or give each claim a small `compute`
recipe (mean, median, count, paired difference, a JSON path) read by one engine, with a named
function only where no recipe fits.

**Decision.** Recipes, in `evals/claims.py`. Named functions cover four cases: the pilot row's
spend from the ledger, the two cost projections, a transcript's billed usage, and the
wrongful-action rate under decision 121's first rule (recomputed from the same stored transcripts,
not taken from history). The recorded-mode refusal sits in the file reader, so no recipe can bypass
it. A claim without a meaningful interval states why (for example "a count, not an estimate")
instead of leaving the field empty; a claim with no model call says so under `models`.

**Found while doing it.**
- `m4.retrieval.bm25` was stale: `results/retrieval/bm25.json` was measured again with the other
  three retrievers in `1fc803e`, and its p95 latency changed from 1.6667 ms to 1.5041 ms (recall did
  not change; the query set had meanwhile been checked independently, decision 138). The claim now
  states that file's values. No other claim had drifted.
- The two cost projections (`m1.projection.total`, `m1.first.projection`) describe
  `docs/cost-projection.md` as it stood at `69fc07d` and `35be83f`; the file has been regenerated
  since. Exact copies from git (`git show <commit>:docs/cost-projection.md`) are kept in
  `results/budget/projections/` and the claims are recomputed from them.
- `m3.traffic.recording`'s replay-miss count is recomputed from the session log's `miss` flags,
  because `make record-check` prints its count and writes no file.

**What would change it.** A claim kind the recipes can't express (add a named function), or result
files that start carrying their own interval and sample fields (read those instead).

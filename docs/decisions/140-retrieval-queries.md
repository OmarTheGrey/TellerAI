# 140: The retrieval query set and its independent check

**Context.** WP 4.1 asks for 50 queries with answer keys, each kept only if a separate session that
never sees the key finds the same documents. This milestone was built in a parallel worktree where
dispatching agents was not allowed, so the `query-checker` run is left to the orchestrating session.

**Options.** (a) Run the experiment only after the checker; (b) write the set, build the check and
the experiment now, and mark every result provisional until the checker agrees.

**Decision.** (b).

- `evals/retrieval/queries.jsonl`: 50 queries written by reading the documents (15 `tune`, 35
  `test`; 12 Arabic or mixed, 4 of them in `tune`). Keys list one document, or several when the
  knowledge base holds near-duplicates (q14, q46). `spares.jsonl` holds 6 replacements.
- The checker reads `check/queries.jsonl` (ID and text, spares included, shuffled with a fixed
  seed) and the 698 documents copied to `.cache/kb/documents/`; `check/BRIEF.md` is its brief.
- **Agreement rule:** a query is kept when the checker's documents include at least one key
  document. A disagreed query is replaced by the next agreed spare in the same split slot; the
  replaced query and both answers stay in `check/agreement.json`. Fewer than 50 agreed: `make
  query-agree` fails and says so. It never edits a key to match the checker.
- `evals/retrieval/split.csv` is written only by `make query-agree`, because `make check` fails on
  an unfrozen split file and `make freeze` writes `evals/splits/`, which this build may not touch.
- `test_every_query_agreed_by_checker` is skipped, with that reason, until `check/answers.jsonl`
  exists, the same way the ci12 replay test waited for its recording.

**What would change it.** If the checker disagrees on a tuning query, the replacement joins the
tuning set and the retriever tuning (decision 141) is rerun before the test numbers are reported.

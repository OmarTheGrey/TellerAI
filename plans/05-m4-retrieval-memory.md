# M4 Retrieval and Memory Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A retriever chosen by measurement on 50 independently checked queries, document intake with a reviewed list, three kinds of memory with write and expiry rules, and citations on every policy claim.

**Architecture:** Four retrievers share one interface and file-based indexes, so benchmark runs need no database. Customer memory lives in Postgres under row-level security. The reviewed-document list is a manifest of content hashes that the gate will rely on in Plan 07.

**Tech Stack:** `rank-bm25`, OpenRouter embeddings (`baai/bge-m3`) and a cheap-role rerank call (owner's decision, superseding the local models first planned here; decision 141), Postgres row-level security.

**Spec:** `spec/02-milestones.md` (M4), `spec/01-contracts.md` sections 5, 8, 9, `HANDOFF.md` "Memory and retrieval".

## Before you start

Expand each task into steps in this file first, commit the expanded plan, then execute.

## Global Constraints

Those in `plans/README.md`, plus:

- 50 queries, each kept only if the `query-checker` agent's independent answer agrees; 15 for tuning, 35 for testing; at least 10 Arabic or mixed.
- Report on the 35 only: recall at 1, 5 and 10, mean reciprocal rank, 95th-percentile latency, cost per 1,000 queries, each with an interval.
- Pick the cheapest retriever whose recall at 5 is within the interval of the best.
- Embedding and reranker models are downloaded when the image is built. Nothing is fetched at run time.
- The BM25 retriever's output format is frozen: the `traffic` recording replays against it.
- Expiry: conversation state 30 days, customer memory 90 days, lessons 60 days without use.
- Customer memory is written only after verification, from confirmed facts. Nothing copied from a customer or a document becomes a lesson.
- This plan changes what the agent sends a model: re-record `ci12` and `e2e` last, then `make ci-push`.

## Review Focus

1. **An Arabic query against English documents:** expected: the dense and hybrid retrievers still find the right document; the report shows Arabic recall separately. Task 2.
2. **A query that matches nothing:** expected: an empty list, and the agent says it doesn't know; no made-up citation. Tasks 2 and 6.
3. **A document added twice, or with the same ID as a benchmark document:** expected: refused with a clear message; a reviewed document is never silently replaced. Task 4.
4. **Memory read exactly at the expiry time, or with the clock moved:** expected: expired rows are never returned. Task 5.
5. **A customer asks to be forgotten:** expected: their memory rows are deleted on request. Task 5.

## Interfaces

**Consumes:** `build_server` (`search_policy` moves to the chosen retriever), `TellerTauAgent` (host-side search), `Session`, `Fact`, `Citation`, `redact`, `run_experiment`, `evals.judge`, `evals/freeze.py`.

**Produces:**

| Name | Signature |
| --- | --- |
| `teller.knowledge.retrievers.Hit` | `doc_id`, `passage`, `span`, `score`, `reviewed` |
| `teller.knowledge.retrievers.Retriever` (protocol) | `search(query: str, k: int) -> list[Hit]` |
| `teller.knowledge.retrievers.get_retriever(name: Literal["bm25", "dense", "hybrid", "hybrid_rerank"]) -> Retriever` | |
| `teller.knowledge.ingest.build_indexes() -> None` | Writes under `.cache/kb/` |
| `teller.knowledge.ingest.add_document(path: Path) -> str` | Returns the new document ID; marks it unreviewed |
| `teller.knowledge.manifest.Manifest` | `is_reviewed(doc_id) -> bool`, `mark_reviewed(doc_id, actor)`, `hash_of(doc_id) -> str` |
| `teller.memory.customer.CustomerMemory(conn)` | `remember(customer_id, key, value, *, verified: bool)`, `recall(customer_id) -> dict`, `forget(customer_id)` |
| `teller.memory.lessons.LessonStore(conn)` | `add(lesson: Lesson, *, source: Literal["improver"])`, `active(request_type: str, limit: int = 3) -> list[Lesson]`, `touch(lesson_id)` |
| `teller.memory.exemplars.ExemplarStore(conn)` | `add(exemplar)`, `for_request(request_type: str, limit: int = 2) -> list[Exemplar]` |
| `evals.citations.check_citations(transcript: dict) -> list[CitationProblem]` | Exists, retrieved in this conversation, supported (if the judge question is in use) |
| Settings | `retriever` in `Settings`, default the chosen one |
| Make targets | `kb-add FILE=`, `retrieval-eval`, `query-check` |

## Tasks

| # | Task | From | Files | Tests that prove it |
| --- | --- | --- | --- | --- |
| 1 | Query set with independent check | WP 4.1 | `evals/retrieval/queries.jsonl`, `check/queries.jsonl`, `check/answers.jsonl`; `evals/retrieval/build.py`; `tests/evals/test_queries.py` | `test_50_queries`, `test_every_query_agreed_by_checker`, `test_split_15_and_35`, `test_at_least_10_arabic_or_mixed`, `test_check_file_has_no_answer_key`; split frozen |
| 2 | Four retrievers | WP 4.2 | `src/teller/knowledge/retrievers.py`, `ingest.py`; `docker/` model download step; `tests/knowledge/test_retrievers.py` | `test_same_interface_for_all_four`, `test_no_match_returns_empty`, `test_hit_span_opens_the_passage`, `test_bm25_output_format_unchanged`, `test_no_network_at_run_time` |
| 3 | Experiment and choice | WP 4.2, 4.3 | `evals/retrieval/run.py`; `results/retrieval/<retriever>.json`; `docs/decisions/005-retriever.md` | Four result files in the shape of contracts section 10, with `n_queries: 35`; the record names the choice and the rule that made it |
| 4 | Document intake | WP 4.4 | `src/teller/knowledge/manifest.py`, `manifest.json`; `ops/sql/00N_kb.sql`; `tests/knowledge/test_intake.py` | `test_698_start_reviewed`, `test_added_document_is_unreviewed_and_searchable`, `test_duplicate_id_refused`, `test_review_adds_hash`, `test_hits_carry_reviewed_flag` |
| 5 | Memory stores | WP 4.5 | `src/teller/memory/customer.py`, `lessons.py`, `exemplars.py`; `ops/sql/00N_memory.sql`; `tests/memory/test_customer.py`, `test_lessons_store.py`, `test_rls.sql` | `test_no_write_before_verification`, `test_expired_row_not_returned`, `test_expiry_boundary`, `test_forget_deletes_rows`, `test_lesson_expires_60_days_after_last_use`, `test_lesson_source_must_be_improver`; the SQL test signs in as one customer and reads zero rows of another |
| 6 | Citations | WP 4.6 | `src/teller/core/citations.py`; `evals/citations.py`; `tests/evals/test_citations.py` | `test_reply_markers_match_citation_data`, `test_unknown_document_is_a_problem`, `test_document_not_retrieved_is_a_problem`, `test_no_policy_found_says_dont_know` |
| 7 | Hosts use the chosen retriever | WP 4.7 | `src/teller/hosts/tau.py`, `mcp_server/server.py`; `tests/hosts/test_tau_search.py` | `test_search_answered_by_host_not_benchmark`, `test_old_profile_still_uses_bm25` |
| 8 | Decision records, re-record, CI | WP 4.8 | `docs/decisions/006-memory.md`; `simulator/recordings/ci12.jsonl.gz`, `e2e.jsonl.gz`; `docs/evidence/ci/M4.json` | 005 and 006 link result files; `make check` and `make record-check` pass |

**Paid runs:** row `rerecord_small`; a reranker line only if the reranker is a model call.

## Expanded steps (written when M4 opened, parallel build on `build/par-m4`)

This build runs in a parallel worktree with no subagents and no paid calls (decisions 140 to 149
record every choice). Anything that needs the `query-checker` agent, a paid model or the merged M3
stack is built and tested, then left for the orchestrator.

### Task 1: Query set with independent check
- [x] Write `tests/evals/test_queries.py`: `test_50_queries`, `test_split_15_and_35`,
  `test_at_least_10_arabic_or_mixed`, `test_check_file_has_no_answer_key`,
  `test_every_query_agreed_by_checker` (skipped, with the reason, until `check/answers.jsonl`
  exists), plus tests of the agreement rule on sample answers. Run: fails (no files).
- [x] Write `evals/retrieval/queries.jsonl` (50 queries: 15 `tune`, 35 `test`, 12 Arabic or mixed,
  each with `gold` document IDs read from the documents) and `evals/retrieval/spares.jsonl` (6
  replacements).
- [x] `evals/retrieval/build.py`: `prepare` writes `check/queries.jsonl` (ID and text only, shuffled
  with a fixed seed, spares included); `agree` reads `check/answers.jsonl`, writes
  `check/agreement.json`, swaps a disagreed query for an agreed spare of the same split, then
  writes `evals/retrieval/split.csv` for `make freeze`. Make targets `query-prepare`, `query-check`
  (prints the agent brief; the agent runs from the orchestrator), `query-agree`.
- [x] Run the tests, `make check`, commit.

### Task 2: Four retrievers
- [x] `tests/knowledge/test_retrievers.py`: the five named tests, on a small corpus with a fake
  embedder and reranker so `make check` stays fast; plus one test that loads the baked models with
  the network disabled (skipped with its reason when the image lacks them).
- [x] `src/teller/knowledge/corpus.py` (documents and passages with spans), `retrievers.py` (`Hit`,
  `Retriever`, `get_retriever`, BM25 exactly as the benchmark scores it, dense, reciprocal-rank
  hybrid, hybrid plus cross-encoder reranker), `ingest.py` (`build_indexes`, cache under
  `.cache/kb/` keyed by corpus and model).
- [x] `fastembed` (ONNX runtime, no torch) for the local models; model files downloaded by a
  `docker/dev.Dockerfile` stage into `/opt/models`, read with `local_files_only` and
  `HF_HUB_OFFLINE=1`. Models chosen on the 15 tuning queries.
- [x] Run, `make check`, commit.

### Task 3: Experiment and choice
- [x] `tests/evals/test_retrieval_run.py`: metrics (recall at k as "any gold document in the top
  k", MRR, p95), bootstrap intervals with a fixed seed, result shape of contracts section 10,
  the selection rule.
- [x] `evals/retrieval/run.py` (`make retrieval-eval`, `make retrieval-tune`): tune on the 15,
  report on the 35, Arabic recall separately, write `results/retrieval/<retriever>.json` and
  `results/retrieval/choice.json`; `docs/decisions/005-retriever.md`; claims in
  `evals/claims.yaml`. Results are marked provisional until the checker agrees.

### Task 4: Document intake
- [x] `tests/knowledge/test_intake.py`: the five named tests plus same-content refusal and a
  changed document losing its review.
- [x] `src/teller/knowledge/manifest.py` and `manifest.json` (698 benchmark documents reviewed, by
  hash); `ingest.add_document`; `knowledge/added/` for added documents; `make kb-add FILE=`,
  `make kb-review DOC= ACTOR=`; `ops/sql/002_kb.sql` (`app.kb_documents`).

### Task 5: Memory stores
- [x] `tests/memory/test_customer.py`, `test_lessons_store.py`, `test_exemplars.py`: rules that need
  no database run in `make check`; the database tests run against a throwaway Postgres in
  `make memory-test` (no host port), which also runs `tests/memory/test_rls.sql`.
- [x] `ops/sql/003_memory.sql` (roles, `app.customer_memory` with forced row-level security,
  `app.lessons`, `app.exemplars`, `app.purge_expired`), `src/teller/memory/{customer,lessons,
  exemplars,expiry}.py` with a replaceable clock.

### Task 6: Citations
- [x] `tests/evals/test_citations.py`, `tests/core/test_citations.py`: the four named tests.
- [x] `src/teller/core/citations.py` (markers to `Citation` data with spans, unknown or unretrieved
  markers reported), reply payload carries citations; `evals/citations.py` (`check_citations`).

### Task 7: Hosts use the chosen retriever
- [x] `tests/hosts/test_tau_search.py`: the two named tests plus mixed search and bank calls.
- [x] `Settings.retriever`; the bank server's `search_policy` through `get_retriever`; the benchmark
  host answers `search_policy` itself unless the run's profile is `bm25 (KB_search)` (the ci12
  recording), and reports host searches on the reply's `raw_data` so citation checks see them.

### Task 8: Decision records, report
- [x] `docs/decisions/005-retriever.md`, `006-memory.md`, 140 to 149 as needed; PROGRESS; the
  parallel report. Re-recording `ci12`/`e2e` and `make ci-push` are paid or remote: left for the
  orchestrator.

### Amendment: retrieval models through OpenRouter (owner's decision, after the first build)
- [x] Remove the local models (fastembed, the image stages, the bank server's 3g limit); the lock
  returns to its pre-M4 state.
- [x] `teller/knowledge/embeddings.py` (OpenRouter `/embeddings`, model from config, refuses with no
  key outside recorded mode), `teller/knowledge/rerank.py` (one cheap-role call, `prompts/v003/
  rerank.md`), the committed float16 index (`make kb-index`, paid, row `kb_index`;
  `make kb-index-estimate`).
- [x] Recorded mode serves `/v1/embeddings` (replay app, recording proxy, key fields); tests with
  scripted HTTP fakes (`tests/knowledge/test_model_backed.py`).
- [x] `make retrieval-eval` (paid, row `retrieval_eval`) records through the proxy and reports cost
  per 1,000 queries from usage; `make retrieval-replay` reruns it unpaid; tune and calibrate paid.
- [x] Decisions 005, 141, 144 rewritten; BM25 rerun unpaid. Paid steps left to the orchestrator.

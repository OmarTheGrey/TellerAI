# 142: `search_policy`'s answer, empty results, and search in the benchmark host

**Context.** WP 4.2 freezes the BM25 retriever's output format because the `traffic` recording
replays against it; WP 4.7 has the benchmark host answer searches itself from M4 (contracts
section 5). Hits carry a reviewed flag and a passage span (section 9).

**Decision.**

- **One answer shape for every retriever:** `search_policy` returns the JSON list it returned before
  M4, `{id, title, score, content}` per document, best first, score rounded to 4 places, the whole
  document as content. The span and reviewed flag stay on the `Hit` objects for code (the gate in
  plan 07, citations); they are not added to what the model sees, so the shape the recordings were
  made with doesn't change. `teller.knowledge.search.search_policy` is the one implementation; the
  bank server and the benchmark host both call it.
- **BM25 parity:** the BM25 retriever scores with the benchmark's own method (rank_bm25 over each
  document's lower-cased, whitespace-split content, in τ-bench's load order), so ranking, ties and
  scores match `KB_search` (`test_bm25_output_format_unchanged` compares both, and the bank server's
  answer, over the 698 documents). One deliberate difference: documents scoring 0, which share no
  word with the query, are dropped. Before, a query with no matching word returned 10 arbitrary
  documents; now it returns `[]`, which review focus 2 asks for. Only such queries answer
  differently.
- **An empty result reaches the model as `[]`.** The core's context builder used to render a search
  result through its document template, which turned an empty list into an empty string; it now
  shows an empty result as it came. Changing the template text would need a new prompt version;
  `[]` needs none, and no recorded conversation contains an empty search (KB_search always returned
  10 documents).
- **Search in the benchmark host.** `TellerTauAgent` answers `search_policy` calls itself with the
  configured retriever and resumes the core; when the same step also has bank calls, only those go
  to the benchmark and the search answers join their results. Each search is recorded on the next
  reply's `raw_data` as `teller_search` (query, k, retriever, document IDs): no model sees
  `raw_data`, and the citation checks need it (decision 143). A run sets the retriever from
  `ExperimentSpec.retriever`, else `Settings.retriever` (`TELLER_RETRIEVER`, else `limits.yaml`).
- **Old recordings.** A profile whose retriever is `bm25 (KB_search)`, or that has none, maps to
  `kb_search`: the host hands searches to the benchmark's KB_search as before, so the `ci12` set
  replays unchanged. `make record SET=ci12` now records with the configured retriever; that
  re-recording is paid and left to the orchestrator.

**What would change it.** A web-app need for spans in the model-visible answer (then a new prompt
version and a re-recording); a retriever whose scores don't fit 4 decimal places.

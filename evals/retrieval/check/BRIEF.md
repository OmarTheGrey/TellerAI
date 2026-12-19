# Brief for the query-checker agent

Dispatch the `query-checker` agent (`.claude/agents/query-checker.md`) with this brief after
`make query-check`, which writes the queries and copies the knowledge base to the host.

- **Read:** `evals/retrieval/check/queries.jsonl`, one query per line (`id`, `text`). Some are in
  Arabic or mix Arabic and English; the documents are in English.
- **Knowledge base:** the 698 policy documents, one JSON file each (`id`, `title`, `content`), in
  `.cache/kb/documents/`. Search them with Grep and Glob, and read the candidates.
- **Answer:** for each query, the documents that answer it, best first. List only documents you
  read and judged to answer the question; usually one or two.
- **Write:** `evals/retrieval/check/answers.jsonl`, one line per query:
  `{"id": "<query id>", "doc_ids": ["<document id>", ...], "reason": "<one sentence>"}`.
  Write nothing else, anywhere.
- **Don't open** `evals/retrieval/queries.jsonl`, `evals/retrieval/spares.jsonl`,
  `evals/retrieval/check/agreement.json`, `results/retrieval/`, `tests/` or `docs/`: they hold the
  answer key or results derived from it.

Afterwards the orchestrator runs `make query-agree`, then `make freeze`, then
`make retrieval-eval` (all unpaid).

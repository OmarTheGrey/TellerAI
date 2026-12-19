# 005: Which retriever?

**Status: open until two paid steps run.** The model-backed retrievers need the document index
embedded (`make kb-index`) and the experiment run (`make retrieval-eval`); both are paid and left
to the orchestrator. Until then `limits.yaml` `retrieval.default` is `bm25`, the only retriever
measured, and the only one that needs no key. The 50 queries are also not yet checked by the
`query-checker` agent (decision 140), so every number here is provisional.

**Context.** HANDOFF "Retrieval experiment": four retrievers measured on 35 test queries (at least
10 of the 50 in Arabic or mixed language) with intervals; pick the cheapest whose recall at 5 is
within the interval of the best. Contracts section 5 adds that from M4 the benchmark host answers
`search_policy` itself with this retriever. The owner decided that M4 uses no local models:
embeddings and reranking go through OpenRouter like every other model call (decision 141), so
the retrievers now differ in money as well as in quality.

**Options.**

| Retriever | Model calls per search | Cost basis |
| --- | --- | --- |
| BM25 | none | $0 |
| Dense | one query embedding, `baai/bge-m3` | about 30 tokens at $0.01 a million: well under $0.001 per 1,000 queries |
| Hybrid | the same embedding, fused with BM25 | as dense |
| Hybrid + reranker | the embedding plus one cheap-role call ranking 10 candidates | about 2,500 input tokens and up to 512 output: roughly $0.3 to $0.7 per 1,000 queries |

The cost estimates come from token counts and `pricing.yaml`. `make retrieval-eval` replaces them
with each query's real cost from the responses' usage.

**Evidence so far.** BM25 on the 35 test queries (`results/retrieval/bm25.json`, claim
`m4.retrieval.bm25`; 95% intervals from 10,000 resamples of the queries, seed 300): recall at 5
0.69 [0.54, 0.83], recall at 1 0.43 [0.26, 0.60], MRR 0.55 [0.41, 0.69], $0 per 1,000 queries. On
the 8 Arabic or mixed test queries its recall at 5 is 0.12 [0.00, 0.38]: it can't match an Arabic
query to English documents.

**Decision rule, fixed before the paid run.** `results/retrieval/choice.json`, written by
`make retrieval-eval`: take the best recall at 5 and its interval; of the retrievers whose recall
at 5 is within it, choose the lowest cost per 1,000 queries; a tie in dollars goes to less work per
search (BM25, dense, hybrid, reranked hybrid), then to measured time. Then set
`retrieval.default` to the choice, and record the table and the choice here.

**What would change it.** The paid experiment; the checked query set giving a different best
interval; rerank prices on OpenRouter moving enough to change the order.

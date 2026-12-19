# 005: Which retriever?

**Status: provisional.** The 50 queries have not yet been checked by the `query-checker` agent
(decision 140); the numbers below are on the 35 test queries as written. After the check,
`make query-agree`, `make freeze` and `make retrieval-eval` (all unpaid) replace them, and this
record is updated if the choice changes.

**Context.** HANDOFF "Retrieval experiment": four retrievers measured on 35 test queries (at least
10 of the 50 in Arabic or mixed language) with intervals; pick the cheapest whose recall at 5 is
within the interval of the best. Contracts section 5 adds that from M4 the benchmark host answers
`search_policy` itself with this retriever over the same 698 documents.

**Options.** BM25 (the benchmark's own scoring); dense, with a local multilingual embedding model
over passages; hybrid, reciprocal-rank fusion of the two; hybrid plus a local cross-encoder
reranker. All run locally from files baked into the image, so none costs money per query.

**Evidence.** `results/retrieval/<retriever>.json` (35 test queries; 95% intervals from 10,000
resamples of the queries, seed 300; claims `m4.retrieval.*`), `results/retrieval/choice.json`, and
the tuning on the 15 tuning queries only, `results/retrieval/tuning.json` and
`results/retrieval/calibration.json` (decision 141).

| Retriever | Recall@1 | Recall@5 | Recall@10 | MRR | p95 latency | Recall@5, 8 Arabic or mixed |
| --- | --- | --- | --- | --- | --- | --- |
| BM25 | 0.43 [0.26, 0.60] | 0.69 [0.54, 0.83] | 0.69 [0.54, 0.83] | 0.55 [0.41, 0.69] | 2.0 ms | 0.12 [0.00, 0.38] |
| Dense | 0.86 [0.74, 0.97] | 0.91 [0.80, 1.00] | 0.94 [0.86, 1.00] | 0.88 [0.78, 0.97] | 88 ms | 0.75 [0.38, 1.00] |
| Hybrid | 0.71 [0.57, 0.86] | 0.83 [0.69, 0.94] | 0.91 [0.80, 1.00] | 0.76 [0.63, 0.89] | 101 ms | 0.50 [0.12, 0.88] |
| Hybrid + reranker | 0.86 [0.74, 0.97] | 0.91 [0.80, 1.00] | 0.91 [0.80, 1.00] | 0.89 [0.77, 0.97] | 2,816 ms | 0.75 [0.38, 1.00] |

Cost per 1,000 queries is $0 for all four (local models, no paid call). A search takes on average
about 1 ms, 64 ms, 61 ms and 2.1 s of wall time (`compute_seconds_per_1000`, one process in the dev
container on the build machine). Dense and hybrid are within timing noise of each other: on an
earlier run of the same code dense timed faster, on this one hybrid did.

**Decision.** **Dense** (`sentence-transformers/paraphrase-multilingual-mpnet-base-v2` over passages
of at most 900 characters; no-match below cosine 0.5). The best recall at 5 is the reranked
hybrid's, 0.91 [0.80, 1.00]; dense, hybrid and the reranked hybrid are within that interval; all
cost $0. The tie goes to the one that does the least work per search: dense embeds the query and
scans the passages, hybrid does that plus BM25, the reranked hybrid does that plus a cross-encoder
pass. The first version of the rule broke the tie on measured time, which picked dense on one run
and hybrid on the next; decision 141 records the change. BM25 is outside the interval: it can't
match an Arabic query to English documents (one of eight, a query with English words in it).
`limits.yaml` `retrieval.default` is `dense`; `TELLER_RETRIEVER` overrides it.

- The bank server's `search_policy` and the benchmark host use it. Recordings made before M4 keep
  the benchmark's KB_search (decision 142).
- On this set fusing BM25's ranking into dense's made it worse: the hybrid missed q21, q43 and q44
  at 5, which dense found (the per-query rankings are in the result files). Why was not
  investigated further, since the rule already picks dense.

**What would change it.** The checked query set giving a different best interval; a paid embedding
or reranker model (not tried: no paid call was allowed in this build); latency limits in the web
app that the dense model can't meet on the target machine.

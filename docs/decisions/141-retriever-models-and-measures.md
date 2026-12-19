# 141: Retrieval models through OpenRouter, the committed index, and how retrieval is measured

**Context.** WP 4.2 asks for four retrievers behind one interface: BM25, dense, hybrid, and hybrid
with a reranker. A first version of M4 ran a local embedding model and a local cross-encoder,
baked into the images. The owner then decided that M4 uses no local models: embeddings and
reranking go through OpenRouter, like every other model call, with their spend on the budget
ledger. This record replaces the first version; the local models, their image stages and the bank
server's memory increase are gone.

**Decisions.**

- **Embeddings:** `baai/bge-m3` on OpenRouter's embeddings endpoint (OpenAI-compatible).
  It is multilingual, Arabic included, and costs $0.01 per million tokens. The model ID and URL
  are in `limits.yaml` `retrieval` and reach code through `Settings.embedding_model`
  (`teller/knowledge/embeddings.py`).
- **The index is embedded once and committed.**
  - `make kb-index` (paid, row `kb_index`) embeds the passages that
    `src/teller/knowledge/index/baai_bge_m3.npz` lacks, and writes them as float16, compressed,
    keyed by passage text.
  - It first estimates the cost from length: 2,108 passages, 923,663 characters, about 308,000
    tokens at 3 characters a token. That is about $0.003, or $0.006 with a margin of 2
    (`make kb-index-estimate`).
  - It reserves the estimate through `budget.py`, records the cost the responses report, and
    releases the rest.
  - A search then needs only its query's embedding. `load_index` refuses when passages are
    missing, rather than searching part of the corpus. A document added with `make kb-add` is
    searchable by BM25 at once, and by the dense retrievers after `make kb-index`.
- **Rerank:** one call per query to the cheap role (`Settings.model_for("cheap")`, DeepSeek V4.1
  Flash) through the shared `LiteLLMClient`.
  - The call carries the instructions in `prompts/v003/rerank.md` (a new version; v002 is
    unchanged) and the top 10 fused candidates, labelled `c1` to `c10`, each with up to 600
    characters of its best passage.
  - The model answers `{"ranking": [...]}` with only the candidates that help. An empty ranking
    means no match.
  - A reply that isn't a ranking raises `RerankFailed`; it is never replaced by another order.
- **Recorded mode.** The replay endpoint (`teller/recorded/app.py`) and the recording proxy
  (`evals/record.py`) serve `/v1/embeddings` the way they serve chat: keyed by the request (the
  key now also covers `input`, `encoding_format` and `dimensions`, which chat requests never
  carry, so existing keys are unchanged), and a miss is an error, never a live call.
  - `make retrieval-eval` records every embedding and rerank call in
    `simulator/recordings/retrieval.jsonl.gz`, so `make retrieval-replay` reruns it with no key.
  - `make record SET=ci12` also records the host's query embeddings.
- **No key.** With no key and not in recorded mode, the dense, hybrid and hybrid_rerank retrievers
  raise `EmbeddingsUnavailable`, which names the fix (a key, recorded mode, or `bm25`); they never
  answer with another retriever.
  - The benchmark host turns that into a structured tool error, and so does the bank server.
  - Nothing at start-up needs the key: the bank server warms up only BM25, and the runner's
    pre-flight check runs only when a run starts.
- **The bank server searches with BM25.** It sits on the back network, which has no route out, so
  it can't reach OpenRouter for a query embedding. `docker-compose.yml` sets `TELLER_RETRIEVER=bm25`
  for it. Hosts that answer `search_policy` themselves use the chosen retriever: the benchmark host
  from M4, and the web host in M9.
- **Thresholds.** `dense_min_score` is 0.35, a placeholder until `make retrieval-calibrate`
  (paid). That run compares the key documents' cosines on the 15 tuning queries with the top
  cosines for six queries nothing answers. The hybrid answers nothing when its dense side finds
  nothing above the threshold, because BM25 alone matches common words such as "the".
- **Measures** (`evals/retrieval/run.py`).
  - Recall at k is 1 when any key document is in the top k.
  - Intervals come from 10,000 resamples of the queries, seed 300.
  - **Cost** is each query's embedding and rerank calls by their responses' usage: OpenRouter's
    billed `usage.cost`, else tokens at the `pricing.yaml` price. It is reported per 1,000 queries
    with an interval. A replay reports the same cost, because the recording keeps the responses.
  - **Latency** is real only in a live run; the result files say which.
  - Ties in cost go to less work per search, then to measured time. Measured time alone flipped
    between dense and hybrid from run to run in the first version.
- **Tests** use scripted HTTP and model fakes only (`tests/knowledge/test_model_backed.py`).
  `tests/conftest.py` sets `TELLER_RETRIEVER=bm25` unless a test sets it.

**What would change it.** Calibration showing that bge-m3 can't separate the probes from the keys,
which would make "no match" rest on the reranker alone. OpenRouter retiring the model or changing
its price. The checked query set (decision 140).

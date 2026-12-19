# 141: Retrieval models, passages, thresholds and how they are measured

**Context.** WP 4.2: four retrievers behind one interface, tuned on the 15 tuning queries, models
chosen there and baked into the image, nothing fetched at run time, no paid call in this build.

**Decisions.**

- **Runtime.** fastembed 0.10.0 on ONNX Runtime: the same multilingual models as
  sentence-transformers without torch, so the image grows by the model files only. Loading uses
  `local_files_only=True` with the hub offline (`teller/knowledge/models.py`).
- **Candidates, all local and Apache-licensed:** embeddings
  `paraphrase-multilingual-MiniLM-L12-v2` (quantized, 0.22 GB) and
  `paraphrase-multilingual-mpnet-base-v2` (1.0 GB); rerankers `BAAI/bge-reranker-v2-m3-int8`
  (multilingual, 0.57 GB) and `Xenova/ms-marco-MiniLM-L-12-v2` (English). Larger models
  (multilingual-e5-large, Qwen3 embeddings, 2.2 GB and more) were left out for image size and CPU
  latency; `jina-reranker-v2` for its non-commercial licence.
- **Tuning** (`make retrieval-tune`, `results/retrieval/tuning.json`, 15 tuning queries only): mpnet
  reached recall at 5 of 1.00 dense and in every hybrid, Arabic included; MiniLM 0.80 dense and 0.93
  hybrid, missing Arabic q14. Passage length (600 or 900 characters) and fusion depth and constant
  (20 or 50; 60 or 20) changed nothing at 5; 900 was kept (fewer passages). bge-m3 reranking 10
  candidates matched 20 with half the latency; ms-marco missed Arabic q11. Chosen: mpnet, passages
  up to 900 characters cut at headings then paragraphs, fusion depth 50 and constant 60, bge-m3
  int8 over the top 10.
- **No match** (review focus 2; `make retrieval-calibrate`, `results/retrieval/calibration.json`):
  over the tuning queries the key document's dense cosine was at least 0.59 and its reranker logit
  at least -0.45; over six queries nothing answers (gibberish, weather, a recipe, football, a
  question about France in Arabic) the top cosine was at most 0.49 and the top logit at most -7.96.
  Thresholds: cosine 0.5, logit -4.0. BM25 returns nothing when no query word is in any document.
  The hybrid returns nothing when the dense side finds nothing above its threshold, because BM25
  alone still matches common words such as "the".
- **Measures** (`evals/retrieval/run.py`). A key may list near-duplicate documents; recall at k is 1
  when any key document is in the top k, and the reciprocal rank uses the first one found.
  Intervals: 10,000 resamples of the queries, seed 300, 2.5th and 97.5th percentiles. Latency: wall
  time of one `search` after a warm-up. Money cost: $0 for all four, as no call is paid; compute is
  reported as wall-clock seconds per 1,000 queries. Arabic and mixed queries are also reported on
  their own.
- **Ties in cost.** The first version broke a tie in dollars on measured wall time. Two runs of the
  same code chose differently (dense, then hybrid), because their times are within noise of each
  other. The tie now goes to the retriever that does the least work per search, an order that
  holds by construction (each does the previous one's work and more: BM25, dense, hybrid,
  reranked hybrid), then to measured time. Recall at 5 was identical in both runs, so the change
  touches only the tie.
- **Tests** never load the 1 GB model by accident: `tests/conftest.py` sets `TELLER_RETRIEVER=bm25`
  unless a test sets it; the retriever tests use stand-in models, and one test loads the baked
  models offline when the image has them.

**What would change it.** A larger or paid model allowed by the budget; the checked query set
(decision 140) disagreeing with the tuning set enough to change the models.

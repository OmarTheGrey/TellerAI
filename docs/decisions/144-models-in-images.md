# 144: Baking the retrieval models into images, from a parallel worktree

**Context.** Contracts section 9: the dense and reranker models run locally, are downloaded when the
image is built, and need no network or key afterwards. M4 was built in a parallel worktree while
other milestones were built in others, all sharing the Docker image tags `teller-dev` and
`teller-mcp-bank`.

**Decision.**

- `docker/dev.Dockerfile` gains a last stage that downloads the configured models into
  `/opt/models` with fastembed in a throwaway virtual environment, and sets `TELLER_MODEL_DIR`. The
  names are an `ARG` that `tests/knowledge/test_retrievers.py` checks against `limits.yaml`.
  Loading uses `local_files_only=True` with the hub offline; a missing model raises `ModelMissing`,
  which says to rebuild the image, and never downloads.
- This build did **not** rebuild the shared `teller-dev` tag: that would have replaced the image
  other worktrees were using, including changes of theirs not yet merged. `make models-image-check`
  builds the same Dockerfile under the tag `teller-dev-models-check` and lists the baked models with
  the network off. Until `teller-dev` is rebuilt after the merge, `test_baked_models_run_offline`
  is skipped with that reason, and the tuning and the experiment loaded the same model files from
  `.cache/models/` (`make models-fetch`, `TELLER_MODEL_DIR`), which is what the image stage
  downloads.
- **The bank server.** With the default retriever (dense, decision 005) the bank server needs the
  model files and the dense index in its image. `mcp_server/Dockerfile` downloads the models in its
  build stage and builds the dense index at image build, so the read-only container never embeds
  at start. `make models-image-check` built it under the tag `teller-mcp-bank-models-check` and ran
  three searches in it with no network, a read-only disk and a 3 GB limit: the Arabic and English
  "freeze my debit card" queries both found the freezing procedure first, gibberish found nothing,
  and the process peaked at about 2.1 GB resident (`results/retrieval/image_check.txt`). The 1 GB
  limit in `docker-compose.yml` is therefore raised to 3 GB. A bank server whose image lacks the
  models answers `search_policy` with a structured `UPSTREAM` error that names the fix.
- fastembed 0.10.0 needs `tokenizers` below 1.0, so the lock moved `tokenizers` from 1.0.0 to
  0.23.3; `make check` passes with it.

**What would change it.** Separate image tags per worktree; a model too large for the bank server's
memory limit (then the bank server keeps BM25 and the benchmark host alone uses the chosen
retriever).

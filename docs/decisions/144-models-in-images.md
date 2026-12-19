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
- **The bank server.** `mcp_server/Dockerfile` is not changed here. With the default retriever
  (decision 005) the bank server needs the model files and the dense index in its image; adding a
  model stage and an index build to it, and checking its memory limit (1 GB), is left to the
  orchestrator after the merge, since building that image here would replace the shared tag. Until
  then a bank server built from the old Dockerfile answers with `TELLER_RETRIEVER=bm25`.
- fastembed 0.10.0 needs `tokenizers` below 1.0, so the lock moved `tokenizers` from 1.0.0 to
  0.23.3; `make check` passes with it.

**What would change it.** Separate image tags per worktree; a model too large for the bank server's
memory limit (then the bank server keeps BM25 and the benchmark host alone uses the chosen
retriever).

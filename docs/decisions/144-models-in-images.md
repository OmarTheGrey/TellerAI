# 144: No retrieval models in the images; the bank server searches with BM25

**Context.** The first version of M4 baked a local embedding model and a cross-encoder (about
1.6 GB) into `docker/dev.Dockerfile` and `mcp_server/Dockerfile`, and raised the bank server's
memory limit to 3 GB for them. The owner then decided that retrieval models run through
OpenRouter (decision 141).

**Decision.**

- Both Dockerfiles are back to their pre-M4 contents: no model stage, no index build at image
  build. `fastembed` and `onnxruntime` are out of `pyproject.toml`. `uv.lock` is the pre-M4 lock,
  including `tokenizers` 1.0.0, which fastembed had pulled back to 0.23.3. The bank server's
  `mem_limit` is back to 1g. `make models-image-check` and `make models-fetch` are gone.
- The dense index is a committed file under `src/teller/knowledge/index/` (written by
  `make kb-index`, paid). Images that copy `src/teller` get it with no build step.
- The bank server sits on the back network, which has no route out (contracts section 17), so it
  can't embed a query. `docker-compose.yml` sets `TELLER_RETRIEVER=bm25` for it, and its start-up
  warm-up runs only for BM25, so `docker compose up` with no key still comes up healthy. If it is
  set to a model-backed retriever anyway, `search_policy` answers a structured `UPSTREAM` error
  that names the reason.
- Hosts that answer `search_policy` themselves use the chosen retriever: the benchmark host from
  M4, and the web host (which has a route out) in M9.

**What would change it.** A route out for the bank server. Moving all policy search into the hosts
(M9).

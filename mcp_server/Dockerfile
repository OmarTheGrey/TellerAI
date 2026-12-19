# The bank server (compose service mcp-bank). Built from the repo root (docker-compose.yml).
# Same pinned bases and tau2-bench checkout as docker/dev.Dockerfile; dependencies from uv.lock.

# ghcr.io/astral-sh/uv:0.13.13 -> sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af
FROM ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af AS uv

# python:3.12.16-slim-bookworm -> sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
FROM python:3.12.16-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64 AS build
RUN apt-get update \
 && apt-get install -y --no-install-recommends git ca-certificates \
 && rm -rf /var/lib/apt/lists/*
COPY --from=uv /uv /usr/local/bin/
ARG TAU2_COMMIT=d92229001ad574251e4696545abcae1e74c3edaf
ARG TAU2_REPO=https://github.com/sierra-research/tau2-bench
RUN set -eu; d="/opt/tau2-bench/${TAU2_COMMIT}"; mkdir -p "$d"; cd "$d"; \
    git init -q; git remote add origin "$TAU2_REPO"; \
    git sparse-checkout set --cone src data/tau2/domains/banking_knowledge data/tau2/domains/mock \
      data/tau2/benchmarks data/tau2/judge_catalog data/tau2/task_subsets data/tau2/multilingual/en; \
    git fetch -q --depth 1 --filter=blob:none origin "$TAU2_COMMIT"; \
    git -c advice.detachedHead=false checkout -q FETCH_HEAD; \
    test "$(git rev-parse HEAD)" = "$TAU2_COMMIT"; rm -rf .git
ENV UV_PYTHON=/usr/local/bin/python3.12 UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/app/.venv \
    UV_LINK_MODE=copy
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project
# M4: the local retrieval models, downloaded here once (decisions 141 and 144); the names match
# docker/dev.Dockerfile and limits.yaml `retrieval`.
ARG TELLER_MODELS="sentence-transformers/paraphrase-multilingual-mpnet-base-v2 BAAI/bge-reranker-v2-m3-int8"
RUN /app/.venv/bin/python -c "import sys; from fastembed import TextEmbedding; from fastembed.rerank.cross_encoder import TextCrossEncoder; r = {m['model'] for m in TextCrossEncoder.list_supported_models()}; [(TextCrossEncoder if n in r else TextEmbedding)(n, cache_dir='/opt/models') for n in sys.argv[1:]]" ${TELLER_MODELS} \
 && chmod -R a+rX /opt/models

# python:3.12.16-slim-bookworm -> sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
FROM python:3.12.16-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
COPY --from=build /opt/tau2-bench /opt/tau2-bench
COPY --from=build /app/.venv /app/.venv
COPY src/teller /app/src/teller
COPY mcp_server /app/mcp_server
COPY ops/sql /app/ops/sql
COPY --from=build /opt/models /opt/models
ENV TAU2_DATA_DIR=/opt/tau2-bench/d92229001ad574251e4696545abcae1e74c3edaf/data \
    PYTHONPATH=/app/src:/app PYTHONDONTWRITEBYTECODE=1 PORT=8080 HOME=/tmp \
    TELLER_MODEL_DIR=/opt/models
# The dense index, built now so the read-only container never embeds at start (.cache/kb/).
RUN /app/.venv/bin/python -m teller.knowledge.ingest build && chmod -R a+rX /app/.cache
RUN useradd --system --uid 10001 --no-create-home bank
USER 10001
WORKDIR /app
HEALTHCHECK --interval=5s --timeout=5s --retries=24 --start-period=20s \
  CMD ["/app/.venv/bin/python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=3)"]
CMD ["/app/.venv/bin/python", "-m", "mcp_server.server"]

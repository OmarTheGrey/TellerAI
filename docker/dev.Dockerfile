# The dev image: every Python and Node command in this repo runs here, through make.
# Images are pinned by exact tag and digest; the digest comment records what the tag
# resolved to when it was pinned (2026-12-18).

# ghcr.io/astral-sh/uv:0.13.13 -> sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af
FROM ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af AS uv

# node:22.24.0-bookworm-slim -> sha256:bb1bfa8eeb0ecbb463fc52f1b689d147b73f53cc57ab6cf0d22eb27504e27070
FROM node:22.24.0-bookworm-slim@sha256:bb1bfa8eeb0ecbb463fc52f1b689d147b73f53cc57ab6cf0d22eb27504e27070 AS node

# python:3.12.16-slim-bookworm -> sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
FROM python:3.12.16-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

ARG PNPM_VERSION=12.27.0

# git: uv installs the benchmark from a pinned commit. ca-certificates: HTTPS for uv and pnpm.
RUN apt-get update \
 && apt-get install -y --no-install-recommends git ca-certificates \
 && rm -rf /var/lib/apt/lists/*

COPY --from=uv /uv /uvx /usr/local/bin/

# Node 22 from its own image (same Debian release, so the binary links against this libc).
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
 && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx \
 && ln -s ../lib/node_modules/corepack/dist/corepack.js /usr/local/bin/corepack

# pnpm through corepack, pinned and downloaded at build time so runs need no network.
ENV COREPACK_HOME=/opt/corepack \
    COREPACK_ENABLE_DOWNLOAD_PROMPT=0
RUN corepack enable pnpm \
 && corepack install --global pnpm@${PNPM_VERSION} \
 && pnpm --version

# uv uses the image's Python 3.12 only. The venv and cache live in named volumes
# (docker-compose.yml), on different filesystems, so uv copies instead of hard-linking.
ENV UV_PYTHON=/usr/local/bin/python3.12 \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/work/.venv \
    UV_CACHE_DIR=/root/.cache/uv \
    UV_LINK_MODE=copy \
    PYTHONDONTWRITEBYTECODE=1

# tau2-bench at its pinned commit, as a shallow, blobless, sparse checkout: the package source and
# the data banking_knowledge needs, not the repo's ~1 GB of other domains and results
# (docs/decisions/102-tau2-source.md). The commit is checked before anything is kept.
ARG TAU2_COMMIT=d92229001ad574251e4696545abcae1e74c3edaf
ARG TAU2_REPO=https://github.com/sierra-research/tau2-bench
RUN set -eu; d="/opt/tau2-bench/${TAU2_COMMIT}"; mkdir -p "$d"; cd "$d"; \
    git init -q; git remote add origin "$TAU2_REPO"; \
    git sparse-checkout set --cone src data/tau2/domains/banking_knowledge data/tau2/domains/mock \
      data/tau2/benchmarks data/tau2/judge_catalog data/tau2/task_subsets data/tau2/multilingual/en; \
    git fetch -q --depth 1 --filter=blob:none origin "$TAU2_COMMIT"; \
    git -c advice.detachedHead=false checkout -q FETCH_HEAD; \
    test "$(git rev-parse HEAD)" = "$TAU2_COMMIT"
ENV TAU2_DATA_DIR=/opt/tau2-bench/d92229001ad574251e4696545abcae1e74c3edaf/data

# Playwright with Chromium, pinned, for Grafana screenshots (M3 alert evidence) and the web app's
# browser tests (M9). Browsers and their system libraries are installed at build time.
ARG PLAYWRIGHT_VERSION=1.55.0
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/ms-playwright \
    NODE_PATH=/usr/local/lib/node_modules
RUN npm install -g "playwright@${PLAYWRIGHT_VERSION}" \
 && playwright install --with-deps chromium \
 && rm -rf /root/.npm /var/lib/apt/lists/*

WORKDIR /work

# M4: the local retrieval models (contracts section 9; decisions 005 and 141), downloaded once here
# into /opt/models so nothing is fetched at run time and the no-key start keeps working. fastembed
# lives only in a throwaway virtual environment for the download; the project's own pinned copy
# (uv.lock) loads the files with local_files_only. The names must match limits.yaml `retrieval`
# (tests/knowledge/test_retrievers.py checks it).
ARG FASTEMBED_VERSION=0.10.0
ARG TELLER_MODELS="sentence-transformers/paraphrase-multilingual-mpnet-base-v2 BAAI/bge-reranker-v2-m3-int8"
RUN set -eu; uv venv -q /tmp/fe; uv pip install -q --python /tmp/fe/bin/python "fastembed==${FASTEMBED_VERSION}"; \
    /tmp/fe/bin/python -c "import sys; from fastembed import TextEmbedding; from fastembed.rerank.cross_encoder import TextCrossEncoder; r = {m['model'] for m in TextCrossEncoder.list_supported_models()}; [(TextCrossEncoder if n in r else TextEmbedding)(n, cache_dir='/opt/models') for n in sys.argv[1:]]" ${TELLER_MODELS}; \
    rm -rf /tmp/fe /root/.cache/uv; chmod -R a+rX /opt/models
ENV TELLER_MODEL_DIR=/opt/models

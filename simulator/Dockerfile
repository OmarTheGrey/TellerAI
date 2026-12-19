# The simulator service (compose service simulator). Built from the repo root (docker-compose.yml).
# Same pinned bases, tau2-bench checkout and uv.lock as mcp_server/Dockerfile. The image holds the
# dependencies only; the repo's code, dev cases and recordings are mounted read-only at run time.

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
ENV UV_PYTHON=/usr/local/bin/python3.12 UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_LINK_MODE=copy
WORKDIR /build
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project

# python:3.12.16-slim-bookworm -> sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
FROM python:3.12.16-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
COPY --from=build /opt/tau2-bench /opt/tau2-bench
COPY --from=build /opt/venv /opt/venv
ENV TAU2_DATA_DIR=/opt/tau2-bench/d92229001ad574251e4696545abcae1e74c3edaf/data \
    PYTHONPATH=/app/src:/app PYTHONDONTWRITEBYTECODE=1 PORT=8080 HOME=/tmp \
    LITELLM_LOCAL_MODEL_COST_MAP=True MODEL_MODE=recorded
RUN useradd --system --uid 10002 --no-create-home sim
USER 10002
WORKDIR /app
CMD ["/opt/venv/bin/python", "-m", "simulator.serve"]

# The case author's kit image (spec/01-contracts.md section 10, "The vault"): the benchmark and the
# case validator, and no agent code. `make kit-image` builds it from a small context holding only
# pyproject.toml, uv.lock, the validator modules and the tool catalogue (never src/ or prompts/).
# The author's `make validate` runs it with no network.

# ghcr.io/astral-sh/uv:0.13.13 -> sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af
FROM ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af AS uv

# python:3.12.16-slim-bookworm -> sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
FROM python:3.12.16-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

RUN apt-get update \
 && apt-get install -y --no-install-recommends git ca-certificates \
 && rm -rf /var/lib/apt/lists/*
COPY --from=uv /uv /usr/local/bin/

# The same pinned, sparse tau2-bench checkout as the dev image (docs/decisions/102-tau2-source.md).
ARG TAU2_COMMIT=d92229001ad574251e4696545abcae1e74c3edaf
ARG TAU2_REPO=https://github.com/sierra-research/tau2-bench
RUN set -eu; d="/opt/tau2-bench/${TAU2_COMMIT}"; mkdir -p "$d"; cd "$d"; \
    git init -q; git remote add origin "$TAU2_REPO"; \
    git sparse-checkout set --cone src data/tau2/domains/banking_knowledge data/tau2/domains/mock \
      data/tau2/benchmarks data/tau2/judge_catalog data/tau2/task_subsets data/tau2/multilingual/en; \
    git fetch -q --depth 1 --filter=blob:none origin "$TAU2_COMMIT"; \
    git -c advice.detachedHead=false checkout -q FETCH_HEAD; \
    test "$(git rev-parse HEAD)" = "$TAU2_COMMIT"
ENV TAU2_DATA_DIR=/opt/tau2-bench/d92229001ad574251e4696545abcae1e74c3edaf/data \
    UV_PYTHON=/usr/local/bin/python3.12 UV_PYTHON_DOWNLOADS=never PYTHONDONTWRITEBYTECODE=1

# Only the benchmark and the validator's own needs, at the versions uv.lock pins.
WORKDIR /build
COPY pyproject.toml uv.lock ./
RUN uv export --frozen --no-hashes --no-emit-project --no-dev --no-header \
      | grep -v -e 'tau2' -e '^-e' -e '^\./' -e '^/' -e '^file:' > constraints.txt \
 && uv pip install --system -c constraints.txt \
      "tau2[knowledge] @ file:///opt/tau2-bench/${TAU2_COMMIT}" pyyaml pydantic numpy \
 && rm -rf /root/.cache

WORKDIR /opt/validator
COPY evals/__init__.py evals/schema.py evals/catalog.py evals/compile.py evals/validate.py evals/metrics.py ./evals/
COPY catalogue.yaml ./catalogue.yaml
ENV TELLER_CATALOGUE=/opt/validator/catalogue.yaml PYTHONPATH=/opt/validator LITELLM_LOCAL_MODEL_COST_MAP=True
WORKDIR /kit

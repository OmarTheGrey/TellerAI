SHELL := bash
.SHELLFLAGS := -eu -o pipefail -c
export MSYS_NO_PATHCONV := 1
DEV := docker compose run --rm -T dev

.PHONY: setup check test accept lock check-compose dev-image

# Installs exactly what uv.lock pins (--frozen); without a lock file, uv sync writes one.
setup:  ; docker compose build dev && $(DEV) uv sync $(if $(wildcard uv.lock),--frozen) && { [ ! -f scripts/install_hooks.sh ] || bash scripts/install_hooks.sh; }
check: dev-image ; $(DEV) bash scripts/check.sh
test: dev-image ; $(DEV) uv run pytest $(T) -q
accept: ; bash build/accept/$(M).sh
lock: dev-image ; $(DEV) uv lock
check-compose: ; for t in tests/compose/*.sh; do bash $$t; done

# Targets that run in the dev image build it first if it is missing, instead of failing
# with a bare Docker error.
dev-image:
	@docker image inspect teller-dev > /dev/null 2>&1 || { \
	  echo "make: the teller-dev image is missing; building it now (make setup also installs dependencies)"; \
	  docker compose build dev || { echo "make: building teller-dev failed; fix the error above, or run make setup first"; exit 1; }; \
	}

# Secret scans (gitleaks from a pinned image; the repo path lives in docker-compose.yml).
secrets-staged: ; docker compose run --rm -T gitleaks git --pre-commit --staged --redact --no-banner
secrets-history: ; docker compose run --rm -T gitleaks git --redact --no-banner

# The budget ledger (scripts/budget.py).
budget: dev-image ; $(DEV) uv run python scripts/budget.py status
budget-check: dev-image ; $(DEV) uv run python scripts/budget.py project && $(DEV) uv run python scripts/budget.py drop-plan

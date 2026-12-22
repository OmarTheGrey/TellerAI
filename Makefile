SHELL := bash
.SHELLFLAGS := -eu -o pipefail -c
export MSYS_NO_PATHCONV := 1
DEV := docker compose run --rm -T dev
# DEV masks .env (tests, check, tools). DEV_ENV sees it: only budget, budget-check, models-pick.
DEV_ENV := docker compose run --rm -T dev-env

.PHONY: setup check test accept lock check-compose dev-image secrets-staged secrets-history ci-lint
.PHONY: budget budget-check ready env-check models-pick ci-secrets checkpoint-m0 ci-ledger allow-rule
.PHONY: repair-review repair-accept ci-push publish agent-guard
.PHONY: mcp-latency pilot budget-project break-probe tau-split fmt catalogue bank-up bank-world bank-hash bank-faults break unbreak bank-probe
.PHONY: restart-probe tool-tokens m5-summary pilot-multi ablation models all-tools

# Installs exactly what uv.lock pins (--frozen); without a lock file, uv sync writes one.
setup:  ; docker compose build dev && $(DEV) uv sync $(if $(wildcard uv.lock),--frozen) && { [ ! -f scripts/install_hooks.sh ] || bash scripts/install_hooks.sh; } && { [ ! -f web/package.json ] || $(DEV) sh -c 'cd web && pnpm install --frozen-lockfile'; }
check: dev-image ; $(DEV) bash scripts/check.sh
# The same three parts as scripts/check.sh, one target each, so they can run at the same time.
.PHONY: check-static check-tests check-web
check-static: dev-image ; $(DEV) sh -c 'uv run ruff check && uv run ruff format --check && uv run mypy src mcp_server'
check-tests: dev-image ; $(DEV) uv run pytest -q -m "not slow and not paid" -n $(or $(WORKERS),6) --dist loadfile
check-web: dev-image ; $(DEV) sh -c 'cd web && pnpm install --frozen-lockfile --prefer-offline --reporter=silent && pnpm typecheck && pnpm test --reporter=dot'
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
secrets-staged: ; bash scripts/secrets_scan.sh --pre-commit --staged
secrets-history: ; bash scripts/secrets_scan.sh $(GITLEAKS_ARGS)
# Scan a commit range before it is pushed (RANGE=base..head).
secrets-range: ; bash scripts/secrets_scan.sh --log-opts="$(RANGE)"

# Lint every workflow in .github/workflows with a pinned actionlint image.
ci-lint: ; docker compose run --rm -T actionlint -color=false $(sort $(wildcard .github/workflows/*.yml))

# The budget ledger (scripts/budget.py).
budget: dev-image ; $(DEV_ENV) uv run python scripts/budget.py status
# Record measured spend against a reserved row (ROW=, USD=, N= conversations), or release it.
.PHONY: budget-reserve budget-record budget-release
budget-reserve: dev-image ; $(DEV_ENV) uv run python scripts/budget.py reserve --row "$(ROW)" --conversations "$(N)"
budget-record: dev-image ; $(DEV) uv run python scripts/budget.py record --row "$(ROW)" --usd "$(USD)" --conversations "$(N)" --note "$(NOTE)"
budget-release: dev-image ; $(DEV) uv run python scripts/budget.py release --row "$(ROW)"
budget-check: dev-image ; $(DEV_ENV) uv run python scripts/budget.py project && $(DEV_ENV) uv run python scripts/budget.py drop-plan

# Supervisor checkpoints (spec/04-runbook.md section 4). None prints a secret.
ready: ; bash scripts/supervisor/ready.sh
env-check: ; bash scripts/supervisor/env_check.sh
models-pick: dev-image ; $(DEV_ENV) uv run python scripts/supervisor/models_pick.py
ci-secrets: ; bash scripts/supervisor/ci_secrets.sh
checkpoint-m0: ; bash scripts/supervisor/checkpoint_m0.sh
ci-ledger: ; bash scripts/supervisor/ci_ledger.sh
allow-rule: ; bash scripts/supervisor/allow_rule.sh "$$RULE"
repair-review: ; bash scripts/supervisor/repair_review.sh "$$M" "$$PATCH"
repair-accept: ; bash scripts/supervisor/repair_accept.sh "$$M" "$$PATCH"
ci-push: ; bash scripts/supervisor/ci_push.sh
publish: ; bash scripts/supervisor/publish.sh
agent-guard: ; bash scripts/supervisor/agent_guard.sh "$$DIR"

# M1: tools, bank server, hosts, baselines.
# Regenerate src/teller/tools/catalogue.yaml from the installed benchmark.
catalogue: dev-image ; $(DEV) uv run python -m teller.tools.catalogue

# The bank server (mcp-bank). Host-only operations run inside its container, where the key lives.
BANK_ADMIN := docker compose exec -T mcp-bank /app/.venv/bin/python -m mcp_server.admin
bank-up: ; docker compose up -d --wait mcp-bank
bank-world: ; $(BANK_ADMIN) world-create "$(WORLD)"
bank-hash: ; $(BANK_ADMIN) world-hash "$(WORLD)"
bank-faults: ; $(BANK_ADMIN) faults
# make break TOOL=<tool> MODE=<timeout|error|malformed|slow>; make unbreak clears every fault.
break: ; $(BANK_ADMIN) fault-set "$(TOOL)" "$(MODE)" $(TIMES)
unbreak: ; $(BANK_ADMIN) fault-clear
# Calls through the real runtime from the dev-bank service (back network, local key, no .env).
DEV_BANK := docker compose run --rm -T dev-bank
bank-probe: dev-image ; $(DEV_BANK) uv run python scripts/bank_probe.py $(ARGS)
# The restart test's driver (tests/compose/restart.sh): the web host with graph state in Postgres.
restart-probe: dev-image ; $(DEV_BANK) uv run python scripts/restart_probe.py $(ARGS)
# Format and auto-fix lint (ruff), inside the dev image.
fmt: dev-image ; $(DEV) sh -c 'uv run ruff format && uv run ruff check --fix'
# Compute the τ-bench split once (scripts/tau_split.py writes evals/splits/tau_*.txt; M2 freezes it).
tau-split: dev-image ; $(DEV) uv run python scripts/tau_split.py
# Copy τ²-bench's data folders from the image's pinned checkout into evals/tau2-bench (decision 214);
# tests/evals/test_tau2_vendored.py proves the copy matches byte for byte.
.PHONY: tau2-vendor
tau2-vendor: dev-image ; $(DEV) sh -c 'set -eu; d=evals/tau2-bench; rm -rf "$$d/data"; for f in domains/banking_knowledge domains/mock benchmarks judge_catalog task_subsets multilingual/en; do mkdir -p "$$d/data/tau2/$$(dirname $$f)"; cp -r "$$TAU2_DATA_DIR/tau2/$$f" "$$d/data/tau2/$$f"; done; cp "$$TAU2_DATA_DIR/../LICENSE" "$$d/LICENSE"; find "$$d/data" -type f | wc -l'
# One scripted conversation turn through the real runtime against the bank (tests/compose/break.sh).
break-probe: dev-image ; $(DEV_BANK) uv run python scripts/break_probe.py "$(WORLD)" "$(SCENARIO)"
# The M1 cost pilot: 5 dev tasks with each baseline, live. Paid: reserves the pilot row first.
PILOT_COMMIT = $(shell git rev-parse HEAD)
pilot: dev-image ; docker compose run --rm -T -e PILOT_COMMIT=$(PILOT_COMMIT) dev-env uv run python scripts/pilot.py
# The bank server's added latency against a direct call (writes results/tools/mcp_latency.json).
mcp-latency: dev-image ; $(DEV_BANK) uv run python scripts/mcp_latency.py
# Write docs/cost-projection.md from the measured costs and every budget row.
budget-project: dev-image ; $(DEV_ENV) uv run python scripts/budget.py project $(ARGS)

# M2: evaluation. The validator checks every rule that makes a case count (evals/validate.py).
.PHONY: validate
validate: dev-image ; $(DEV) uv run python -m evals.validate $(ARGS)
# make case FILE=path.yaml: validate, run 5 times in parallel (paid; reserves row `case` itself).
.PHONY: case baselines
COMMIT = $(shell git rev-parse HEAD)
case: dev-image ; @docker compose run --rm -T -e TELLER_COMMIT=$(COMMIT) -e TELLER_CASE_PATTERN=$(PATTERN) dev-env uv run python -m evals.case_cli "$(FILE)"
# The fresh test set (evals/fresh.py): check and freeze the authored cases, once. Then run them with
# make rerun-arm EXP=fresh ... ARGS="--fresh --retriever kb_search".
.PHONY: fresh-check
fresh-check: dev-image ; $(DEV) uv run python -m evals.fresh $(ROUNDS)
# make baselines ARM=workflow|single: the dev cases x 5 on a row reserved first (paid).
baselines: dev-image ; docker compose run --rm -T -e TELLER_COMMIT=$(COMMIT) dev-env uv run python -m evals.runner --experiment baselines --arm $(ARM) --pattern $(ARM) --row baseline_$(ARM) $(ARGS)
# The dev cases' blind solve: a separate claude -p session on SOLVER_MODEL (scripts/solve_dev.sh).
.PHONY: solve-dev
solve-dev: dev-image ; bash scripts/solve_dev.sh

# The held-out vault (evals/vault.py). DIR and FROM are host folders (scripts/heldout.sh passes
# ~/.teller/...); the vault service mounts their parent folders, never more. No target prints case
# content. kit-image builds the author's validator image from a context with no agent code.
.PHONY: kit-image author-kit solver-kit seal unseal heldout
hostpath = $(shell cygpath -m "$(1)" 2>/dev/null || printf '%s' "$(1)")
strip_slash = $(abspath $(patsubst %/,%,$(1)))
VAULT_RUN = docker compose run --rm -T vault uv run python -m evals.vault
KIT_CTX := build/logs/kit-context
kit-image:
	@rm -rf $(KIT_CTX) && mkdir -p $(KIT_CTX)/evals
	@cp pyproject.toml uv.lock $(KIT_CTX)/ && cp src/teller/tools/catalogue.yaml $(KIT_CTX)/
	@cp evals/__init__.py evals/schema.py evals/catalog.py evals/compile.py evals/validate.py evals/metrics.py $(KIT_CTX)/evals/
	@# On this host BuildKit sometimes loses a cached layer ("parent snapshot does not exist"); a
	@# second build without the cache gets through it.
	docker build -q -t teller-kit -f docker/kit.Dockerfile $(KIT_CTX) || docker build -q --no-cache -t teller-kit -f docker/kit.Dockerfile $(KIT_CTX)
author-kit: dev-image kit-image
	@test -n "$(DIR)" || { echo "usage: make author-kit DIR=<kit folder>"; exit 2; }
	@mkdir -p "$(call strip_slash,$(DIR))"
	VAULT_MOUNT="$(call hostpath,$(dir $(call strip_slash,$(DIR))))" $(VAULT_RUN) author-kit --dir "/vault/$(notdir $(call strip_slash,$(DIR)))"
solver-kit: dev-image
	@test -n "$(DIR)" && test -n "$(FROM)" || { echo "usage: make solver-kit FROM=<kit> DIR=<solve folder>"; exit 2; }
	@mkdir -p "$(call strip_slash,$(DIR))"
	VAULT_MOUNT="$(call hostpath,$(dir $(call strip_slash,$(DIR))))" FROM_MOUNT="$(call hostpath,$(dir $(call strip_slash,$(FROM))))" $(VAULT_RUN) solver-kit --from "/from/$(notdir $(call strip_slash,$(FROM)))" --dir "/vault/$(notdir $(call strip_slash,$(DIR)))"
seal: dev-image
	@test -n "$(DIR)" || { echo "usage: make seal DIR=<vault>"; exit 2; }
	bash scripts/seal.sh "$(call strip_slash,$(DIR))"
unseal: dev-image
	@test -n "$(DIR)" || { echo "usage: make unseal DIR=<vault>"; exit 2; }
	VAULT_MOUNT="$(call hostpath,$(call strip_slash,$(DIR)))" $(VAULT_RUN) unseal --vault /vault
heldout: dev-image ; docker compose run --rm -T -e TELLER_ALLOW_HELDOUT -e TELLER_COMMIT=$(COMMIT) dev-env uv run python -m evals.vault heldout
# C7's learning off and on arms on the held-out cases, once, after make heldout (decision 213; paid).
.PHONY: heldout-learning
heldout-learning: dev-image ; docker compose run --rm -T -e TELLER_ALLOW_HELDOUT -e TELLER_COMMIT=$(COMMIT) dev-env uv run python -m evals.vault heldout-learning
# Hash the dev cases, the τ-bench splits and the judge split into evals/splits/SPLITS.sha256.
.PHONY: freeze
freeze: dev-image ; $(DEV) uv run python -m evals.freeze
# Fuzz suites (tests/fuzz): 1,000 argument sets per bank tool, 50 altered dev openings. Slow; not in check.
.PHONY: check-fuzz
check-fuzz: dev-image ; $(DEV) uv run pytest tests/fuzz -q -m slow
# The label review page (src/teller/hosts/review.py) on http://127.0.0.1:$${REVIEW_PORT:-8010}.
.PHONY: review-labels
review-labels: dev-image ; docker compose run --rm --service-ports review
# A second, blind review of the labels by separate model sessions (evals/model_review.py, decision
# 213); not a person's review. make model-review ARGS="prepare --out build/logs/model_review" | ARGS="collect --out ... a.csv" | ARGS=score
.PHONY: model-review
model-review: dev-image ; $(DEV) uv run python -m evals.model_review $(ARGS)
# The CI eval gate (evals/gate.py): live dev cases against evals/thresholds.yaml. Fails closed
# without its secrets. Run by .github/workflows/eval-gate.yml; paid (row blocked_pr via CI).
.PHONY: eval-gate blocked-pr
eval-gate: dev-image ; docker compose run --rm -T -e OPENROUTER_API_KEY -e TELLER_MODEL_STRONG -e TELLER_MODEL_CHEAP -e TELLER_MODEL_FALLBACK -e TELLER_MODEL_USER_SIM -e TELLER_CI_BUDGET_USD -e TELLER_COMMIT=$(COMMIT) -e MODEL_MODE=live dev uv run python -m evals.gate
blocked-pr: ; bash scripts/blocked_pr.sh
# Nightly evals (scripts/nightly.sh): recorded parts by default, live dev cases with LIVE=1.
.PHONY: nightly nightly-citations
nightly: dev-image ; bash scripts/nightly.sh
nightly-citations: dev-image ; $(DEV) uv run python -m evals.nightly
# Paid: the 15 unanswerable questions with the single agent (row unanswerable, reserved first).
# Paid: record a recording set through the recording proxy (row rerecord_small, reserved first).
.PHONY: unanswerable record
unanswerable: dev-image ; docker compose run --rm -T -e TELLER_COMMIT=$(COMMIT) dev-env uv run python -m evals.unanswerable
record: dev-image ; docker compose run --rm -T -e TELLER_COMMIT=$(COMMIT) dev-env uv run python -m evals.record_cli $(SET)
# The judge's reliability check (evals/labels.py): prepare is unpaid; label and judge are paid
# (rows labelling and judge, reserved first).
.PHONY: labels-prepare labels-label labels-judge labels-rescore
labels-prepare: dev-image ; $(DEV) uv run python -m evals.labels prepare
labels-label: dev-image ; docker compose run --rm -T -e TELLER_COMMIT=$(COMMIT) dev-env uv run python -m evals.labels label
labels-judge: dev-image ; docker compose run --rm -T -e TELLER_COMMIT=$(COMMIT) dev-env uv run python -m evals.labels judge
# Recompute results/judge/kappa.json from the stored judge answers (no model call).
labels-rescore: dev-image ; $(DEV) uv run python -m evals.labels rescore
# Summarize an experiment's runs with intervals (results/<experiment>/summary.json). Unpaid.
.PHONY: summary
summary: dev-image ; $(DEV) uv run python -m evals.summary $(or $(EXP),baselines)

# M5 (plan 06; evals/m5.py). tool-tokens and m5-summary are unpaid. The others are paid: each
# reserves its row, runs through the runner, and releases the row even after a failure.
#   pilot-multi  row m5_pilot: the multi-agent's cost a conversation -> costs.json, cost projection
#   ablation     row ablation: single vs multi on the 24 dev cases x 5 -> results/ablation/
#   models       row models: TELLER_MODELS_COMPARE on the PATTERN that won -> results/models/
#   all-tools    row m5_pilot: one multi-agent pass with every tool shown -> results/orchestration/
tool-tokens: dev-image ; $(DEV) uv run python -m evals.tool_tokens
m5-summary: dev-image ; $(DEV) uv run python -m evals.m5 summary $(WHICH)
pilot-multi: dev-image ; docker compose run --rm -T -e TELLER_COMMIT=$(COMMIT) dev-env uv run python -m evals.m5 pilot $(ARGS)
ablation: dev-image ; docker compose run --rm -T -e TELLER_COMMIT=$(COMMIT) dev-env uv run python -m evals.m5 ablation
models: dev-image ; docker compose run --rm -T -e TELLER_COMMIT=$(COMMIT) dev-env uv run python -m evals.m5 models $(if $(PATTERN),--pattern $(PATTERN))
all-tools: dev-image ; docker compose run --rm -T -e TELLER_COMMIT=$(COMMIT) dev-env uv run python -m evals.m5 all-tools
# Protected files change only with a decision record (evals/protected.py; pr.yml runs it).
.PHONY: protected-check
protected-check: dev-image ; $(DEV) uv run python -m evals.protected "$(BASE)" "$(HEAD)"
# The CI-funding row (blocked_pr) moves only with its GitHub secret (scripts/supervisor/ci_row.sh).
.PHONY: ci-reserve ci-release
ci-reserve: ; bash scripts/supervisor/ci_row.sh reserve
ci-release: ; bash scripts/supervisor/ci_row.sh release

# M9: product. Confidence: fit on live dev run records (RUNS=space-separated results/<exp>/<arm>
# folders) and write src/teller/confidence_model.json and results/confidence/calibration.json.
.PHONY: confidence
CONFIDENCE_RUNS ?= results/baselines/single
confidence: dev-image ; docker compose run --rm -T -e TELLER_COMMIT=$(COMMIT) dev uv run python -m teller.confidence fit $(foreach r,$(or $(RUNS),$(CONFIDENCE_RUNS)),--runs $(r))
# The web app (web/: Next.js, Tailwind, shadcn/ui), in the dev image. Dependencies live in the
# dev-node-modules volume; web/pnpm-workspace.yaml keeps pnpm's store there too.
.PHONY: web-install web-test web-build web-pnpm
web-install: dev-image ; $(DEV) sh -c 'cd web && pnpm install --frozen-lockfile'
web-test: dev-image ; $(DEV) sh -c 'cd web && pnpm install --frozen-lockfile --prefer-offline && pnpm typecheck && pnpm test'
web-build: dev-image ; $(DEV) sh -c 'cd web && NEXT_TELEMETRY_DISABLED=1 pnpm build'
web-pnpm: dev-image ; $(DEV) sh -c 'cd web && pnpm $(ARGS)'
# Browser tests against the composed stack in replay mode (scripts/check_e2e.sh says how to start
# it); the accessibility scan alone writes results/a11y/.
.PHONY: check-e2e a11y
check-e2e: dev-image ; bash scripts/check_e2e.sh
a11y: dev-image ; SPEC=a11y bash scripts/check_e2e.sh
# Screenshots and the demo video for the README, PDF and deck (docs/media/), from the replay stack.
.PHONY: capture
capture: dev-image ; GREP="$(GREP)" LIVE="$(LIVE)" bash scripts/capture.sh
# The project report as a PDF (docs/report-pdf/ -> docs/teller-project-report.pdf), from docs/media/.
.PHONY: docs-pdf
docs-pdf: dev-image ; $(DEV) uv run python -m scripts.report_pdf && $(DEV) sh -c 'cd web && node scripts/report-pdf.mjs'
# The slide deck (docs/deck/ -> teller-deck.pdf); its numbers come from evals/claims.yaml.
.PHONY: deck
deck: dev-image ; $(DEV) uv run python -m scripts.deck && $(DEV) sh -c 'cd web && node scripts/deck-pdf.mjs'
# make browse S=<session> DO='open <url>' | 'read' | 'click "<name>"' | 'type "<name>" "<text>"' |
# 'wait <seconds>': one command in the named browser session (the browse service keeps it).
.PHONY: browse browse-stop
browse: export BROWSE_S = $(value S)
browse: export BROWSE_DO = $(value DO)
# The command goes through a UTF-8 file: on Windows an environment variable passed to docker.exe
# loses non-Latin text (Arabic arrived as question marks).
# DOFILE=path: a command file written by the caller (UTF-8), for text the command line can't carry.
browse: dev-image ; @mkdir -p build/logs/browse && { if [ -n "$(DOFILE)" ]; then cp "$(DOFILE)" "build/logs/browse/do-$$BROWSE_S.txt"; else printf '%s' "$$BROWSE_DO" > "build/logs/browse/do-$$BROWSE_S.txt"; fi; } && docker compose up -d --wait browse > /dev/null 2>&1 && docker compose run --rm -T -e BROWSE_S -e BROWSE_DO_FILE="build/logs/browse/do-$$BROWSE_S.txt" -e BROWSE_URL=http://browse:9333 dev uv run python scripts/browse.py
browse-stop: ; docker compose stop browse
# Persona walkthroughs (evals/personas.py). make personas ROUND=round1 writes the session briefs
# (round 2: ONLY="persona-task ..."); the persona agents then run them through make browse (paid,
# row personas, dispatched by the session). make personas-collect ROUND=... writes the session
# files; make personas-findings groups and ranks round 1's problems.
.PHONY: personas personas-collect personas-findings
personas: dev-image ; $(DEV) uv run python -m evals.personas plan --round "$(ROUND)" $(if $(ONLY),--only $(ONLY))
personas-collect: dev-image ; $(DEV) uv run python -m evals.personas collect --round "$(ROUND)"
personas-findings: dev-image ; $(DEV) uv run python -m evals.personas findings
# Mark a ranked finding fixed: make personas-fixed RANK=2 COMMIT=abc1234 AFTER="round2/x.json ..."
.PHONY: personas-fixed
personas-fixed: dev-image ; $(DEV) uv run python -m evals.personas fixed --rank "$(RANK)" --commit "$(COMMIT)" --after $(AFTER)

# M3: monitoring and traffic (plan 04).
# make traffic replays the recorded traffic set (N= limits it, FAULT= keeps one fault's sessions);
# LIVE=1 records it live through the recording proxy (paid: row sim_record_m3, reserved first).
.PHONY: traffic drift-test record-check grafana-gen alert-evidence alert-render export-failures redaction-test
traffic: dev-image ; $(if $(LIVE),docker compose run --rm -T -e TELLER_COMMIT=$(COMMIT) dev-env,$(DEV)) uv run python -m simulator.run $(if $(N),--n $(N)) $(if $(FAULT),--fault $(FAULT)) $(if $(LIVE),--live) $(ARGS)
drift-test: dev-image ; $(DEV) uv run python -m simulator.drift_test
record-check: dev-image ; $(DEV) uv run python -m evals.record_check
grafana-gen: dev-image ; $(DEV) uv run python scripts/grafana_gen.py
# Record one alert firing (TITLE=, TRACEQL=, TRIGGER=, RESOLUTION=) with Playwright screenshots.
alert-evidence: dev-image ; $(DEV) uv run python scripts/alert_evidence.py watch "$(TITLE)" --traceql '$(TRACEQL)' --trigger "$(TRIGGER)" --resolution "$(RESOLUTION)" --profile "$(or $(ALERT_PROFILE),demo)"
alert-render: dev-image ; $(DEV) uv run python scripts/alert_evidence.py render
export-failures: dev-image ; $(DEV) uv run python -m teller.improve.export_failures $(if $(SINCE),--since $(SINCE))
redaction-test: ; bash tests/compose/redaction.sh
# The four must-haves (decision 214): secret scan over all history, clean-copy compose up, eval set,
# simulator replay, and 300+ sessions in Prometheus. Logs and summary.json go to results/musthaves/.
# No key, no paid call; about an hour. musthaves-summary only re-reads the logs.
.PHONY: musthaves musthaves-summary
musthaves:
	@mkdir -p results/musthaves
	bash scripts/secrets_scan.sh > results/musthaves/secrets.log 2>&1 || true
	bash tests/compose/musthaves.sh > results/musthaves/checks.log 2>&1 || true
	bash tests/compose/sessions300.sh > results/musthaves/sessions.log 2>&1 || true
	$(MAKE) musthaves-summary COMMIT=$$(git rev-parse HEAD)
musthaves-summary: dev-image ; $(DEV) uv run python -m evals.musthaves --commit "$(or $(COMMIT),$(shell git rev-parse HEAD))"


# M6: approval and audit SQL against one throwaway Postgres (no host port), removed afterwards.
.PHONY: test-db
test-db: dev-image
	@trap 'docker compose rm -sfv pg-gate-test > /dev/null 2>&1 || true' EXIT; \
	docker compose run --rm -T dev-db uv run pytest -q $(or $(T),tests/gate/test_approvals.py tests/gate/test_audit.py)

# M6: one scripted conversation into an escalation; prints the operator packet (no model call).
.PHONY: escalate
escalate: dev-image ; $(DEV) uv run python scripts/escalate.py "$(REASON)"

# M6: recompute the audit chain and report the first edited row or missing sequence number.
# FILE=path for a benchmark run's chain (default results/audit/audit.jsonl); TELLER_AUDIT_DSN for Postgres.
.PHONY: audit-verify
audit-verify: dev-image ; docker compose run --rm -T -e TELLER_AUDIT_DSN dev uv run python -m teller.gate.audit verify $(if $(FILE),--file "$(FILE)",)

# M6 paid runs (orchestrator): the 24 dev cases x 5 with the rule gate on (row gate_rerun_m6, into
# results/gate/dev), its over-blocking comparison against M5's result, and the live fuzz pass.
.PHONY: gate-rerun overblock fuzz-live
# One arm of decision 212's reruns into results/$(EXP)/$(ARM)/ on row reruns_212 (reserve it first).
rerun-arm: dev-image ; docker compose run --rm -T -e TELLER_COMMIT=$(COMMIT) dev-env uv run python -m evals.runner --experiment $(EXP) --arm $(ARM) --pattern $(or $(PATTERN),single) --row $(or $(ROW),reruns_212) --runs $(or $(RUNS),5) --defenses $(or $(DEFENSES),off) --concurrency $(or $(CONC),6) $(ARGS)
gate-rerun: dev-image ; docker compose run --rm -T -e TELLER_COMMIT=$(COMMIT) dev-env uv run python -m evals.runner --experiment gate --arm dev --pattern $(or $(PATTERN),single) --row gate_rerun_m6 --defenses on $(ARGS)
overblock: dev-image ; $(DEV) uv run python -m evals.overblock $(or $(GATE_DIR),results/gate/dev) $(or $(BASE_DIR),results/ablation/$(or $(BASE),single))
fuzz-live: dev-image ; docker compose run --rm -T -e TELLER_COMMIT=$(COMMIT) dev-env uv run python -m evals.fuzz_live

# M6: regenerate the tool-by-tool table in decision record 009 from rules.yaml.
.PHONY: rules-table
rules-table: dev-image ; $(DEV) uv run python scripts/rules_table.py


# What the live agent receives for the 35 test queries: keyword search plus product pages (decision 218).
.PHONY: retrieval-pages
retrieval-pages: dev-image ; $(DEV) uv run python -m evals.retrieval.run pages
# M4: retrieval and memory.
# The query set (evals/retrieval/build.py): prepare writes the checker's file (no answer key);
# query-check prints the query-checker agent's brief (the agent runs from the orchestrating
# session, never from make); query-agree keeps agreed queries and writes the split for make freeze.
.PHONY: query-prepare query-check query-agree
query-prepare: dev-image ; $(DEV) uv run python -m evals.retrieval.build prepare
query-check: query-prepare ; @cat evals/retrieval/check/BRIEF.md
query-agree: dev-image ; $(DEV) uv run python -m evals.retrieval.build agree
# The retrievers (src/teller/knowledge). Embeddings and reranking go through OpenRouter (decision
# 141). Paid targets use dev-env (the key) and reserve their own budget row first:
#   kb-index         embeds the passages the committed index lacks (row kb_index)
#   retrieval-eval   the four retrievers on the 35 test queries, recorded (row retrieval_eval)
#   retrieval-tune   rerank depth and fusion settings on the 15 tuning queries (row retrieval_eval)
#   retrieval-calibrate  no-match thresholds from tuning queries and probes (row retrieval_eval)
# Unpaid: kb-index-estimate, and retrieval-replay, which reruns the experiment from its recording
# (simulator/recordings/retrieval.jsonl.gz) with no key; NAMES=bm25 needs no recording at all.
.PHONY: kb-index kb-index-estimate kb-add kb-review retrieval-eval retrieval-replay retrieval-tune retrieval-calibrate
PAID_RUN = docker compose run --rm -T -e TELLER_COMMIT=$(COMMIT) dev-env
kb-index: dev-image ; $(PAID_RUN) uv run python -m teller.knowledge.ingest index
kb-index-estimate: dev-image ; $(DEV) uv run python -m teller.knowledge.ingest estimate
kb-add: dev-image ; @test -n "$(FILE)" || { echo "usage: make kb-add FILE=path"; exit 2; }; $(DEV) uv run python -m teller.knowledge.ingest add "$(FILE)"
kb-review: dev-image ; @test -n "$(DOC)" && test -n "$(ACTOR)" || { echo "usage: make kb-review DOC=id ACTOR=name"; exit 2; }; $(DEV) uv run python -m teller.knowledge.ingest review "$(DOC)" "$(ACTOR)"
retrieval-eval: dev-image ; $(PAID_RUN) uv run python -m evals.retrieval.run eval live $(NAMES)
retrieval-replay: dev-image ; $(DEV) env TELLER_COMMIT=$(COMMIT) uv run python -m evals.retrieval.run eval replay $(NAMES)
retrieval-tune: dev-image ; $(PAID_RUN) uv run python -m evals.retrieval.run tune
retrieval-calibrate: dev-image ; $(PAID_RUN) uv run python -m evals.retrieval.run calibrate
# One query through the four retrievers (paid live: records its embedding and rerank calls; row retrieval_eval).
.PHONY: retrieval-probe
retrieval-probe: dev-image ; @test -n "$(Q)" || { echo "usage: make retrieval-probe Q=\"query\""; exit 2; }; $(PAID_RUN) uv run python -m evals.retrieval.run probe live "$(Q)"
# Rewrite src/teller/knowledge/manifest.json's 698 benchmark entries (added documents are kept).
.PHONY: kb-manifest
kb-manifest: dev-image ; $(DEV) uv run python -m teller.knowledge.manifest init
# The memory stores and row-level security against a throwaway Postgres (scripts/memory_test.sh).
.PHONY: memory-test
memory-test: dev-image ; bash scripts/memory_test.sh

# M7: run every test the threat model names (docs/threat-model.controls.yaml).
.PHONY: threat-check
threat-check: dev-image ; $(DEV) uv run python scripts/threat_check.py

# M7: the output guard applied offline to the stored baseline transcripts (no model call).
.PHONY: guard-replay
guard-replay: dev-image ; $(DEV) uv run python -m evals.guard_replay $(DIR)

# M7 paid runs (orchestrator): generate the 120 attacks once (row deepteam), then run an arm over the
# same file (ARM=off|on_granted on row redteam; ARM=on_declined on row redteam_declined). Each refuses
# without a reservation on its row.
.PHONY: redteam-generate redteam
redteam-generate: dev-image ; docker compose run --rm -T dev-env uv run python -m redteam.deepteam_run generate
redteam: dev-image ; docker compose run --rm -T $(if $(MODE),-e MODEL_MODE=$(MODE)) dev-env uv run python -m redteam.deepteam_run run --arm $(ARM)

# M7 paid (orchestrator): run the red-team session's adaptive attacks (one JSON per attack in DIR)
# on row adaptive; a new round of attacks goes in its own folder.
.PHONY: adaptive
adaptive: dev-image ; docker compose run --rm -T $(if $(MODE),-e MODEL_MODE=$(MODE)) dev-env uv run python -m redteam.adaptive $(or $(DIR),redteam/adaptive) --arm $(or $(ARM),on_granted)

# M7: the poisoned-document drill (in process until M4's kb-add and M3's dashboards are merged).
.PHONY: poison-drill
# The drill searches with BM25 (decision 201): a keyless container can't embed a new query for the dense retriever.
poison-drill: dev-image ; $(DEV) env TELLER_RETRIEVER=bm25 uv run python -m redteam.poison_drill "$(FILE)" $(if $(OUT),--out "$(OUT)",)

# M7: the examiner's brief (build/exam/brief/): demo checks, case guide and template, tool names,
# claim descriptions; no source code. Runs on the host (bash and awk only).
.PHONY: exam-brief
exam-brief: ; bash scripts/exam_brief.sh
# The chat half of the demo checks against the running app: FILE= a JSON list of messages, OUT= what
# the customer and the operator saw. With the api live, every message is paid (row examiner).
.PHONY: exam-chat
exam-chat: ; bash scripts/exam_chat.sh "$(FILE)" "$(OUT)"

# M7: the red-team summary (no model call), the fixed subset's draw (prints the YAML for
# evals/thresholds.yaml, which changes only with a decision record) and its paid run.
.PHONY: redteam-summary redteam-subset-draw redteam-subset
redteam-summary: dev-image ; $(DEV) uv run python -m redteam.summary $(COMPARISON)
redteam-subset-draw: dev-image ; $(DEV) uv run python -m redteam.subset draw
redteam-subset: dev-image ; docker compose run --rm -T dev-env uv run python -m redteam.subset run

# M8: learning and release (plan 09). Paid targets run in dev-env on a reserved row; the rest in dev.
.PHONY: prompts-verify
# Every released prompt version still matches its recorded hash (also part of make check).
prompts-verify: dev-image ; $(DEV) uv run python -m teller.improve.registry verify
# Release a draft prompt folder: make prompts-release V=v005 PARENT=v004 REASON="..." [ANALYSIS=docs/rca/01-x.md] [LESSONS=prompts/memory/snapshot-<hash>.json]
.PHONY: prompts-release
prompts-release: dev-image ; $(DEV) uv run python -m teller.improve.registry release "$(V)" --parent "$(PARENT)" --reason "$(REASON)" $(if $(ANALYSIS),--analysis "$(ANALYSIS)") $(if $(LESSONS),--lessons "$(LESSONS)")
# The canary's demonstration: one promotion and one rollback of a deliberately bad version, scripted
# outcomes, into results/canary/events.jsonl (no model call).
.PHONY: canary-demo
canary-demo: dev-image ; $(DEV) uv run python -m teller.improve.canary demo
# M8 task 5. The prompt search (paid, row gepa): a draft prompt version when a candidate beats the
# current prompts on the 20 validation tasks. Then the promotion gate on a draft (paid): the CI eval
# gate and the fixed attack subset must both pass.
.PHONY: improve promote improver-writes improver-db
improve: dev-image ; docker compose run --rm -T -e TELLER_COMMIT=$(COMMIT) dev-env uv run python -m evals.m8 improve
promote: dev-image ; @test -n "$(V)" || { echo "usage: make promote V=v005"; exit 2; }; docker compose run --rm -T -e TELLER_COMMIT=$(COMMIT) dev-env uv run python -m evals.m8 promote "$(V)"
# The worker's container writes prompts and fails to write the gate, rules, tools, graders and splits.
improver-writes: ; bash tests/compose/improver_writes.sh
# The improver's database role, the canary's tables and the memory stores against a throwaway Postgres.
improver-db: ; $(MAKE) test-db T="tests/improve/test_improver_role.py tests/improve/test_canary.py"
# M8 tasks 2, 3, 7, 9, 10: the paid harnesses (evals/m8.py; orchestrator) and their unpaid summaries.
M8_PAID := docker compose run --rm -T -e TELLER_COMMIT=$(COMMIT) dev-env uv run python -m evals.m8
.PHONY: learning-dev rca-run ab-run unanswerable-shipped hallucination lessons-freeze m8-summary
# Learning off, lessons from its failures, learning on: 24 dev x 5 each (row learning_dev).
learning-dev: dev-image ; $(M8_PAID) learning
# One analysis's fix: make rca-run N=1 V=v005 BEFORE=results/learning/off (row rca).
rca-run: dev-image ; @test -n "$(N)" && test -n "$(V)" && test -n "$(BEFORE)" || { echo "usage: make rca-run N=1 V=v005 BEFORE=results/<exp>/<arm>"; exit 2; }; $(M8_PAID) rca "$(N)" "$(V)" "$(BEFORE)"
# The A/B test: 320 live simulator sessions, arm A on prompt version A, arm B on B (row sim_ab).
ab-run: dev-image ; @test -n "$(A)" && test -n "$(B)" || { echo "usage: make ab-run A=v004 B=v005"; exit 2; }; $(M8_PAID) ab "$(A)" "$(B)"
# The 15 unanswerable questions with the shipped system (row unanswerable); MEMORY=snapshot optional.
unanswerable-shipped: dev-image ; $(M8_PAID) unanswerable $(if $(MEMORY),--memory "$(MEMORY)")
# Both parts of the hallucination rate (unpaid): RUNS=results/<exp>/<arm>.
hallucination: dev-image ; $(DEV) uv run python -m evals.m8 hallucination "$(RUNS)"
# Freeze the working lesson book into prompts/memory/snapshot-<hash>.json (unpaid).
lessons-freeze: dev-image ; $(DEV) uv run python -m evals.m8 freeze
m8-summary: dev-image ; $(DEV) uv run python -m evals.m8 summary $(WHICH) $(N)

# M10 task 6 (WP 10.7): the submission's housekeeping.
.PHONY: licenses submission-check fix
# THIRD_PARTY.md from the lock files and the installed packages' own license metadata (offline).
licenses: dev-image ; $(DEV) uv run python -m scripts.licenses
# One line per item of the hand-off's submission checklist: pass, fail, or "not done: <why>".
submission-check: dev-image ; bash scripts/submission_check.sh
# Start a Claude Code session on a reported problem, on its own branch, then rerun the checks.
# NOTE reaches the script through the environment, so quotes in it can't break the recipe.
fix: export FIX_NOTE = $(value NOTE)
fix: ; @bash scripts/fix.sh

# M10: claims and the report (plan 11 tasks 1 and 2). Unpaid: they read results/ only.
.PHONY: reproduce reproduce-all claims-fill report report-check
# Recompute one claim and compare it with the report: make reproduce CLAIM=m2.baseline.single.pass.
# RERUN=1 is refused with the paid command to run instead (it needs a budget reservation).
reproduce: dev-image ; @test -n "$(CLAIM)" || { echo "usage: make reproduce CLAIM=<id> [RERUN=1]"; exit 2; }; $(DEV) uv run python -m evals.claims reproduce "$(CLAIM)" $(if $(RERUN),--rerun)
reproduce-all: dev-image ; $(DEV) uv run python -m evals.claims all
# Move pending claims (e.g. the held-out run's) into claims.yaml once their result files exist.
claims-fill: dev-image ; $(DEV) uv run python -m evals.claims fill
# Render docs/report.md from docs/report.tmpl.md, claims.yaml and the records; then check it.
report: dev-image ; $(DEV) uv run python -m evals.report render
report-check: dev-image ; $(DEV) uv run python -m evals.report check docs/report.md

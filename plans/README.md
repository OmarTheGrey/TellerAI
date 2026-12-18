# Teller implementation plans

Twelve plans, executed in order by one session, carry out `SPEC.md`. Each ends at a gate that must pass before the next begins. `bash scripts/milestone.sh next` says which milestone is open; `spec/04-runbook.md` section 7 gives the loop every milestone plan runs inside.

| Plan | Builds | Starts when | Gate at the end |
| --- | --- | --- | --- |
| [00 Kickoff](00-kickoff.md) | Machine checks, setup files, the four build scripts, smoke tests, locked acceptance checks | Plans approved | `~/.teller/accept.sha256` exists; `milestone.sh next` prints `M0` |
| [01 M0 Foundation](01-m0-foundation.md) | Dev image, pins, contract tests, stack skeleton, recorded mode, secret scan, budget ledger, checkpoint targets, CI | Acceptance checks locked | `milestone.sh close M0` |
| [02 M1 Tools and baselines](02-m1-tools-baselines.md) | Catalogue, bank server, runtime, core, hosts, baselines, cost pilot | Tag `M0`, a key and a ceiling in `.env` | `milestone.sh close M1`, budget checkpoint |
| [03 M2 Validation](03-m2-validation.md) | Cases, metrics, runner, vault, judge, CI gate | Tag `M1` | `heldout.sh write` sealed the set; `milestone.sh close M2` |
| [04 M3 Monitoring](04-m3-monitoring.md) | Tracing, redaction, dashboards, alerts, simulator, drift | Tag `M2` | `milestone.sh close M3`; must-haves green in CI |
| [05 M4 Retrieval and memory](05-m4-retrieval-memory.md) | Query set, four retrievers, intake, memory, citations | Tag `M3` | `milestone.sh close M4` |
| [06 M5 Multi-agent](06-m5-multi-agent.md) | Four agents, restart test, context budget, ablation, model comparison | Tag `M4` | `milestone.sh close M5` |
| [07 M6 Gate](07-m6-gate.md) | Rules, approvals, tokens, escalation, audit log | Tag `M5` | `milestone.sh close M6` |
| [08 M7 Security](08-m7-security.md) | Threat model, guards, sandbox, red team | Tag `M6` | `milestone.sh close M7` |
| [09 M8 Learning and release](09-m8-learning-release.md) | Lessons, analyses, prompt search, canary, A/B test | Tag `M7` | `milestone.sh close M8` |
| [10 M9 Product](10-m9-product.md) | Web app, confidence, personas | Tag `M8` | `milestone.sh close M9` |
| [11 M10 Final](11-m10-final.md) | Held-out run, report, claims, demo drills, wrap-up | Tag `M9` | `heldout.sh final`; `milestone.sh close M10`; `build/DONE` |

`milestone.sh close` reruns the locked acceptance check for that milestone and refuses without a review from a fresh agent in `build/reviews/`.

## How the plans are written

- **Plans 00 and 01 are step by step.** Nothing they depend on is unknown.
- **Plans 02 to 11 are task-level.** Each fixes the files, the names other plans rely on, and the tests that prove each task. The steps inside a task are written when its milestone opens, because only then does the code it builds on exist: expand each task into steps in the plan file itself (failing test, run, implement, run, commit), commit the expanded plan, then execute it.
- **Work package numbers** such as WP 2.4 refer to `spec/02-milestones.md`. A plan adds files, names and tests; it doesn't restate what the work package says.
- **A name in an "Interfaces" block is a promise.** Later plans use it as written. If the installed code forces a change, change it in every plan that uses it, in the same commit, and write a note numbered from 101 in `docs/decisions/`.
- **Older wording.** A plan that says "the `build.sh` session" or "the supervisor" means this session (`SPEC.md` A21).

## Global constraints

These apply to every task in every plan.

- **Authority:** installed code, then `HANDOFF.md` as amended by `SPEC.md` section 6, then the spec, then these plans.
- **Host:** Windows 11 with Git Bash. Use bash, never PowerShell. Python 3.12, Node 22 and Playwright exist only inside the `dev` image.
- **Everything runs through `make`.** A missing target is added before it is used.
- **Pinned versions:** `tau2-bench` 2.0.0 at `d92229001ad574251e4696545abcae1e74c3edaf` with the `knowledge` extra; `langgraph` 1.3.4; `langgraph-checkpoint-postgres` 3.3.0; `mcp` 2.3.0; `deepeval` 4.3.7; `gepa` 0.1.4; `traceloop-sdk` 0.64.1; `presidio-analyzer` 2.2.366; `scipy` 1.18.1; `hypothesis` 6.177.1. Every container image by exact tag or digest.
- **Benchmark:** domain and task set `banking_knowledge`; every run sets retrieval to `bm25`.
- **Core isolation:** `src/teller/core/` imports nothing from `tau2`, `mcp`, `fastapi` or `litellm`.
- **Graph:** one `interrupt()` per node; model calls in their own nodes.
- **Tests under `tests/` never call a paid API.** Paid runs go through the runner and hold a budget reservation.
- **Never** change a grader, split, threshold or acceptance check to raise a score; open `~/.teller` case folders; edit the four build scripts; credit a person who didn't take part; describe recorded runs as live.
- **Test first.** Commit after each task passes `make check`, and tick it in `build/PROGRESS.md`.
- **Decision records 001 to 010 are reserved.** Notes and deviations are numbered from 101.
- **`make check` stays under two minutes** once images are warm. Slow suites (compose, fuzz, browser) run under `make check-compose`, `make check-fuzz` and `make check-e2e`.

## Paths every plan uses

| Path | Holds |
| --- | --- |
| `src/teller/` | Product code, laid out as in the hand-off's "Repo layout" |
| `mcp_server/` | The bank server |
| `evals/` | Cases, validator, metrics, runner, judge, report |
| `tests/` | Unit and contract tests (pytest, in the `dev` image) |
| `tests/compose/` | Stack-level tests, as bash scripts run on the host |
| `scripts/` | `lib.sh`, `accept.sh`, `heldout.sh`, `milestone.sh`, `budget.py`, and `scripts/supervisor/` for checkpoint targets |
| `results/` | Raw results by experiment; committed |
| `docs/decisions/` | 001 to 010 reserved; notes from 101 |
| `build/` | Prompts, locked acceptance checks, reviews, logs, the session log, progress |

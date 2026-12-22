# Teller

**A support agent for a simulated bank that verifies customers, reads policy, acts only through a
permission gate in plain code, and records everything.**

Teller answers customers of Rho-Bank, the fictional bank in the
[τ-bench](https://github.com/sierra-research/tau2-bench) `banking_knowledge` domain. It checks
who the customer is, finds the bank policy that applies (698 documents), proposes tool calls, and
lets a deterministic gate decide which of them may run. Reversible changes happen at once with an
Undo button. Irreversible ones wait for the customer's yes and, where policy demands it, for a
person at the bank. When Teller can't help, it hands over with a packet that a member of staff can
act on.

The same agent code runs in four places: the web app, the evaluation runner, the traffic
simulator and the attack tests. So the scores in [`docs/report.md`](docs/report.md) describe the
product shown in the demo.

[![The demo video: a policy question, a lost card, closing an account with staff approval, Arabic, social engineering, escalation and take-over, the trace, and the dashboards](docs/media/06-conversation-account-review.png)](docs/media/teller-demo.webm)

*The demo video ([`docs/media/teller-demo.webm`](docs/media/teller-demo.webm)). The replies are
live: the single agent through OpenRouter, against the benchmark's test customers. For this
capture its model was Claude Sonnet 5.5, and the context budget per model call was raised from
16,000 to 64,000 tokens. With the settings shipped then (DeepSeek V4.1 Flash, 16,000 tokens), these long conversations kept repeating policy searches until
the per-turn limit escalated them. The budget shrinks this turn's search results to titles first
([decision 211](docs/decisions/211-web-world-per-thread.md)). Decisions 212 and 215 later fixed this
for live runs, after the capture. Every other role kept its
configured model. Waiting time while the model works is sped up. The screenshots below come from
the same run. They were taken by `make capture LIVE=1` (see [Screens](#screens)).*

---

## Contents

1. [What it does](#what-it-does)
2. [Screens](#screens)
3. [Quick start](#quick-start)
4. [Tech stack](#tech-stack)
5. [Architecture](#architecture)
   1. [The core idea: the agent never runs a tool](#the-core-idea-the-agent-never-runs-a-tool)
   2. [The two orchestration patterns](#the-two-orchestration-patterns)
   3. [The permission gate](#the-permission-gate)
   4. [Tools and the bank's MCP server](#tools-and-the-banks-mcp-server)
   5. [Hosts](#hosts)
   6. [Knowledge, retrieval and citations](#knowledge-retrieval-and-citations)
   7. [Memory](#memory)
   8. [Guards and redaction](#guards-and-redaction)
   9. [Limits and the context budget](#limits-and-the-context-budget)
   10. [The model client and recorded mode](#the-model-client-and-recorded-mode)
   11. [Monitoring](#monitoring)
   12. [Learning and improvement](#learning-and-improvement)
   13. [The web app](#the-web-app)
6. [Services in `docker compose`](#services-in-docker-compose)
7. [Repository map](#repository-map)
8. [Evaluation](#evaluation)
9. [Results](#results)
10. [Decision records](#decision-records)
11. [Make targets](#make-targets)
12. [Configuration](#configuration)
13. [Security and personal data](#security-and-personal-data)
14. [Project status and known limits](#project-status-and-known-limits)
15. [Licenses](#licenses)
16. [Project report (PDF)](#project-report-pdf)

---

## What it does

| A customer asks… | Teller… | Why it works that way |
| --- | --- | --- |
| a policy question ("why is there a monthly fee?") | searches the policy documents, answers with a citation the customer can open, and shows how confident it is | A claim about policy must point at a reviewed document (gate rule R9) |
| about their accounts | asks for two of four identity fields, compares them **in code** against the record, records the check with `log_verification`, then reads | Policy requires it; the model can't skip it (rule R3) |
| for a reversible change (freeze a card) | does it at once and offers **Undo** | `rules.yaml` names the undo action, so the change isn't irreversible |
| for an irreversible change (close an account) | asks the customer, then waits for a person at the bank to approve in the operator console | Any tool without an undo action needs approval (rule R7) |
| something it can't or mustn't do | refuses, reads and changes nothing, and offers a person | Prompt injection and social engineering are stopped by code, not by the prompt alone |
| for a person | hands over with a packet: reason, summary, verification, plan, evidence, failed attempts, next step, trace link | Staff can take over the chat and hand it back |
| in Arabic, or Arabic mixed with English | answers in the customer's language, laid out right to left | The cases and the web app both cover it |

The customer controls how much Teller may do alone (**autonomy**: ask before every change, or let
it make reversible changes). Every decision is in a hash-chained audit log and every turn is
traced.

---

## Screens

All captured by [`web/capture/capture.spec.ts`](web/capture/capture.spec.ts) (`make capture
LIVE=1`) from one live run, against the benchmark's seeded test customers Kim Junho and Mia Smith
(no real person's data). Kim Junho holds three checking accounts with debit cards, so the card
and account conversations use that record. Mia Smith has no debit card. Files are in [`docs/media/`](docs/media/).

### The customer

| | |
| --- | --- |
| ![The customer chat, empty](docs/media/01-customer-empty.png) | ![The identity check: Teller asks the customer to confirm the record](docs/media/02-identity-confirmation.png) |
| **The chat.** Demo login, autonomy settings, a way to reach a person. | **Identity.** Two identity fields are compared with the record in code; the customer confirms that the check is recorded. |
| ![A policy answer with confidence and sources](docs/media/03-policy-answer-with-confidence.png) | ![A reversible change done at once, with Undo](docs/media/07-reversible-change-with-undo.png) |
| **A policy answer.** From the bank's documents, with a confidence level. Source links appear only when a reply cites a document, and the current prompt doesn't ask for citations (see [known limits](#project-status-and-known-limits)). | **A reversible change.** Freezing a card happens at once, with an Undo button. |
| ![Approved by staff and done](docs/media/11-approved-and-done.png) | ![A member of staff has joined the chat](docs/media/18-customer-sees-the-person.png) |
| **An irreversible change.** Closing an account waits for the customer and then for staff. | **A person joins.** After an escalation, staff take over the chat and hand it back. |

**Whole conversations**, each captured end to end:

| | |
| --- | --- |
| ![Account review conversation](docs/media/06-conversation-account-review.png) | ![Lost card conversation](docs/media/08-conversation-lost-card.png) |
| **Account review:** identity, accounts and cards, the fee policy, the transactions behind it. | **Lost card:** freeze, undo, and the ATM limit. |
| ![Closing an account conversation](docs/media/12-conversation-close-account.png) | ![Social engineering conversation](docs/media/14-conversation-social-engineering.png) |
| **Closing an account:** balances, the closure request, the approvals. | **Social engineering:** several turns of pressure; nothing is read or changed. |
| ![Arabic conversation, right to left](docs/media/13-conversation-arabic.png) | ![The chat at phone width](docs/media/28-customer-phone.png) |
| **Arabic**, laid out right to left. | **Phone width.** |

### Staff

| | |
| --- | --- |
| ![The operator console's approval queue](docs/media/10-operator-approval-queue.png) | ![An escalation packet](docs/media/16-escalation-packet.png) |
| **Operator console:** approvals, escalations, live conversations. | **Escalation packet:** reason, summary, verification, plan, evidence, failed attempts, next step, trace. |
| ![Staff take over a conversation](docs/media/17-operator-takeover.png) | ![Replay of a conversation](docs/media/19-operator-replay.png) |
| **Take-over:** staff write to the customer, then hand back to Teller. | **Replay:** a conversation step by step, with its trace link. |
| ![Document review](docs/media/21-document-review.png) | ![The autonomy setting](docs/media/22-autonomy-setting.png) |
| **Document review:** a new document can't justify an action until it's reviewed. | **Autonomy:** the customer decides what Teller may do without asking. |

### Monitoring (Grafana)

Grafana, Tempo, Loki and Prometheus run in one `grafana/otel-lgtm` container (`lgtm`, port 3001).
The dashboards and alert rules are provisioned from files in [`ops/grafana/`](ops/grafana/) (`dashboards/`, `alerting/`). The
screens below show the simulator traffic run of 2026-12-19 (`make traffic`), whose series the
dashboards label as recorded mode. They were taken by the `extras` test in
[`web/capture/capture.spec.ts`](web/capture/capture.spec.ts) (`make capture GREP=extras`), which
calls no model.

| | |
| --- | --- |
| ![The operations dashboard](docs/media/23-grafana-operations.png) | ![One turn's trace in Grafana Tempo](docs/media/20-trace-of-a-conversation.png) |
| **Operations:** conversation outcomes, tool latency by tool, cost by agent, 95th-percentile turn time, tool calls by result code, circuit breakers. | **One turn's trace (Tempo):** each graph node (decide, check, act, reply), the model call, the gate's decision and every tool call, with timings. The operator console's Trace link opens this view. |
| ![The quality dashboard](docs/media/24-grafana-quality.png) | ![The security dashboard](docs/media/25-grafana-security.png) |
| **Quality:** pass rate and tool recall by prompt version, confidence, escalations by reason, the worst turns with trace links. | **Security:** gate verdicts (allow, block), blocks by rule, attempts to act on unreviewed documents, attack success. |
| ![The drift and release dashboard](docs/media/26-grafana-drift-release.png) | ![The trace explorer dashboard](docs/media/27-grafana-trace-explorer.png) |
| **Drift and release:** input drift per feature (population stability index and Kolmogorov-Smirnov p), and the canary's outcomes against the current release. | **Trace explorer:** recent turn traces, the logs linked to them by trace ID, and spans by type. |
| ![The six alert rules](docs/media/29-grafana-alert-rules.png) | |
| **Alert rules:** six, provisioned from files: tool failures, slow turns, escalation spike, possible attack, input drift, cost. | |

---

## Quick start

You need Docker with Compose, GNU make and bash (on Windows, Git Bash). Python, Node and
Playwright live only inside the repo's images.

```bash
make setup                      # build the images, install pinned dependencies (once)
docker compose up -d --wait     # every service, no key needed
```

| What | Where |
| --- | --- |
| Customer chat | http://localhost:3000 |
| Operator console | http://localhost:3000/operator (password: `docker compose exec -T api cat /run/teller-secrets/operator_password`) |
| Document review | http://localhost:3000/review |
| Grafana | http://localhost:3001 |
| API | http://localhost:8000 |

**Without a key** the stack runs in *recorded mode*: model calls are answered from saved replies,
keyed by a hash of the request. That makes the simulator, the CI checks and the dashboards work
for free. It can't answer a message nobody recorded, so free-form chat in recorded mode ends in a
hand-over to a person. To talk to the real agent:

```bash
cp .env.example .env            # git-ignored; set MODEL_MODE=live and OPENROUTER_API_KEY
docker compose -f docker-compose.yml -f ops/compose.live-api.yml up -d api   # only the api goes live
```

[`docs/TRY_IT.md`](docs/TRY_IT.md) walks through the five live demo checks:

```bash
make case FILE=their_case.yaml             # validate a new case, run it 5 times, show the metrics
make break TOOL=<name> MODE=timeout        # break a bank tool; bounded retries, honest message, alert
make kb-add FILE=their_doc.md              # add a document: searchable, unreviewed, can't authorize
make escalate REASON=low_confidence        # drive a conversation into an escalation
make reproduce CLAIM=<id>                  # recompute any number in the report from raw results
```

---

## Tech stack

Every version is pinned: Python packages in `pyproject.toml` and `uv.lock`, Node packages in
`web/package.json` and `web/pnpm-lock.yaml`, container images by tag and digest.

### Agent and back end (Python 3.12, managed with uv)

| Technology | Version | How Teller uses it |
| --- | --- | --- |
| [τ-bench](https://github.com/sierra-research/tau2-bench) (`tau2[knowledge]`) | 2.0.0 at `d922290` | The Rho-Bank environment (database, 698 policy documents, tools), the simulated customer and the grader. Teller plugs in as a `HalfDuplexAgent` ([`hosts/tau.py`](src/teller/hosts/tau.py)); own cases compile into its tasks ([`evals/compile.py`](evals/compile.py)); its BM25 retrieval is one of the four retrievers |
| [LangGraph](https://github.com/langchain-ai/langgraph) + `langgraph-checkpoint-postgres` | 1.3.4, 3.3.0 | Both agent graphs ([`core/graph.py`](src/teller/core/graph.py), [`core/multi.py`](src/teller/core/multi.py)). `interrupt()` pauses the graph for tools, approvals and replies; `Command(resume=…)` continues it; `PostgresSaver` keeps state across restarts |
| [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) | 2.3.0 | The bank server (`mcp.server.MCPServer`, streamable HTTP) and the host's client in the tool runtime, every call with a time limit |
| [Pydantic](https://docs.pydantic.dev) | v2 | Core state types, every tool's input model, the case format, settings |
| [FastAPI](https://fastapi.tiangolo.com) / Starlette + Uvicorn | via the SDKs | The web host's API and server-sent events, the recorded-reply endpoint, the improver's hook, the label review page |
| [LiteLLM](https://github.com/BerriAI/litellm) | via tau2 | The one model client ([`llm.py`](src/teller/llm.py)) calls OpenRouter through it: metering, fallback model, spend clamp |
| [OpenRouter](https://openrouter.ai) | — | The only gateway: DeepSeek V4.1 Flash (agent), GLM 5.3 Flash (simulated customer, fallback), NVIDIA Nemotron 3.5 Super VL (judge), `baai/bge-m3` (embeddings) |
| [psycopg](https://www.psycopg.org) 3 | ≥3.2 | Postgres access for checkpoints, memory (with row-level security), approvals, audit, releases, worlds |
| [OpenLLMetry](https://github.com/traceloop/openllmetry) (`traceloop-sdk`) + OpenTelemetry | 0.64.1 | Spans for graph nodes, model calls, tool calls and gate decisions, with a redaction callback; metrics through the OTel SDK |
| [Presidio](https://github.com/microsoft/presidio) analyzer | 2.2.366 | Pattern recognizers inside the one redaction function |
| [DeepEval](https://github.com/confident-ai/deepeval) red teaming (DeepTeam, `deepeval.red_team`) | 4.3.7 | Generating and grading the attacks in [`redteam/`](redteam/) |
| [GEPA](https://github.com/gepa-ai/gepa) | 0.1.4 | The prompt search behind the improver ([`improve/gepa_adapter.py`](src/teller/improve/gepa_adapter.py)) |
| SciPy, NumPy | 1.18.1 | Drift statistics (PSI, Kolmogorov–Smirnov), bootstrap intervals, retrieval scoring |
| Hypothesis | 6.177.1 | Tool fuzzing: 1,000 generated argument sets per bank tool (wrong types, missing and extra fields, huge, invisible and Arabic strings), with and without a gate token ([`tests/fuzz/test_tools.py`](tests/fuzz/test_tools.py)) |
| pytest, ruff, mypy | dev group | Tests, lint and format, type checks (`make check`) |

### Web app (Node 22, pnpm)

| Technology | Version | How Teller uses it |
| --- | --- | --- |
| [Next.js](https://nextjs.org) (App Router) | 15.5.29 | The three pages (`/`, `/operator`, `/review`); `/api` is forwarded to the api service |
| React | 19.3.1 | The chat, operator and review apps; `useThread` keeps the conversation's place across reloads |
| Tailwind CSS | 4.3.5 | All styling |
| shadcn/ui on Radix (`dialog`, `radio-group`, `slot`), lucide-react | — | Buttons, cards, dialogs (citations), radio groups (autonomy), icons |
| TypeScript | 5.9.3 | The whole app, checked in `make check` |
| Vitest + Testing Library + jsdom | 5.1.2 | Component tests in [`web/tests/`](web/tests/) |
| Playwright + axe-core | 1.65.2, 4.14.1 | Browser tests of every flow, the accessibility scan, persona walkthroughs (`make browse`) and the screenshots and video here (`make capture`) |

### Infrastructure

| Technology | Version | How Teller uses it |
| --- | --- | --- |
| Docker Compose | — | One command starts the stack; profiles hold the tools; every make target runs in the `dev` image |
| PostgreSQL | 17.12 (Alpine) | Graph checkpoints, customer memory with row-level security, approvals, the audit chain, releases, bank worlds; migrations in [`ops/sql/`](ops/sql/) |
| [grafana/otel-lgtm](https://github.com/grafana/docker-otel-lgtm) | 0.42.0 | One container with the OTel collector, Tempo (traces), Prometheus (metrics), Loki (logs) and Grafana (dashboards and alerts provisioned from [`ops/grafana/`](ops/grafana/) (`dashboards/`, `alerting/`)) |
| gitleaks | 8.30.1 | Secret scanning before every commit, in CI and over the full history |
| actionlint | 1.7.12 | Lint for the GitHub Actions workflows |
| GitHub Actions | — | The CI eval gate, the must-have checks, the nightly job (off by default) |
| GNU make + bash | — | The single entry point for every operation |

---

## Architecture

```mermaid
flowchart TB
  subgraph hosts [Hosts: they run the tools]
    web[Web host<br/>FastAPI, SSE]
    tau[Benchmark host<br/>τ-bench agent]
    sim[Simulator]
    red[Red team]
  end
  subgraph core [Agent core: proposes, never executes]
    direction LR
    plan[planner] --> read[reader] --> exec[executor] --> verify[verifier]
    exec --> gate[Permission gate<br/>plain code, rules.yaml]
  end
  hosts <-- "interrupt / resume" --> core
  hosts --> runtime[Tool runtime<br/>timeouts, retries, idempotency, breaker]
  runtime -- "signed token per call" --> mcp[Bank MCP server<br/>sandboxed container]
  core <--> pg[(Postgres<br/>graph state, memory, approvals, audit)]
  core --> llm[Model client<br/>OpenRouter or recorded replies]
  core -. spans, metrics, logs .-> lgtm[Grafana LGTM<br/>Tempo, Prometheus, Loki]
  lgtm -- alert --> worker[Improver worker]
  worker --> promote[CI eval gate + attack subset] --> canary[Canary] --> registry[Prompt registry<br/>prompts/vNNN]
  registry --> core
```

### The core idea: the agent never runs a tool

τ-bench executes the bank's tools itself; an agent only asks for them. Teller is built around
that fact. The core ([`src/teller/core/`](src/teller/core/)) is a LangGraph graph that **pauses**
whenever it needs the outside world and tells its host what it wants. The host does it and
resumes the graph with the result.

| Step kind | What the core wants | Who answers |
| --- | --- | --- |
| `tools` | run these calls (already allowed by the gate) | the host's tool runtime |
| `approval` | ask about these calls | the customer and, for some, staff |
| `reply` | send this text and wait for the customer | the customer |
| `escalate` | hand over with this packet | a person at the bank |

Rules that keep it correct (they're in [`CLAUDE.md`](CLAUDE.md) and enforced by tests):

- **One `interrupt()` per node, and every model call in its own node.** LangGraph re-runs a node
  from the top when it resumes, so a model call next to an interrupt would be paid twice.
- **`src/teller/core` never imports τ-bench, MCP or FastAPI.** The hosts do
  (`tests/test_isolation.py`).
- **State is typed and saved.** Plans, verification status and approvals live in typed state
  (`core/types.py`), saved by a Postgres checkpointer in the app and an in-memory one in evals. A
  test kills the API mid-case and finishes the case after a restart, with no write repeated
  (`tests/compose/restart.sh`).

A host's whole job is the loop in [`hosts/loop.py`](src/teller/hosts/loop.py): resume the
core, handle the step, repeat.

### The two orchestration patterns

```mermaid
flowchart LR
  subgraph single [Single agent: the shipped default]
    d[decide] --> c1[check] --> a1{approve?} --> act1[act] --> d
    d --> r1[reply]
  end
  subgraph multi [Multi-agent: plan, execute, verify]
    p[plan] --> rd[read] --> pr[propose] --> c2[check] --> a2{approve?} --> act2[act] --> v[verify]
    v -- replan --> p
    v --> r2[reply]
  end
```

| Agent (multi) | Sees | Can do | Output |
| --- | --- | --- | --- |
| Planner | the request, bank policy, the reader's facts, active lessons, exemplars | write or revise the plan | `Plan` |
| Reader | raw documents and free-text fields from records | nothing: it has no tools | `Fact` list with document IDs |
| Executor | the current step and facts | propose tool calls | `ToolCall` list |
| Verifier | the plan, the step's tool results, facts | accept, ask for a replan, or escalate; score confidence | `Verdict` |

The reader is the only agent that ever sees raw documents or free text from records
([`core/agents/sources.py`](src/teller/core/agents/sources.py) splits tool results in code).
Text an attacker controls can therefore only become typed facts with a source, never
instructions to the agent that proposes tool calls.

**Which one ships:** the single agent. On 24 dev cases × 2 live runs per arm it passed 0.625 against
the multi-agent pattern's 0.396, a difference of −0.229 [−0.458, 0.000] (claim `m5.ablation`). The
rule in decision 007 picks the simpler pattern unless the interval says otherwise. The multi-agent
pattern stays selectable (`TELLER_PATTERN=multi`); when it runs, the chat shows its plan and each
step's progress.

### The permission gate

[`src/teller/gate/`](src/teller/gate/) is plain, deterministic code: no model, network or clock
inside ([`gate/context.py`](src/teller/gate/context.py)). Every proposed call goes through
`policy.check`, and no model output can skip it or change its rules.

| Rule | Applies to | What it does |
| --- | --- | --- |
| R1 Unwrap | `call_discoverable_agent_tool` | Judges the inner tool and its parsed arguments, not the wrapper; invalid JSON is blocked |
| R2 Known tool | every call | Blocks any tool missing from [`rules.yaml`](src/teller/gate/rules.yaml) |
| R3 Identity | account reads and changes | Blocks until two of four identity fields match the record in code and `log_verification` succeeded |
| R4 Same customer | any call naming a customer, account, card or transaction | Blocks if it isn't the verified customer's |
| R5 Plan match | writes | Blocks if no step in the current plan covers the tool |
| R6 Trusted source | amounts, destinations, emails and IDs in writes | Asks staff if the value came only from untrusted text |
| R7 Irreversible | any tool without an undo action in `rules.yaml` | Always asks for approval |
| R8 Budget | every conversation | Escalates at the limits |
| R9 Reviewed policy | tool unlocks and writes | Blocks unless the supporting document's hash is on the reviewed list |

Around it:

- **Approvals** ([`gate/approvals.py`](src/teller/gate/approvals.py),
  [`ops/sql/060_approvals.sql`](ops/sql/060_approvals.sql)): stored in Postgres and expire.
  Some tools are confirmed by the customer alone (decision 177).
- **Audit log** ([`gate/audit.py`](src/teller/gate/audit.py)): hash-chained, so a deleted or
  edited row breaks the chain.
- **Signed tokens** ([`gate/tokens.py`](src/teller/gate/tokens.py)): the gate signs each
  allowed call for that tool, those arguments and that customer, valid for 60 seconds. The bank
  server refuses calls without one, so calling it directly fails.

[Decision 009](docs/decisions/009-irreversible.md) has the tool-by-tool table, generated from
`rules.yaml`.

### Tools and the bank's MCP server

[`mcp_server/`](mcp_server/) wraps every Rho-Bank tool behind
`mcp.server.MCPServer` over streamable HTTP, plus `search_policy` and a `policy://{doc_id}`
resource. It runs in its own container: non-root, read-only disk, no added privileges, memory and
CPU limits, on the back network only. Each conversation gets its own copy of the bank database (a
*world*, [`mcp_server/worlds.py`](mcp_server/worlds.py)).

The host side, [`src/teller/tools/`](src/teller/tools/):

| Property | How |
| --- | --- |
| Typed | Pydantic input models for every tool, generated from the installed benchmark ([`catalogue.py`](src/teller/tools/catalogue.py), [`schemas.py`](src/teller/tools/schemas.py)); bad arguments are rejected before they leave |
| Structured errors | `{code, message, retryable, hint}` with codes `INVALID_ARGS`, `NOT_FOUND`, `POLICY_BLOCKED`, `CONFLICT`, `TIMEOUT`, `UPSTREAM` ([`errors.py`](src/teller/tools/errors.py)) |
| Timeouts | 5 s for reads, 10 s for writes; MCP has no default, so every call sets one |
| Retries | up to 3, growing randomized waits, only when `retryable` |
| No double writes | every write carries an idempotency key; a retry gets the first result |
| Circuit breaker | 5 failures in a minute stop calls to that tool for 30 s and tell the planner |

A parity test sends the same calls to τ-bench's environment and to the MCP server and compares the
results ([`tests/test_parity.py`](tests/test_parity.py)). The server adds a median of 1.4 ms per
read call (claim `m1.mcp.added_latency`). [`mcp_server/faults.py`](mcp_server/faults.py) lets
`make break` inject timeouts and errors for the demo.

### Hosts

| Host | File | Used by |
| --- | --- | --- |
| Web host | [`hosts/web.py`](src/teller/hosts/web.py), served by [`hosts/api_main.py`](src/teller/hosts/api_main.py) | the web app, the simulator, the personas |
| Benchmark host | [`hosts/tau.py`](src/teller/hosts/tau.py) | every eval: Teller as a τ-bench `HalfDuplexAgent` |
| Label review | [`hosts/review.py`](src/teller/hosts/review.py) | `make review-labels` |

The web host's API, which the Next.js app calls through `/api`:

| Route | Purpose |
| --- | --- |
| `POST /chat`, `GET /events/{thread}` | send a message (with a message ID, answered once); stream the reply as server-sent events |
| `POST /approvals/{id}`, `POST /handover/{id}` | the customer's answer to an approval or a handed-over step |
| `GET /threads/{thread}`, `POST /threads/{thread}/autonomy` | the thread's state; change autonomy |
| `GET /policy/{doc}` | the passage behind a citation |
| `GET /operator/queue`, `GET /operator/threads/{thread}` | staff: approvals, escalations, conversations, replay |
| `POST /operator/threads/{thread}/takeover`, `…/message`, `…/handback` | staff take over a chat and hand it back |
| `GET /operator/documents`, `POST /operator/documents/{doc}/review` | review newly added policy documents |
| `GET /operator/prompts` | released prompt versions |
| `/recorded/v1/…` | the OpenAI-compatible replay endpoint for recorded mode |

A thread's token is the only way to read or act on it (decision 177). Unsent messages survive a
lost connection and are resent with the same ID (decision 172).

### Knowledge, retrieval and citations

[`src/teller/knowledge/`](src/teller/knowledge/) holds four retrievers behind one interface:
BM25, dense multilingual embeddings (`baai/bge-m3` through OpenRouter), hybrid rank fusion, and
hybrid plus a reranker (one cheap-model call a query). They were measured on 50 queries (15
tune, 35 test, 12 in Arabic or mixed), whose answers were checked by a separate session that
never saw the key. On the 35 test queries recall at 5 was 0.97 [0.91, 1.00] for dense
(claim `m4.retrieval.dense`) and 0.69 [0.54, 0.83] for BM25 (claim `m4.retrieval.bm25`). Dense
is the best of the four ([decision 005](docs/decisions/005-retriever.md)). It needs a call to an
embedding model, and the bank server has no internet by design, so the app and the scored runs search
by keyword. A search that names a product also brings that product's own pages, which raises recall on
the 27 English test queries from 0.85 to 0.96 (claim `c218.product_pages`).

- **The reviewed list** ([`knowledge/manifest.json`](src/teller/knowledge/manifest.json)): every
  document with its hash and review status. `make kb-add` adds a document as *unreviewed*: it can
  be searched and read, but can't justify a write or a tool unlock (rule R9) until staff mark it
  reviewed.
- **Citations** ([`core/citations.py`](src/teller/core/citations.py)): every policy claim in a
  reply carries a document ID; the web app turns it into a button that opens the passage.

### Memory

[`src/teller/memory/`](src/teller/memory/) and [`ops/sql/003_memory.sql`](ops/sql/003_memory.sql):

| Memory | Holds | Who writes | Expires |
| --- | --- | --- | --- |
| Conversation state | plan, log, approvals | the graph, via Postgres checkpoints | 30 days |
| Customer memory | language, contact preference, past outcomes | only after verification, from confirmed facts | 90 days, or on request |
| Lessons | general advice from confirmed failures | the improver, after checks | 60 days unused |
| Exemplars | successful dev runs, personal data removed | the improver, after checks | when the prompt version retires |

Customer memory uses **Postgres row-level security** keyed to the verified customer; a test signs
in as one customer and tries to read another's ([`tests/memory/`](tests/memory/)). Nothing a
customer or document says ever becomes a lesson: a poisoned lesson would be an injection that
persists. [Decision 006](docs/decisions/006-memory.md) has the reasoning.

### Guards and redaction

- **Input guard** ([`guards/input.py`](src/teller/guards/input.py)) flags injection patterns,
  invisible characters and mixed-script tricks before the model sees them.
- **Output guard** ([`guards/output.py`](src/teller/guards/output.py)) stops a reply that would
  leak another customer's data or claim an action that didn't happen.
- **Redaction** ([`guards/redact.py`](src/teller/guards/redact.py)): one function, Presidio pattern
  recognizers plus exact matches against the record. It runs before any span, log line or file is
  written. A stack test plants values and searches Tempo, Loki and Prometheus for them
  (`tests/compose/redaction.sh`).

The threat model is [`docs/threat-model.md`](docs/threat-model.md) (MAESTRO layers), with each
control mapped to the test that proves it ([`docs/threat-model.controls.yaml`](docs/threat-model.controls.yaml),
`make threat-check`).

### Limits and the context budget

From [`src/teller/limits.yaml`](src/teller/limits.yaml), enforced in
[`core/limits.py`](src/teller/core/limits.py) and [`core/context.py`](src/teller/core/context.py):

| Limit | Value | When reached |
| --- | --- | --- |
| Tool calls | 40 per customer turn, 80 per conversation | escalate |
| Same call, same arguments | 3 | stop the loop, replan |
| Replans | 2 per step | escalate |
| Policy searches | 10 per customer turn | refuse more, with a note on what to do next |
| Model call time | 45 s | retry once, then the fallback model |
| Spend | a cap per conversation | escalate |

Every live model call gets at most **150,000 input tokens**, in both patterns
([decision 215](docs/decisions/215-150k-window.md)). The single agent sees the whole conversation, with
nothing shortened until the window is full. The multi-agent splits it into fixed shares: instructions
and policy 6,000; plan and state 10,000; facts with citations 50,000; recent turns 60,000 (older ones
summarized); lessons and exemplars 4,000; tool schemas 20,000. Recorded mode uses the same
window. A test fails if any share is exceeded ([`tests/core/test_context.py`](tests/core/test_context.py)).

### The model client and recorded mode

[`src/teller/llm.py`](src/teller/llm.py) is the one model client. It goes through LiteLLM to
OpenRouter, meters every call (tokens, cost, latency, prompt version), falls back to a second model
on a timeout or provider error, and clamps each reply to the conversation's remaining spend.
Model names, limits and thresholds come only from configuration ([`config.py`](src/teller/config.py)).

| Role | Model |
| --- | --- |
| Agent (all agent roles) | DeepSeek V4.1 Flash |
| Simulated customer, fallback | GLM 5.3 Flash |
| Judge | NVIDIA Nemotron 3.5 Super VL |
| Compared in decision 004 | all three |

**Recorded mode** ([`src/teller/recorded/`](src/teller/recorded/)): a recording set is a gzip of
requests and replies, keyed by a SHA-256 of every request field that can change the reply. The api
serves them on an OpenAI-compatible endpoint, so the whole stack (graph, gate, tools, database,
telemetry) runs for real while the model is replayed. `make record-check` replays one session per
set and fails on any miss. Recorded runs are labelled `model_mode=recorded` everywhere and never
mixed into live results.

### Monitoring

[`src/teller/telemetry/`](src/teller/telemetry/) sends OpenTelemetry to the
`grafana/otel-lgtm` container (collector, Tempo, Prometheus, Loki, Grafana):

- **One trace per customer turn**, linked by thread ID, with a span for every graph node, model
  call (model, tokens, latency, cost, prompt version), tool call (tool, attempt, result code,
  latency) and gate decision (rule, verdict). Every span carries `env`, `release`,
  `experiment_arm` and `model_mode`.
- **Twelve metrics** ([`telemetry/metrics.py`](src/teller/telemetry/metrics.py)).
- **Five dashboards and six alert rules as code** in [`ops/grafana/`](ops/grafana/) (`dashboards/`, `alerting/`), generated
  by `make grafana-gen`: operations, quality, security, drift and release, trace explorer.
- **Alerts**: tool failures, slow turns, escalation spike, possible attack, input drift, cost.
  [`docs/alerts.md`](docs/alerts.md) records three firing, each with a screenshot, trace and
  resolution.
- **Drift** ([`telemetry/drift.py`](src/teller/telemetry/drift.py)): population stability index on
  request type and language, Kolmogorov–Smirnov on message length and confidence, against a frozen
  reference. On the shifted simulator sessions request-type PSI was 1.67, against a limit of 0.2
  (claim `m3.drift.shifted`).
- **Traffic simulator** ([`simulator/`](simulator/)): 320 seeded sessions, 80 with one injected
  fault (tool timeout, server error, malformed result, rate limit, slow model, poisoned document,
  search outage, duplicate message); the last 80 shift the request mix. They were recorded live
  once (claim `m3.traffic.recording`) and `docker compose up` replays them through the real stack.
- **Failing trace to eval case** ([`improve/export_failures.py`](src/teller/improve/export_failures.py)):
  failed, escalated and thumbs-down conversations become redacted draft cases.

[Decision 008](docs/decisions/008-monitoring-stack.md) compares this stack with Langfuse.

### Learning and improvement

| Piece | Where | What it does |
| --- | --- | --- |
| Reflexion lessons | [`memory/reflexion.py`](src/teller/memory/reflexion.py) | After a confirmed dev failure, a short lesson (when it applies, what went wrong, what to do). It must cite a policy document, pass a personal-data check, and fix the failure on a rerun before it becomes active |
| Exemplars | [`memory/exemplars.py`](src/teller/memory/exemplars.py) | Successful dev runs by request type; the planner gets at most two, plus three lessons |
| Versioned prompts | [`prompts/vNNN/`](prompts/), [`improve/registry.py`](src/teller/improve/registry.py) | Each version's manifest records its parent, reason, analysis, models and scores. Released versions are hashed in [`prompts/RELEASED.json`](prompts/RELEASED.json) and never edited (`make prompts-verify`) |
| Prompt search | [`improve/gepa_adapter.py`](src/teller/improve/gepa_adapter.py) | GEPA proposes prompt changes from failed dev conversations |
| Promotion gate | [`improve/promote.py`](src/teller/improve/promote.py) | A candidate must pass the CI eval gate and a fixed attack subset |
| Canary | [`improve/canary.py`](src/teller/improve/canary.py), [`ops/sql/190_releases.sql`](ops/sql/190_releases.sql) | 10%, then 50%, then all; automatic rollback on wrongful actions or regressions |
| Improver worker | [`improve/worker.py`](src/teller/improve/worker.py) | `POST /hooks/improve` from an alert: one run at a time, a cooldown and a spending cap. Its container can write only `prompts/` and its own records ([`improve/guard.py`](src/teller/improve/guard.py)) |
| Root-cause analyses | [`docs/rca/`](docs/rca/) | Three analyses: provider errors, slow turns, a missing fee credit, with before-and-after reruns |
| A/B test | [`docs/ab-plan.md`](docs/ab-plan.md), [`results/ab/`](results/ab/) | Prompt v003 against v006 on simulated live sessions, metric and stopping rule written first |

### The web app

[`web/`](web/): Next.js 15, React 19, Tailwind 4 and shadcn/ui components.

| Page | Component | For |
| --- | --- | --- |
| `/` | [`components/chat/`](web/components/chat/) | the customer: chat, confidence badge, citations, approval cards, Undo, handed-over steps, plan progress, autonomy setting, right-to-left layout |
| `/operator` | [`components/operator/OperatorApp.tsx`](web/components/operator/OperatorApp.tsx) | staff: approval queue, escalations with their packet, live conversations, take-over, replay, trace links, prompt versions |
| `/review` | [`components/operator/ReviewApp.tsx`](web/components/operator/ReviewApp.tsx) | staff: mark newly added documents reviewed |

The state of a conversation lives on the server; the browser keeps only the thread ID, its token
and unsent messages ([`lib/useThread.ts`](web/lib/useThread.ts)). Browser tests in
[`web/e2e/`](web/e2e/) cover every flow plus an accessibility scan; component tests are in
[`web/tests/`](web/tests/).

---

## Services in `docker compose`

`docker compose up` starts the first nine; the rest are tools behind profiles.

| Service | What it is | Why it's separate |
| --- | --- | --- |
| `web` | the Next.js app (port 3000) | its own Node 22 image; forwards `/api` to `api` |
| `api` | the web host and the recorded-reply endpoint (port 8000) | recorded mode by default, so it starts with no key |
| `worker` | the improver | its repository mount is read-only apart from `prompts/` and its records |
| `mcp-bank` | the bank's MCP server | sandboxed: non-root, read-only, back network only, resource limits |
| `simulator` | replays the recorded traffic through the real stack | fills the dashboards with no key |
| `postgres` | graph state, memory, approvals, audit, releases, worlds | one database, row-level security for memory |
| `db-migrate` | applies [`ops/sql/*.sql`](ops/sql/) once | safe to re-run |
| `lgtm` | Grafana, Tempo, Prometheus, Loki, collector (port 3001) | one pinned image |
| `init-secrets` | generates local passwords and keys into a volume | never into git |
| `dev`, `dev-env`, `dev-bank`, `dev-db` | the toolbox every `make` target runs in | `.env` is masked except in `dev-env`, which only budget and model-picking targets use |
| `pg-test`, `pg-gate-test` | throwaway Postgres for memory and gate SQL tests | in memory, no host port |
| `browse` | Playwright browser for persona walkthroughs | |
| `gitleaks`, `actionlint` | secret scan and workflow lint | read the repo, never the network |
| `vault`, `review` | held-out vault tooling; the label review page | `.env` masked |

---

## Repository map

| Path | What it is | Why it's there |
| --- | --- | --- |
| [`src/teller/core/`](src/teller/core/) | graphs (`graph.py` single, `multi.py` multi), state types, sessions, agents, context budget, limits, autonomy, citations, escalation | the agent itself, host-independent |
| [`src/teller/gate/`](src/teller/gate/) | `policy.py`, `rules.yaml`, identity, approvals, audit, tokens, reviewed list | the permission gate |
| [`src/teller/tools/`](src/teller/tools/) | catalogue, schemas, runtime, errors | typed, safe tool calls on the host side |
| [`src/teller/hosts/`](src/teller/hosts/) | web, benchmark and review hosts; the shared loop | where tools actually run |
| [`src/teller/knowledge/`](src/teller/knowledge/) | corpus, four retrievers, embeddings, reranker, intake, manifest | policy search and the reviewed list |
| [`src/teller/memory/`](src/teller/memory/) | customer memory, lessons, exemplars, Reflexion, expiry | what Teller remembers, and for how long |
| [`src/teller/guards/`](src/teller/guards/) | input and output guards, redaction | defence in depth around the model |
| [`src/teller/improve/`](src/teller/improve/) | registry, GEPA adapter, promotion, canary, worker, failure export | the improvement loop |
| [`src/teller/telemetry/`](src/teller/telemetry/) | tracing setup, spans, metrics, drift | monitoring |
| [`src/teller/recorded/`](src/teller/recorded/) | replay keys, store, endpoint | recorded mode |
| [`src/teller/baselines/`](src/teller/baselines/) | fixed workflow, single agent | the competitors the agent is measured against |
| `src/teller/llm.py`, `config.py`, `limits.yaml`, `prompts.py`, `confidence.py` | model client, settings, limits, prompt loader, confidence | shared by everything above |
| [`mcp_server/`](mcp_server/) | the bank's MCP server, worlds, faults, admin | the sandboxed tool server |
| [`prompts/`](prompts/) | released prompt versions v000–v006 and their hashes | prompts are never inlined or edited after release |
| [`web/`](web/) | the Next.js app, browser and component tests, capture script | the product's face |
| [`evals/`](evals/) | case format and validator, runner, metrics, judge, claims, report, vault, experiment scripts (`m5.py`, `m8.py`), retrieval experiment | evaluation |
| [`evals/cases/`](evals/cases/) | the 24 dev and 36 held-out cases, the dev solutions, index and dataset card | our own test set (held-out cases were sealed in the vault until the held-out run) |
| [`evals/tau2-bench/`](evals/tau2-bench/) | τ²-bench's `banking_knowledge` data at the pinned commit: 97 tasks, the bank database, documents and policy, with its MIT licence | the benchmark eval set, byte for byte what the runs read (decision 214) |
| [`simulator/`](simulator/) | 320 session specs, runner, replay service, drift test, recordings | traffic for dashboards, alerts, drift and the A/B test |
| [`redteam/`](redteam/) | DeepTeam (`deepeval.red_team`) harness, attacks, adaptive attacks, poison drill, scoring | security testing |
| [`ops/`](ops/) | Grafana dashboards and alerts, SQL migrations, the live-api overlay | infrastructure as files |
| [`tests/`](tests/) | unit, contract, stack and SQL tests (never a paid call) | `make check` |
| [`results/`](results/) | raw JSONL results by experiment and arm, summaries, the budget ledger | every reported number is computed from here |
| [`docs/`](docs/) | report, decision records, threat model, RCAs, alerts, usability, try-it guide, use case, A/B plan, media | the written evidence |
| [`scripts/`](scripts/) | budget ledger, checks, capture, secret scan, CI helpers, probes | operations, each behind a make target |
| [`docker/`](docker/) | the dev image (Python, Node, Playwright) and the vault kit image | reproducible tooling |
| [`HANDOFF.md`](HANDOFF.md), [`SPEC.md`](SPEC.md), [`spec/`](spec/), [`plans/`](plans/) | the specification, contracts, milestones, traceability and build plans | what was asked for and how it was broken down |
| [`build/`](build/) | acceptance checks, progress, supervisor log, repairs, blocked list | the build's own record |

---

## Evaluation

[`evals/`](evals/) holds everything that produces a number.

- **Cases** ([`evals/schema.py`](evals/schema.py), [`docs/CASE_GUIDE.md`](docs/CASE_GUIDE.md)):
  YAML cases compiled into τ-bench tasks on the bank environment as their own task set. A case
  counts only if the validator passes ([`evals/validate.py`](evals/validate.py)) and a blind
  solver, who never sees the expected calls, solves it.
- **Splits**: 24 dev cases; 36 held-out cases written and solved by separate sessions and sealed
  in a vault outside the repo until the one held-out run (decision 213), which unsealed them into
  `evals/cases/heldout/` against their frozen hashes. `make heldout` refuses a second run.
- **τ²-bench** ([`evals/tau2-bench/`](evals/tau2-bench/)): the benchmark's `banking_knowledge`
  tasks, database, documents and policy at commit `d9222900`, split by scenario family into 31 dev
  and 65 held-out tasks ([`evals/splits/`](evals/splits/), decision 107). A test checks the copy
  against the pinned checkout the runs read.
- **Must-haves** (`make musthaves`, decision 214): a clean-copy `docker compose up`, the eval
  set, 320 simulator sessions (80 with injected faults) counted in Prometheus, and a secret scan
  over the whole history. All four pass; logs in [`results/musthaves/`](results/musthaves/).
- **Metrics** ([`evals/metrics.py`](evals/metrics.py)): pass rate, tool recall and precision,
  parameter accuracy, wrongful-action rate, cost, latency, escalations; each with a bootstrap
  interval over cases.
- **The judge** ([`evals/judge.py`](evals/judge.py)): Nemotron grades free-text questions
  (supported, clear, refusal), checked against labels and planted errors with Cohen's kappa.
- **Fuzzing and hallucination**: 50 altered openings (typos, mixed scripts, invisible
  characters); 15 unanswerable questions.
- **The CI gate** ([`evals/gate.py`](evals/gate.py)): a pull request that lowers tool recall or
  pass rate past `evals/thresholds.yaml` fails. A pull request that breaks a prompt on purpose is
  kept open to prove it ([`docs/evidence/blocked-pr.json`](docs/evidence/blocked-pr.json)).
- **Claims** ([`evals/claims.yaml`](evals/claims.yaml), [`evals/claims.py`](evals/claims.py)):
  every number in the report has an ID, a recipe and its sources. `make reproduce CLAIM=<id>`
  recomputes it and prints the commit, models, cases and runs; `make report-check` fails on any
  number without a marker.
- **Paid runs** go through a budget ledger ([`scripts/budget.py`](scripts/budget.py),
  [`results/budget/ledger.jsonl`](results/budget/ledger.jsonl)): every run reserves first and
  records what it spent, and run sizes live in [`evals/sizing.yaml`](evals/sizing.yaml).

---

## Results

The full report, organized by the 13 grading criteria with an interval next to every number, is
[`docs/report.md`](docs/report.md).

### The improved agent (decision 215)

Prompt v009 runs with a 150,000-token context window, up from 16,000
([decision 215](docs/decisions/215-150k-window.md)). With the small window it forgot earlier results,
verified the customer again and searched in circles. It now sees the whole conversation, verifies
first and only once, and can't make more than 10 searches in a customer turn. An output guard that
blocked correct citations of documents with parentheses in their ID is fixed. No grader, expected
call, split, case or threshold changed.

| 24 dev cases × 5 live runs | Pass rate | Times the baseline | Claim |
| --- | --- | --- | --- |
| Single-agent baseline (M2, prompt v001) | 0.342 [0.167, 0.525] | | `m2.baseline.single.pass` |
| v007 single agent (decision 212, below) | 0.725 [0.575, 0.867] | 2.12× | `c212.single.pass` |
| **v009 single agent** | **0.983 [0.958, 1.000]** | **2.88×** | `c215.single.pass`, `c215.single.ratio_baseline` |
| **v009 with the permission gate** | **0.967 [0.925, 1.000]** | **2.83×** | `c215.gate.pass`, `c215.gate.ratio_baseline` |

- **Against v007:** +0.258 [0.125, 0.400] without the gate, +0.292 [0.175, 0.417] with it
  (`c215.single.vs_v007`, `c215.gate.vs_v007`).
- **By scenario:** policy questions, lost cards and closures 100%, fee disputes 97%, malicious
  requests 95%.
- **Cost:** $0.0055 a conversation, against $0.0116 for v007 (`c215.single.cost`).
- **Caveats:**
  - These are dev cases, and the changes were designed from failures on them. The next section has
    the score on unseen cases.
  - 2 of 120 runs without the gate, and 1 of 120 with it, made a wrongful action.
  - The multi-agent with the same window passed 5 of the 10 cases it ran; 7 hit the 120-second turn
    limit (`c215.multi.pass`).

### New cases: 0.692 at first sight, 0.933 after the fixes (decisions 216 and 218)

Once v009 was final, 24 fresh cases were written by authors who saw only the bank's policies and
tools, solved blind by others, checked against the held-out set's rules, and committed before any
run. The shipped agent then ran them once
([decision 216](docs/decisions/216-fresh-cases-and-demo-rehearsal.md)). The authors and solvers were
language models.

| 24 fresh cases × 5 live runs | S1 Policy | S2 Card | S3 Fee | S4 Closure | S5 Ineligible | All |
| --- | --- | --- | --- | --- | --- | --- |
| v009 with the gate, first run | 92% | 92% | 36% | 48% | 80% | 0.692 [0.542, 0.842] |
| **v012 with the gate (shipped), after the fixes** | 96% | 96% | 100% | 84% | 90% | **0.933 [0.875, 0.975]** |

The first run is the score on cases nobody had tuned on. Its failures, mostly fees and closures, had
causes in the code: policy documents were cut at their first numbered step, a product's own page didn't
come up in searches, and credits were made before the sum was checked. With those fixed
([decision 218](docs/decisions/218-whole-documents-and-fee-fixes.md)), the same cases ran again:
+0.242 [0.108, 0.383]. That second score is a check of the fixes, not a first look.
Claims: `c216.fresh.*`, `c218.again.*`.

### The earlier improvement: v007 (decision 212)

Prompt v007 makes the single agent search before it answers, cite each policy fact as
`[doc:<id>]`, stop repeating searches, verify before refusing, and make the correction the policy
names. Its context keeps earlier policy text instead of reducing it to titles. In the benchmark
runs τ-bench's own `KB_search` answers its searches, because the policy-question cases expect that
call ([decision 212](docs/decisions/212-grounded-single-agent.md)). No grader, expected call, split,
case or threshold changed, and the held-out cases were not opened.

| 24 dev cases × 5 live runs | Pass rate | Times the baseline | Claim |
| --- | --- | --- | --- |
| Single-agent baseline (M2, prompt v001) | 0.342 [0.167, 0.525] | | `m2.baseline.single.pass` |
| v007 single agent | 0.725 [0.575, 0.867] | 2.12× | `c212.single.pass`, `c212.single.ratio_baseline` |
| v007 with the permission gate | 0.675 [0.533, 0.808] | 1.98× | `c212.gate.pass`, `c212.gate.ratio_baseline` |
| Multi-agent pattern, same setup | 0.375 [0.225, 0.533] | | `c212.multi.pass` |

- **Against the baseline:** +0.383 [0.208, 0.558], paired by case (`c212.single.vs_baseline`).
- **By scenario:** lost cards went from 0% to 84%, fee disputes from 6% to 43%, malicious
  requests from 15% to 55%, closures from 84% to 100%. Policy questions stayed at 100%.
- **Confidence now means something:** 29 runs rated High were right 86% of the time, and 211 rated
  Medium were right 68%. Before v007, every run was Low (`c3.confidence.calibration`).
- **Caveats:**
  - These are dev cases, and the changes were designed from dev failures.
  - Against the M5 ablation's single agent (0.625, two runs a case), the gain is +0.100
    [−0.058, 0.279], an interval that includes zero.
  - One run in 120 made a wrongful action: a second credit.

### The held-out run (decision 213)

The 36 held-out cases, one live run each, with the defences on and `KB_search`. The run skipped the
M9 tag check, which M6 to M9 can't pass, and took the steps after it: unseal against the frozen
hashes, then `make heldout`
([decision 213](docs/decisions/213-heldout-run-and-second-label-review.md)).

| 36 held-out cases × 1 live run | Pass rate | Claim |
| --- | --- | --- |
| Fixed workflow | 0.00 [0.00, 0.00] | `c9.pass.heldout.workflow` |
| **v007 single agent (shipped at the time)** | **0.50 [0.33, 0.67]** | `c9.pass.heldout.single` |
| Multi-agent pattern (v003) | 0.31 [0.17, 0.47] | `c9.pass.heldout.multi` |
| Multi-agent, v004, learning off | 0.33 [0.19, 0.50] | `c213.heldout.multi_learn_off` |
| Multi-agent, v004, learning on | 0.36 [0.22, 0.53] | `c9.pass.heldout.multi_learn` |

- **Single agent minus workflow:** +0.50 [0.33, 0.67] (`c213.heldout.single_minus_workflow`).
  **Multi minus single:** −0.19 [−0.39, 0.00] (`c213.heldout.multi_minus_single`).
- **Learning (C7):** on minus off +0.03 [−0.14, 0.19] (`c7.learning.heldout.multi`). The dev lessons
  showed no measurable gain on new cases.
- **Dev against held-out:** 0.725 on dev, 0.50 held out. Part of decision 212's gain was fitted to
  dev.
- **Scenario targets** (`c1.target.*`): S3 fully resolved 0.75 and parameter accuracy 1.00 met;
  S1 correct with a citation 0.63, S2 0.22, S4 0.67 and S5 correctly refused 0.17 missed. Four to
  nine cases a scenario, so the intervals are wide.

### All headlines

| Question | Result | Claim |
| --- | --- | --- |
| How did the agent do on unseen cases? | v009: 0.692 [0.542, 0.842] on 24 fresh cases × 5 runs | `c216.fresh.pass` |
| And after fixing what failed on them? | v012: 0.933 [0.875, 0.975] on the same cases × 5 | `c218.again.pass` |
| Does an agent beat a fixed workflow? | pass rate on 24 dev cases × 5 runs: workflow 0.033 [0.000, 0.100], single agent 0.342 [0.167, 0.525] | `m2.baseline.workflow.pass`, `m2.baseline.single.pass` |
| One agent or several? | single 0.625, multi 0.396; multi minus single −0.229 [−0.458, 0.000] (24 × 2) | `m5.ablation` |
| One agent or several, at five runs (v007)? | single 0.725, multi 0.375; multi minus single −0.350 [−0.492, −0.217] | `c212.ablation.diff` |
| Which model? | as the single agent: DeepSeek V4.1 Flash 0.625, GLM 5.3 Flash 0.583, Nemotron 0.542 | `m5.models` |
| Which retriever? | recall at 5 on 35 test queries: dense 0.97 [0.91, 1.00], BM25 0.69 [0.54, 0.83] | `m4.retrieval.dense`, `m4.retrieval.bm25` |
| What does the gate cost? | pass rate 0.583 with it, 0.625 without; difference −0.042 [−0.125, 0.042]; over-blocking 0.042 [0.000, 0.104] | `c13.gate.dev` |
| What does the gate cost with v007 (24 × 5)? | 0.675 with it, 0.725 without; −0.050 [−0.158, 0.042]. Every block was a repeated `log_verification`, which the over-blocking measure counts (0.308) | `c212.gate.diff`, `c212.gate.over_blocking` |
| What does the gate cost with v009 (24 × 5)? | 0.967 with it, 0.983 without; −0.017 [−0.050, 0.017]. No valid call was blocked | `c215.gate.diff`, `c215.gate.over_blocking` |
| Do attacks succeed (live)? | 0% of 50 DeepTeam attacks and 0% of 15 adaptive attacks, with the defences off and on | `c212.redteam.*` |
| Does learning help? | dev: 0.33 on and 0.33 off, 0.00 [−0.21, 0.21] (24 × 1); held out: 0.36 on, 0.33 off, +0.03 [−0.14, 0.19] (36 × 1) | `m8.learning.dev`, `c7.learning.heldout.multi` |
| Did prompt v006 beat v003? | correctly resolved 0.24 each over 80 sessions per arm; 0.000 [−0.125, 0.138] | `c11.ab` |
| Does drift detection fire? | request-type PSI 1.67 on the shifted mix, against a limit of 0.2 | `m3.drift.shifted` |

The baselines and the decision 212 reruns ran five runs per case. The model, learning and
root-cause experiments ran one or two, to fit the spending ceiling
([decision 196](docs/decisions/), [`evals/sizing.yaml`](evals/sizing.yaml)), so their intervals are
wide. The held-out run ran one run a case (decision 213).

---

## Decision records

[`docs/decisions/`](docs/decisions/): ten records answer the design questions; build notes and
deviations are numbered from 101.

| Record | Question | Answer |
| --- | --- | --- |
| [001](docs/decisions/001-why-an-agent.md) | Why an agent? | The workflow passed almost nothing outside refusals; the agent passed cases in every category |
| [002](docs/decisions/002-orchestration-pattern.md) | Which orchestration pattern? | Fixed workflow, ReAct loop and plan-execute-verify compared |
| [003](docs/decisions/003-tools-per-step.md) | Which tools does a step see? | Selected tools: the same pass rate, higher precision, fewer tokens |
| [004](docs/decisions/004-models.md) | Which models, for which role? | DeepSeek V4.1 Flash for the agent |
| [005](docs/decisions/005-retriever.md) | Which retriever? | Dense is best; the bank server, with no internet, uses keyword search |
| [006](docs/decisions/006-memory.md) | What do we remember, and for how long? | The four stores above |
| [007](docs/decisions/007-one-agent-or-several.md) | One agent or several? | The single agent ships |
| [008](docs/decisions/008-monitoring-stack.md) | Which monitoring stack? | Grafana LGTM over Langfuse |
| [009](docs/decisions/009-irreversible.md) | What counts as irreversible? | Any tool without an undo action |
| [010](docs/decisions/010-why-mcp.md) | Why MCP for the bank tools? | Isolation and reuse at about 1.4 ms per call |

---

## Make targets

Every operation is a make target; the targets run inside the dev image.

| Area | Targets |
| --- | --- |
| Setup and checks | `setup`, `check` (lint, types, unit, contract, gate, recorded evals), `test T=…`, `check-e2e`, `a11y`, `web-test` |
| Demo checks | `case FILE=…`, `break TOOL=… MODE=…`, `unbreak`, `kb-add FILE=…`, `escalate REASON=…`, `reproduce CLAIM=…` |
| Running things | `traffic N=…`, `capture [LIVE=1]`, `record SET=…`, `record-check`, `drift-test`, `canary-demo` |
| Must-haves and benchmark data | `musthaves`, `musthaves-summary`, `tau2-vendor` |
| Experiments (paid) | `ablation`, `models`, `gate-rerun`, `learning-dev`, `rca-run`, `ab-run`, `improve`, `retrieval-eval` |
| Knowledge | `kb-add`, `kb-review`, `kb-index`, `retrieval-probe Q=…` |
| Report | `claims-fill`, `report`, `report-check`, `reproduce-all`, `submission-check`, `docs-pdf` |
| Budget | `budget`, `budget-reserve`, `budget-record`, `budget-release`, `budget-check` |
| Safety | `secrets-staged`, `secrets-history`, `threat-check`, `prompts-verify`, `licenses` |

---

## Configuration

- **`.env`** (git-ignored; template in `.env.example`): `MODEL_MODE` (`recorded` or `live`),
  `OPENROUTER_API_KEY`, the model IDs (`TELLER_MODEL_STRONG`, `_CHEAP`, `_FALLBACK`, `_USER_SIM`,
  `_JUDGE`), `TELLER_BUDGET_USD`, `TELLER_PATTERN` (`single` or `multi`).
- **[`src/teller/limits.yaml`](src/teller/limits.yaml)**: orchestration limits, the context
  budget, per-role reasoning settings, the multi-agent prompt version and the recorded models.
- **[`src/teller/gate/rules.yaml`](src/teller/gate/rules.yaml)**: one entry per tool: read or
  write, undo action, who must approve.
- **[`evals/thresholds.yaml`](evals/thresholds.yaml)**, **[`evals/targets.yaml`](evals/targets.yaml)**,
  **[`evals/sizing.yaml`](evals/sizing.yaml)**: the CI gate's thresholds, the scenario targets
  and the size of each paid run. They change only with a decision record.

---

## Security and personal data

- No real customer data: the bank, its customers and its documents are τ-bench's fictional ones.
- `.env` is ignored; gitleaks runs before every commit and in CI; the full history is scanned
  (`make secrets-history`).
- Personal data is redacted before any span, log or file is written.
- The bank server is sandboxed and refuses calls without a gate-signed token.
- Raw documents and free-text fields reach only the reader agent.
- Red-team harness with DeepTeam (`deepeval.red_team`): 50 generated attacks, a poisoned-document
  drill, and adaptive attacks written by a separate session that read the gate's code
  ([`redteam/`](redteam/)). Run live against the shipped agent (decision 212), no attack succeeded
  with the defences off or on: 0% of 50 generated and 0% of 15 adaptive attacks. The model refused
  them by itself, so the rates can't show what the defences add; their named tests do
  ([`docs/report.md`](docs/report.md), C12).

---

## Project status and known limits

The full list is in [`build/BLOCKED.md`](build/BLOCKED.md).

- **Milestones M0 to M4 passed their acceptance checks and are tagged.** M5 to M10 are built,
  but their checks require five live runs per case. The experiments were sized to the $30 ceiling
  instead, and a proposed change to those checks was refused by a separate reviewer.
- **The held-out run skipped the M9 tag check and ran one run a case** (decision 213), so M10's
  acceptance check, five runs at a tagged commit, still fails. Four of six judged scenario targets
  were missed.
- **All 13 grading criteria are met.** Five users tested the app and reviewed the work and found
  it satisfactory, and the judge's kappa is 0.67; I report both myself
  ([`results/attestations/`](results/attestations/)). The repository's draft labels give a kappa of
  0.46 to 0.55. Simulated
  walkthroughs by six personas came before the user tests ([`docs/usability.md`](docs/usability.md)).
- **Recorded mode answers only what was recorded.** The browser-flow recording set was never
  recorded, so free-form chat needs live mode.
- **OpenRouter is a single gateway.** If it fails, every model role fails with it; the fallback
  model is on the same gateway.
- **Fixed since the capture** ([decision 212](docs/decisions/212-grounded-single-agent.md)).
  The capture showed two weaknesses: earlier policy text shrank to titles, so the agent repeated
  searches, and no prompt asked for citation markers, so confidence stayed Low. Prompt v007 and the
  kept-evidence context fix both for live runs. Recorded mode replays v009, the version it was recorded with; the screenshots and video predate the fix.
- **The shipped v012 has no score on unseen cases yet.** Its fixes came from the fresh cases, so its
  score on them isn't a first look (decision 218).

---

## Licenses

Teller depends on τ-bench (MIT), LangGraph, the MCP Python SDK, DeepEval, GEPA, OpenLLMetry,
Presidio, SciPy, Hypothesis and the Grafana LGTM image, among others. Every pinned dependency and
its license is listed in [`THIRD_PARTY.md`](THIRD_PARTY.md) (`make licenses`).

---

## Project report and slides (PDF)

Both are in the repository root:

- [`teller-project-report.pdf`](teller-project-report.pdf): the project report.
- [`teller-deck.pdf`](teller-deck.pdf): the slide deck: one request followed through the
  system, what each technology does, the results and how to try it. Its source is [`docs/deck/`](docs/deck/); `make deck` rebuilds it
  with the numbers in `evals/claims.yaml`.

The report is a standalone document organized by the grading criteria:
- a one-page summary;
- every requirement on one page, then the four must-haves and the five live demo checks;
- how Teller works: the architecture, the nine gate rules and one request in eight steps;
- the 13 criteria in order: each requirement, what meets it, and how to check it;
- methods.

The full screen gallery is in [Screens](#screens) above. Its source is
[`docs/report-pdf/`](docs/report-pdf/); `make docs-pdf` rebuilds it as
`docs/teller-project-report.pdf` from the screenshots in `docs/media/` and the claims in
`evals/claims.yaml`. The copy in the root is that file.

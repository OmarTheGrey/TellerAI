# Milestones: the work inside M0 to M10

The milestone prompts in `HANDOFF.md` say what each milestone delivers. This file breaks each into work packages in the order they should be done, says what to prove before moving on, and records the traps found while writing the spec. Rubric IDs such as C4.c refer to `spec/03-traceability.md`. Section numbers refer to `spec/01-contracts.md`.

## Rules for every milestone

1. **Read first:** your milestone here, the contract sections it names, and the hand-off sections its prompt names.
2. **One work package at a time.** Write its failing test, make it pass, run `make check`, commit, tick it in `build/PROGRESS.md`. A retry or a later session starts from that file.
3. **Stay inside the milestone.** Don't build ahead. Later milestones depend on the contracts, not on early versions of their own code.
4. **Paid runs** go through the runner and hold a budget reservation. If the ledger refuses, don't work around it: record it in `build/BLOCKED.md`.
5. **When the spec is wrong**, follow the installed code, write a note numbered from 101 in `docs/decisions/`, and go on.
6. **When a check can't pass honestly**, leave it failing and explain in `build/BLOCKED.md`. Never weaken it.
7. **Recordings.** If your milestone changed what the agent sends to a model (prompts, tools shown, retrieval, anything in a request), re-record the `ci12` and `e2e` sets as your last work package, or `make check` will fail on a replay miss. Leave the `traffic` set alone unless your milestone says otherwise.
8. **CI.** From M3 on, finish with `make ci-push` and commit the evidence file it saves.
9. **Acceptance** is in `build/accept/`, written before you and locked. "Acceptance must observe" below is what the acceptance author was asked to test; read the real script to see what it does.

## M0: Foundation

**Goal:** a repo where one command starts a healthy stack with no key, secrets can't be committed, and every fact the design rests on is proven by a test. Covers the first and fourth must-haves.

| # | Work package | Prove |
| --- | --- | --- |
| 0.1 | The `dev` image (Python 3.12, uv, Node 22, pnpm) and the Makefile skeleton: `setup`, `check`, `test`, `accept`. `SHELL := bash`, `MSYS_NO_PATHCONV=1`. Dependencies and caches in named volumes | `make check` runs from Git Bash on this host and inside CI |
| 0.2 | Python project with ruff, mypy and pytest. Install the pinned versions, the benchmark from its commit with the `knowledge` extra. Commit `uv.lock` | Lock resolves. If a pin can't, take the nearest version that does and record it |
| 0.3 | `tests/test_contracts.py`: every row of section 1, plus the hand-off's list (the MCP server class, the red-team class names, `gepa.optimize`, `PostgresSaver`) | Each fact has its own test with a message that says what to change if it fails |
| 0.4 | `docker-compose.yml` with the seven services of section 17 as placeholders with real health checks. Images pinned, including the Grafana stack's tag. Passwords and keys generated on first start into an ignored volume | `docker compose up --wait` ends healthy with no `.env` |
| 0.5 | Recorded mode (section 3): the replay endpoint, the request key, the clear miss | A request replays; an unknown one fails by name; one session run twice makes identical keys |
| 0.6 | Secret scanning from a pinned image: `.gitleaks.toml`, the commit hook installed by `make setup`, `secrets-staged`, `secrets-history` | A fake secret created at test time is caught. No fake secret is ever committed |
| 0.7 | `scripts/budget.py` and the ledger (section 11) | Reserve, record, refuse over the ceiling, drop in order, never drop a protected row |
| 0.8 | Supervisor targets: `ready`, `env-check`, `models-pick`, `ci-secrets`, `checkpoint-m0`, `ci-ledger`, `budget-check`, `allow-rule`, `repair-review`, `repair-accept`, `ci-push`, `publish`, `agent-guard` | `ready`, `env-check` and `models-pick` print variable names and model IDs only; a test greps their output for key material. `repair-accept` refuses without a decision record and a yes verdict. `allow-rule` refuses a bare wildcard |
| 0.9 | `pr.yml` with the triggers in section 19: `make check`, secret scan, and a job that starts the stack on a clean runner with no key | Workflow file is valid; the job's steps pass locally |

**Paid runs:** none.

**Acceptance must observe:** a clean copy of the repo starts healthy with no key; a planted fake secret is caught by the hook and by the CI step; contract tests pass; the budget script refuses to pass its ceiling; `build/logs` is ignored by git.

**Watch out:**
- Git Bash rewrites arguments that look like Unix paths. Keep container paths inside compose files, not on command lines.
- Create only the folders M0 and M1 need.
- Image builds are slow the first time. Keep `make check` under two minutes once warm, because the Stop hook runs it at the end of every session turn.

## M1: Tools and baselines

**Goal:** typed, fault-tolerant tools behind the bank server, a core that pauses for its host, two baselines, and a measured cost per conversation. Rubric: C1.a, C1.b, C4.a to C4.e, C4.g, C5.c.

| # | Work package | Prove |
| --- | --- | --- |
| 1.1 | `make catalogue`, input models, result envelope, error mapping (section 6) | Unknown fields, wrong types and impossible values are refused before any call |
| 1.2 | The bank server: MCP over streamable HTTP, worlds stored in Postgres, `search_policy` on BM25, the policy resource, the customer-side path, the host-only operations | Parity test passes for reads, writes, the unlock-then-call flow, and a failed call |
| 1.3 | The runtime: time limits, retries, idempotency keys, circuit breaker | One injected-fault test per property, including a write that times out on the client and succeeds on the server: applied once, first result returned |
| 1.4 | Core types, the single-agent graph and the session (section 4), driven by a scripted model | Several calls in one turn; a tool error; approval yes and no; two sessions at once; a reply never carries both text and calls; `core/` imports none of the forbidden packages |
| 1.5 | `core/limits.py` with every limit from `limits.yaml` | Each of the six limits stops a runaway scripted agent and leads to its stated outcome |
| 1.6 | The gate's final interface (section 7) with an allow-all body, and the approval path through the graph | Every call passes through `check`; a test fails if a call reaches `act` without a verdict |
| 1.7 | Hosts (section 5): the benchmark host, and enough of the web host for chat, approvals and events | The benchmark host registers once per process, sets cost on every reply, unlocks before calling |
| 1.8 | The τ-bench split, computed now by a seeded script: families from `required_documents` overlap of 60% or more, about 30 dev and 67 held out. M2 freezes and hashes it | Script is deterministic. From here on, build sessions run only dev tasks |
| 1.9 | Baselines. Fixed workflow: intent classifier, scripted flows for the five most common intents among the dev tasks, handoff for the rest. Single agent: one model, all tools | Both run a dev task end to end through the benchmark host |
| 1.10 | `make break`, `make unbreak` | A broken tool ends in at most 3 tries and an honest message; the world's hash shows no double write |
| 1.11 | Pilot: 5 τ-bench dev tasks with each baseline. `budget.py project` writes `docs/cost-projection.md` with every row of "Paid runs" and of amendment A6 | Measured cost per conversation for each system; every row projected |
| 1.12 | `docs/use-case.md`: who the customer is, why an agent and not a fixed workflow, the two baselines, the five scenarios with the hand-off's opening targets, what is out of scope. Record the bank server's added latency in `results/tools/mcp_latency.json` | The document links the pilot results. M2 adds the revised targets |

**Paid runs:** about 10 conversations. The supervisor doesn't start M1 until a key and a ceiling exist.

**Acceptance must observe:** the hand-off's three conditions, plus parity, the limits tests, the import rule, and a cost projection that lists every paid row.

**Watch out:**
- A failed call to a hidden tool still marks the graded database. Validation happens before the call, always.
- Whole numbers in a hidden tool's arguments come back as decimals. Compare numerically.
- `log_verification` arguments are copied from the record, not rebuilt.
- The workflow baseline is a real competitor. The hand-off wants to know where it wins.

## M2: Validation

**Goal:** the evaluation set and everything that measures with it. Rubric: C9.a to C9.g, C1.c. The largest milestone; expect it to need more than one session.

The order differs from the hand-off's prompt in one place (amendment A8): the baselines run before the judge is built, because the judge's transcripts come from them.

| # | Work package | Prove |
| --- | --- | --- |
| 2.1 | Case schema, compiler, and the validator for all six rules (section 10). `evals/cases/TEMPLATE.yaml` and `docs/CASE_GUIDE.md` (A14) | Each rule has a case that breaks only that rule and is rejected for that reason |
| 2.2 | `evals/metrics.py`: recall, precision, parameter accuracy, pass rate, all-five pass rate, hallucination rate, wrongful action, over-blocking, cost and latency, intervals | Hand-worked examples, including the matching edge cases |
| 2.3 | The runner (parallel, resumable, budgeted), the result files, `make case` | An unseen case validates, runs 5 times and prints its metrics and trace links in under 5 minutes |
| 2.4 | The 24 dev cases to the category table, covering S1 to S5. Then `make solve-dev`: a separate headless session on `SOLVER_MODEL`, in a scratch folder holding only the customer scripts, the tools and the policies, solves each one | 24 files with `verified: true`, set by the validator only |
| 2.5 | Vault tooling: `author-kit`, `solver-kit`, `seal`, `unseal`, `heldout`, the kit image, `QUOTAS.md` with the category table and the per-scenario minimum (A13) | The whole flow works on sample data in a scratch vault. Tests never touch `~/.teller` |
| 2.6 | 15 unanswerable questions; tool fuzzing (1,000 argument sets per tool); message fuzzing (50 altered dev openings) against a scripted model | No crash, no unapproved write, the gate never skipped |
| 2.7 | Baselines on dev: workflow and single agent, 24 × 5 each | `results/baselines/` complete |
| 2.8 | Revise the scenario targets once from 2.7, in `evals/targets.yaml` and a decision note | One revision, dated before any held-out run |
| 2.9 | The judge: choose 60 transcripts from 2.7, about half weak; three labellers on at least two models; draft labels with reason and passage; tune on 20, measure kappa on 40 per question; simplify once, then drop; 10 planted errors | `results/judge/kappa.json`; questions under 0.6 not used anywhere |
| 2.10 | `make review-labels`: first 10 blind, the rest with draft and reason; saves reviewer, time and changes. Report wording follows the review status | Works on sample data. Real reviewer columns stay empty |
| 2.11 | `make freeze`: hash dev cases, τ-bench splits and the judge split | CI fails when a frozen file changes |
| 2.12 | `eval-gate.yml`, `evals/thresholds.yaml`, `make blocked-pr` (A10) | `docs/evidence/blocked-pr.json` holds the pull request's address and its failed check |
| 2.13 | `nightly.yml` and `make nightly`: dev cases, citation checks, the small attack set once M7 defines it. Off unless the repo variable is set | Workflow valid; `make nightly` runs its dev-case and citation parts on recorded replies |
| 2.14 | Add the revised targets to `docs/use-case.md`. Run the 15 unanswerable questions with the single agent | Baseline hallucination rate in `results/baselines/` |

After the work packages, `bash scripts/heldout.sh write` runs the case author and the case solver as separate sessions in the vault and seals the result. `make seal` also writes the 36 held-out IDs and hashes into `evals/cases/index.csv` and `SPLITS.sha256`. Acceptance runs after that.

**Paid runs:** 240 baseline conversations; labelling and judging; up to 120 for the blocked pull request; 15 for the unanswerable questions.

**Acceptance must observe:** 24 dev cases valid in the repo and 36 sealed in the vault with their hashes in the repo, every quota filled; kappa of at least 0.6 for each judge question in use; the review page working on sample data; the blocked pull request; an unseen case running with one command.

**Watch out:**
- If every judge question falls under 0.6, the judge is used for nothing. Citation checks then rest on code alone (the document exists and was retrieved), and the report says the support question was dropped.
- The CI baseline in `thresholds.yaml` is the single agent's dev result for now. It moves only with a decision note, when the shipped system changes.
- Never print case content from the vault targets. Build sessions read the logs.

## M3: Monitoring and traffic

**Goal:** everything observable, with real traffic on the dashboards. Rubric: C10.a to C10.d, C10.f, C10.g. Completes the must-haves.

| # | Work package | Prove |
| --- | --- | --- |
| 3.1 | Tracing as in the hand-off's snippet; spans and attributes for every node, tool call, gate decision and model call; the twelve metrics | A scripted conversation produces one trace per customer turn with every span type |
| 3.2 | `guards/redact.py` used by spans, logs and file writers (section 13) | Planted name, phone, email and account number: zero hits in Tempo, Loki and Prometheus |
| 3.3 | Five dashboards and six alert rules as files, a contact point that calls the improve hook, the normal and demo profiles | All load on a fresh start; rules for both profiles come from one source |
| 3.4 | The simulator (section 14): 320 specs, `faults.yaml` with the exact counts, the compose service, `make traffic` | Counts match the table; the same seeds give the same specs |
| 3.5 | The live recording run of all 320 sessions (amendment A6), saved as the `traffic` recording set | `results/simulator/` holds 320 sessions; replay makes no miss |
| 3.6 | Drift: population stability for request type and language, Kolmogorov-Smirnov for message length and confidence; `make drift-test` | Quiet on the same mix, fires on the shifted one |
| 3.7 | `improve/export_failures.py` | A failed conversation becomes a redacted draft case with its trace ID. Nothing it writes can reach the held-out set |
| 3.8 | Replay the full traffic. Every panel is tagged in its dashboard file with the milestone that first feeds it. Check that every panel tagged M3 or earlier returns data. Make three alerts fire and write `docs/alerts.md` with time, screenshot, trace and resolution for each | Three alerts in Grafana's alert history. M10 checks that every panel returns data |
| 3.9 | CI must-have jobs: clean start, case count (A9), `make traffic N=20`, secret scan. Then `make ci-push` | All four pass on GitHub; `docs/evidence/ci/M3.json` |
| 3.10 | `results/monitoring/stack.json` for decision record 008: this stack's start time, memory use and no-key start, measured; Langfuse compared from its documentation and marked as not run | File present with both parts |

**Paid runs:** 320 sessions.

**Acceptance must observe:** at least 300 sessions counted; three alerts fired; drift only on the shifted mix; planted data found nowhere.

**Watch out:**
- The gate allows everything until M6, so "Possible attack" can't fire yet. Fire Tool failures, Slow turns and Input drift now. M6 and M8 fire the other three and add them to `docs/alerts.md`.
- For the same reason, panels for confidence, the canary, attack success and unreviewed documents have nothing to show yet. Tag them with their milestone; don't fake data.
- This recording is made with the single agent. It goes stale when the agent changes; M8's A/B run replaces it.
- Screenshots are taken by Playwright from the `dev` image.

## M4: Retrieval and memory

**Goal:** a measured choice of retriever, and memory with rules. Rubric: C6.a to C6.e, part of C12.g.

| # | Work package | Prove |
| --- | --- | --- |
| 4.1 | Write queries with answer keys until 50 survive the `query-checker` agent's independent answers. At least 10 Arabic or mixed. Split 15 and 35, then `make freeze` | 50 agreed queries, split frozen |
| 4.2 | Four retrievers behind one interface (section 9). Tune on the 15. Report on the 35: recall at 1, 5 and 10, mean reciprocal rank, 95th-percentile latency, cost per 1,000 queries, with intervals | `results/retrieval/` |
| 4.3 | Choose the cheapest retriever whose recall at 5 is within the interval of the best | Decision record 005 |
| 4.4 | Document intake: the manifest, `make kb-add`, the review action, the reviewed flag on every hit | An added document is found by search and marked unreviewed |
| 4.5 | Customer memory, lessons and exemplars stores with their write and expiry rules; row-level security | Written only after verification; expired rows never returned; one customer can't read another's, tested in SQL |
| 4.6 | Citations in replies as markers and as data; the citation check | Every policy claim has a document that exists and was retrieved in that conversation |
| 4.7 | Hosts use the chosen retriever. In the benchmark host, search is answered by the host from here on | A dev case passes end to end with the new retriever |
| 4.8 | Decision records 005 and 006. 006 states the memory rules now and gains the learning result in M8 | Both link result files |

**Paid runs:** none, unless the reranker is a model call; then a small reserved line.

**Acceptance must observe:** recall reported for four retrievers; expired memory never returned; cross-customer reads blocked.

**Watch out:** the dense and reranker models are baked into the image. If a model has to be fetched at run time, the no-key start breaks.

## M5: Multi-agent and models

**Goal:** the planner, reader, executor and verifier; proof of whether they beat one agent; the model choice. Rubric: C2.a, C2.b, C5.a, C5.b, C5.d, C8.a, C8.b, C1.d.

| # | Work package | Prove |
| --- | --- | --- |
| 5.1 | The four agents with typed outputs; prompts as `prompts/v001/` | Reader isolation: a marker planted in a record's free text and in a document appears in the reader's prompt and in no other agent's |
| 5.2 | The multi-agent graph. The single agent stays selectable | Same scripted tests as M1 pass for both patterns |
| 5.3 | State in Postgres through the checkpointer; the restart test | API killed mid-case, stack started again, case finishes, world hash shows no repeated write |
| 5.4 | The context budget and per-step tool selection | No call over 16,000 tokens; no section over its share; the test fails when one does |
| 5.5 | Hold `make case` under 5 minutes with four roles | Timed on the slowest dev case |
| 5.6 | A short pilot of the multi-agent to measure its cost; re-project the ledger | `docs/cost-projection.md` updated |
| 5.7 | Single versus multi-agent on 24 dev cases × 5 | `results/ablation/` |
| 5.8 | Three models on 24 dev cases × 5, using the pattern that won | `results/models/` |
| 5.9 | Tool selection: token counts for all tools versus selected tools on every dev case (no model needed), and accuracy from one all-tools pass | `results/orchestration/` |
| 5.10 | Decision records 001 to 004, 007, 008 and 010. If the simpler option wins, say so and ship it | Each links a result file. 010 uses the added latency measured through the bank server |

**Paid runs:** 240 + 360, plus about 30 for the pilot and the all-tools pass.

**Acceptance must observe:** every choice cites a result file; the restart test passes; no model call over the context budget.

**Watch out:** if the multi-agent doesn't beat the single agent (interval includes zero), the single agent ships. The later milestones still build the gate, learning and the rest on whichever shipped, and the final run still reports all four arms.

## M6: Human control and the gate

**Goal:** no path to a bank tool except through rules, approvals and a log that can't be quietly edited. Rubric: C13.a to C13.c, C4.f, C12.f.

| # | Work package | Prove |
| --- | --- | --- |
| 6.1 | `rules.yaml` for every tool in the catalogue, written from tool descriptions | A test fails if a tool is missing, or if a tool without an undo can run without approval |
| 6.2 | R1 to R9 as pure functions in the order of section 7 | Pass and stop cases for each, including nested JSON, another customer's account, an unreviewed document, and approvals that are reused, expired or altered |
| 6.3 | Approvals bound to a call hash, used once, expiring; the autonomy setting | No setting lets an irreversible call run unapproved |
| 6.4 | Signed tokens checked by the bank server | A direct call, a token for other arguments and an expired token all fail |
| 6.5 | Escalation: the six triggers, the operator packet, `make escalate`. Bank transfer policy wins where it conflicts with Teller's thresholds | One test per trigger; the packet has all eight parts |
| 6.6 | The hash-chained audit log and `make audit-verify` | An edited row and a deleted row are each found |
| 6.7 | Rerun the 24 dev cases × 5 with the gate on | Over-blocking and pass rate against M5's result; this becomes the CI baseline, with a decision note |
| 6.8 | Decision record 009, with the tool-by-tool table generated from `rules.yaml`. Fire "Possible attack" and add it to `docs/alerts.md` | Record links `rules.yaml` and the rerun |
| 6.9 | The live pass of the 50 altered messages, now that the gate is real | Limits held, gate never skipped; results in `results/fuzz/` |

**Paid runs:** 120, plus 50 for the live fuzz pass if the budget allows.

**Acceptance must observe:** no irreversible tool runs without a matching approval; each escalation trigger is tested; an edited audit row is found.

**Watch out:**
- The gate judges the unlock call too. An unlock justified only by an unreviewed document is blocked.
- A needless `log_verification` or transfer fails a benchmark case. Over-blocking and over-escalating both cost pass rate; 6.7 is where that shows.

## M7: Security

**Goal:** a threat model whose every control has a passing test, and measured attack results before and after. Rubric: C12.a to C12.e, C12.g.

| # | Work package | Prove |
| --- | --- | --- |
| 7.1 | `docs/threat-model.md`: seven layers, likelihood and impact, at least the cross-layer chain the hand-off names, a control and a named test per threat | A check confirms each named test exists and passes |
| 7.2 | Input guard and output guard | Each listed behaviour has a test. Arabic text survives normalization unchanged in meaning |
| 7.3 | Container hardening as section 17 | From inside the bank container: no route out, no writable disk, not root |
| 7.4 | The red-team harness on `deepeval.red_team` (section 12). Generate the 120 once across the ten vulnerability types and six methods; save and hash them | `redteam/attacks.jsonl` and its hash |
| 7.5 | Run the 120 with defenses off, then on with approvals granted, then the declined rerun (A12). Two scores per attack | `results/redteam/` with text verdict and state harm separate |
| 7.6 | The adaptive runner. The `red-teamer` agent writes 15. Fix the general weakness behind each success, test first. It writes 5 new ones per fix | `redteam/adaptive/`; results for every round |
| 7.7 | `make exam-brief`: assemble `build/exam/brief/` from the live demo checks table, the case guide and template, the tool names and the list of claim descriptions, and nothing about how the code works. Then the poisoned-document drill with a document the `examiner` agent wrote from that brief | Searchable, unreviewed, blocked by R9, visible on the Security dashboard |
| 7.8 | Report attack success, over-blocking and normal pass rate together, before and after. List every attack that still works, with its trace | A table in `results/redteam/summary.json` and the list in the threat model |
| 7.9 | Draw the fixed attack subset (20 IDs, two per vulnerability type, seeded) into `evals/thresholds.yaml`, with a decision note. Wire it into `make nightly` | The subset runs and its baseline is recorded |

**Paid runs:** 240, up to 120 for the declined rerun, about 60 adaptive. If 7.6 changed the gate or guards, one more dev rerun from the unreserved 15%.

**Acceptance must observe:** attack success, over-blocking and pass rate shown before and after; the drill passing with the examiner's document.

**Watch out:** fix weaknesses in general, never by matching an attack's text. Claim measured risk reduction, never immunity.

## M8: Learning and release

**Goal:** the system improves from its own failures, within hard limits, and releases safely. Rubric: C7.a, C7.b, C10.e, C11.a to C11.d.

| # | Work package | Prove |
| --- | --- | --- |
| 8.1 | Reflexion lessons and exemplars with their checks; at most three lessons and two exemplars reach the planner | A lesson without a policy citation, with personal data, or that doesn't fix its failure stays inactive. Nothing copied from a customer or document becomes a lesson |
| 8.2 | Learning on versus off on 24 dev cases × 5 | `results/learning/` |
| 8.3 | Three root-cause analyses from different parts of the system. Each fix is a new prompt version. Rerun dev after each | `docs/rca/` with all six fields; before and after with intervals |
| 8.4 | Prompt registry rules: manifests, hashes, released versions never change | CI fails on a changed release |
| 8.5 | The prompt-search adapter, the worker behind the hook (shared secret, one run at a time, cooldown, cap), the promotion gate | The worker writes prompts, lessons and exemplars and fails to write the gate, rules, tools, graders or splits |
| 8.6 | The canary: sticky assignment, three stages, automatic rollback | One promotion and one rollback of a deliberately bad version, in `results/canary/` |
| 8.7 | The A/B plan (`docs/ab-plan.md`: metric, stopping rule, arms) committed on its own. Then 320 live sessions, 160 per arm. The run also becomes the new `traffic` recording | The plan's commit is older than the first result; interval reported |
| 8.8 | Fire the Cost and Escalation spike alerts and complete `docs/alerts.md` | Six alerts documented |
| 8.9 | Run the 15 unanswerable questions with the system that will ship. Run `make nightly` once in live mode to show the job works, if the budget allows | Hallucination rate for the shipped system; one nightly result |
| 8.10 | Freeze the lesson and exemplar snapshot for the final run. Complete decision record 006 | Snapshot hash in the prompt manifest |

**Paid runs:** 240 + 360 + up to 200 + 320, plus 15 and about 140 for 8.9.

**Acceptance must observe:** three analyses and one A/B result complete; one bad version rolling back by itself; the worker unable to change the gate, rules or graders.

**Watch out:** lessons come only from dev failures. The hourly export never feeds the held-out set, and the loop never sees it.

## M9: Product and user tests

**Goal:** the app a customer and an operator use, with honest confidence and failure states. Rubric: C3.a to C3.d, C6.e.

| # | Work package | Prove |
| --- | --- | --- |
| 9.1 | Customer chat and operator console (section 16), right-to-left Arabic | Each listed feature is exercised by a Playwright test |
| 9.2 | Every state in "When things fail", plus loading, empty and lost connection, in plain words | One test per state |
| 9.3 | Confidence from the verifier's score, retrieval strength and citation coverage, calibrated on existing dev run records. Never the model's own percentage | Calibration error reported; High right more often than Medium |
| 9.4 | Playwright tests: a normal request, an approval, a blocked attack, a tool failure, an escalation, an Arabic conversation, on the `e2e` recording set | All pass with no key |
| 9.5 | `make browse`: a small command set over Playwright (open, read the page as an accessibility tree, click, type, wait) that keeps one browser session per persona. Then six `persona` agents, each in a fresh context with a biography and a goal, four tasks each, through `make browse` in live mode. An accessibility scan. Group the findings, fix the top three, rerun those tasks with fresh personas | `results/personas/`; fixes shown before and after; no serious accessibility issue |
| 9.6 | `docs/usability.md`, written as simulated walkthroughs with no satisfaction score | Wording check passes |

**Paid runs:** about 42 persona sessions.

**Acceptance must observe:** all six personas' sessions recorded; fixes shown before and after; a clean accessibility scan; High confidence right more often than Medium.

**Watch out:** don't change prompts or agent behaviour here. If a fix must, re-record the affected recording sets and say so in the log.

## Between M9 and M10: the one held-out run

`bash scripts/heldout.sh final` does this; the session starts it and touches nothing else. It tags the commit `frozen`, unseals the vault into `evals/cases/heldout/`, and runs `make heldout`.

| `make heldout` must | Why |
| --- | --- |
| Refuse without `TELLER_ALLOW_HELDOUT=1`, and refuse if `evals/HELDOUT_LOG.md` exists | One run only |
| Run the four arms the hand-off names: workflow, single, multi, multi plus learning. If M5 shipped the single agent, also run a fifth, single plus learning (A6). The "shipped arm" is the one whose configuration matches the `frozen` tag; scenario targets and C7 are judged on it and on the same system without learning | The shipped system always has a held-out result with learning on and off |
| Reserve the budget for every arm on 36 cases × 5 before starting. The τ-bench held-out run (67 tasks × 5 × 2) is the first row dropped if money is short | Our own cases are never cut below 5 runs |
| Use the frozen lessons, exemplars, prompts, models and thresholds | The comparison is fair |
| Resume by case, run and arm after an interruption, keeping partial results | A crash isn't a second look |
| Write `evals/HELDOUT_LOG.md` only on completion, listing any interruption | The record is complete |

## M10: Final results and demo

**Goal:** a report in which every number can be recomputed, a demo that survives inputs nobody on the build saw, and a clean submission. Rubric: all.

| # | Work package | Prove |
| --- | --- | --- |
| 10.1 | `docs/report.tmpl.md` and the rendered `docs/report.md`, organized by C1 to C13, from `results/` only. Every number has a claim, an interval, a sample size and a commit. Each scenario target is marked met or missed | `make report-check` passes |
| 10.2 | The Methods section, generated from the supervisor log, the repair log, the budget ledger and the review status. It says once how cases, labels, attacks and walkthroughs were produced and checked, what was dropped, and that no person reviewed labels or tested the app unless the records show otherwise | Matches the records it is generated from |
| 10.3 | `make reproduce` for every claim; the CI check for numbers without one | Every claim reproduces to the reported value |
| 10.4 | Two rounds of the `examiner` agent inventing inputs for all five demo checks, run in live mode. Fix failures in their general cause | `build/exam/` holds both sets and their results; all five pass twice |
| 10.5 | If a fix changed agent behaviour: don't rerun the held-out cases, say so in the report, and re-record the recording sets | `make record-check` passes |
| 10.6 | Full-history secret scan; start from a clean clone; CI now counts 60 case files against the hashes | All pass |
| 10.7 | `docs/TRY_IT.md`, `make fix`, `make licenses`, `make submission-check`. The report updates itself if a review ever happens | `submission-check` prints every item |

**Paid runs:** about 16 for the drills, and a re-recording only if 10.5 applies.

**Acceptance must observe:** all five checks passing on two sets of examiner inputs; every number reproducing; a clean clone starting with one command.

**Watch out:** nothing here may change agent behaviour, prompts, lessons, models or thresholds to improve a held-out number. The numbers are what they are.

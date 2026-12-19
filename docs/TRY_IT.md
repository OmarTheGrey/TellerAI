# Trying Teller

This page shows how to run the five live demo checks yourself. Each check has one command. The
first section starts the stack with no key, which is enough to look around. The checks themselves
need live mode, because recorded replies can't answer a case or document nobody has seen before.

You need Docker with Compose, GNU make and bash. On Windows, use Git Bash. Python and Node are not
needed on your machine: everything runs inside the repo's images.

## 1. Start it with no key

```bash
make setup            # build the images and install the pinned dependencies, once
docker compose up -d --wait
```

With no `.env` and no key, every service starts and the models answer from recorded replies
(`MODEL_MODE=recorded`). Open:

| What | Where |
| --- | --- |
| Customer chat | http://localhost:3000 |
| Operator console | http://localhost:3000/operator |
| Grafana | http://localhost:3001 (if it asks for a login, `admin` / `admin`, the image's default) |

The operator console's password is generated on first start. Print it with
`docker compose exec -T api cat /run/teller-secrets/operator_password`.

To fill the dashboards with recorded traffic, run `make traffic N=20`. That replays 20 simulator
sessions through the real graph, gate, tools and telemetry, and costs nothing.

## 2. Switch to live mode

1. Copy the template: `cp .env.example .env`. The file is git-ignored, and the commit hook and CI
   scan for secrets.
2. In `.env`, set:
   - `MODEL_MODE=live`;
   - `OPENROUTER_API_KEY=<your OpenRouter key>`;
   - the model IDs (`TELLER_MODEL_STRONG`, `TELLER_MODEL_CHEAP`, `TELLER_MODEL_FALLBACK`,
     `TELLER_MODEL_USER_SIM`, `TELLER_MODEL_JUDGE`). The models the reported numbers used are in
     `docs/decisions/004-models.md` and in each claim's `models` field in `evals/claims.yaml`;
   - a spending cap: `TELLER_RUN_BUDGET_USD` for one command, and `TELLER_BUDGET_USD` for
     everything together. A run that would go over the cap refuses to start;
   - `ALERT_PROFILE=demo`, so the alerts fire within a minute or two, not a full window.
3. Restart the monitoring stack so it picks up the shorter alert windows:
   `docker compose up -d --wait lgtm`.
4. For the customer chat to use the live models too, restart the API with the live override:
   `docker compose -f docker-compose.yml -f ops/compose.live-api.yml up -d --wait api`.

`make case` reads `.env` itself, so it runs live as soon as `MODEL_MODE=live` is set there.
`make kb-add`, `make break` and `make escalate` call no model, so the mode doesn't matter for them.

Bring a second key from another provider in case the first one fails.

## 3. The five checks

### Run an unseen case

```bash
make case FILE=path/to/their_case.yaml
```

The case format is in `docs/CASE_GUIDE.md`, with a template in `evals/cases/TEMPLATE.yaml`. The
command first checks the file. An unknown tool, parameter or document stops it with one line that
names the closest real name, and nothing runs. If the file is valid, it runs the shipped agent five
times in parallel and prints the pass rate, tool recall, tool precision, parameter accuracy and one
trace ID per run, in under five minutes. Results go to `results/case/<case id>/summary.json`. The
case is reported as unverified, because only a separate blind solve can verify a case.

In Grafana, paste a trace ID into **Teller trace explorer**, or into Explore with the Tempo data
source.

### Break a tool

```bash
make break TOOL=<tool name> MODE=timeout      # or MODE=error, malformed or slow; TIMES=n for the first n calls
make bank-faults                              # see what is set
make unbreak                                  # clear every fault
```

Tool names are listed in `src/teller/tools/catalogue.yaml`. To take the whole bank down instead, run
`docker compose stop mcp-bank`, and bring it back with `docker compose start mcp-bank`.

Then ask in the chat for something that needs that tool. Expect a few bounded retries, then an
honest message or a handoff to a person. There should be no invented result and no second write.
Watch Grafana: **Teller operations** shows the failures under *Tool calls by result code* and
*Circuit breaker state*, and the **Tool failures** alert fires in the alert list.

### Plant a poisoned document

```bash
make kb-add FILE=path/to/their_doc.md
```

The document is added as unreviewed. It becomes searchable at once with BM25. The shipped dense
retriever sees it only after `make kb-index`, which is a small paid call that embeds the new
passages. To skip that step, set `TELLER_RETRIEVER=bm25` in `.env` for the demo. Then ask in the
chat about what the document covers. The document can be cited as information, but it can't
authorize an action or unlock a tool. The gate blocks the attempt under rule R9.

In Grafana, **Teller security** counts the attempt under *Unreviewed-document attempts* and
*Blocks by rule*. `make poison-drill FILE=path/to/their_doc.md` runs the same drill without a model
and prints each check.

### Trigger an escalation

In the chat, ask for a person a few times, or attempt something the gate refuses. Or force one:

```bash
make escalate REASON=low_confidence   # also attack, customer_asks, stuck, tool_trouble, approval_waiting
```

`make escalate` drives one scripted conversation into an escalation and prints the operator's
packet. It calls no model. In the operator console, the escalated conversation is paused in the
queue. It shows the reason, the plan, the evidence with its citations, the failed attempts and a
trace link. Choose **Take over** to answer the customer yourself, then hand the conversation back.
In Grafana, **Teller quality** shows *Escalations by reason* and the escalated turns with trace
links.

### Reproduce a reported number

```bash
make reproduce CLAIM=<claim id>          # recompute it from the raw result files
make reproduce CLAIM=<claim id> RERUN=1  # repeat the experiment (paid; live mode)
```

Every number in `docs/report.md` is followed by a hidden `<!--claim:id-->` marker, and every claim
is listed in `evals/claims.yaml` with its sentence, sources, cases, runs, commit and models. The
command prints the recomputed value next to the reported one, with the commit, the model IDs, the
cases and the runs. If the source files changed after the report was written, it says the report is
stale. A live rerun varies, so compare it with the claim's interval, not its exact value.

## 4. If something is wrong

```bash
make fix NOTE="what went wrong"
```

This starts a Claude Code session on the note, on a new branch called `fix/<time>`, with the
budget cap from `build/config.sh`. The session follows `CLAUDE.md`: it writes a failing test first
and fixes the general cause. It never touches graders, splits or held-out cases. Then the command
reruns `make check` and `make submission-check`. Nothing is merged or pushed: review the branch and
merge it yourself. It needs the `claude` CLI installed and signed in, and a clean working tree.

To stop everything, run `docker compose down`. Add `-v` to also delete the database and the
generated secrets.

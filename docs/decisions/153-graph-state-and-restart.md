# 153: Graph state in Postgres and the restart test

**Date:** 2026-12-19. Milestone M5, plan 06 task 3 (Review Focus 2).

**State.** `teller.hosts.web.checkpointer()` returns LangGraph's `PostgresSaver` on the `graph` schema. It works in three steps:
1. Apply `ops/sql/005_graph.sql`, which creates the schema and grants `teller_app` once that role exists. The bank server applies only its own `001_bank.sql`, so the web host applies this one.
2. Open a `psycopg_pool` pool. Every connection sets `search_path=graph`, so LangGraph's own tables land in that schema.
3. Run LangGraph's `setup()` migrations.

The web host's default wiring uses it when `TELLER_GRAPH_STATE=postgres`, and takes the pattern from `Settings.pattern`. Evals keep the in-memory saver.

The file is numbered `005` rather than the next free number. Builders working in parallel each add migrations (M4 `kb`, `memory`; M6 `approvals`, `audit`), and a distinct number avoids a clash when the branches are merged.

**Recovery.** `Session` gains `has_thread()` and `pending()`, both read from the checkpointer.
- The web host never starts a thread that has state; a new message resumes it. Before, the in-memory `Hub.started` set decided, and a restart would have started the thread over.
- If the thread is paused at a `tools` step, the process died after sending the calls and before their results came back. The host first runs that step again, either on the next message or on the new `POST /threads/{id}/resume`.
- The calls carry the same idempotency keys (decision 113), so the bank returns the first result and the write doesn't repeat.

Pending approvals are still held in memory by the hub. M6 moves them to `app.approvals`.

**The restart test** is `tests/compose/restart.sh`, with `scripts/restart_probe.py` behind `make restart-probe`.
- `api` is still a placeholder service in `docker-compose.yml`, so "kill api" can't be done literally yet. The test instead runs the web host in the `dev-bank` service, against the real bank server and Postgres, with a scripted model (no key, no spend).
- The kill is exact. The process exits with code 137 right after the bank has run the write, a $25 rebate credit that changes the world every time it runs, and before the result reaches the graph.
- A fresh process then resumes the thread from Postgres and the case finishes.
- The test passes when all three hold:
  - the killed run had changed the world
  - resuming didn't change it again
  - its hash equals a twin world where the same conversation ran without a kill
- Run once in this branch on 2026-12-19 (scripted model, Postgres and bank containers only): it printed `ok`.

**What would change it:** once `api` runs the real web host (M9), the test can kill that container with `docker compose kill api` instead of a process inside `dev-bank`. The probe's assertions stay the same.

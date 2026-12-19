"""The web host (contracts section 5), enough for M1: chat, approvals and events.

- `POST /chat` `{thread_id?, message}` starts or continues a thread and drives the core until it
  waits: tool calls run through the tool runtime against the bank server, each with a gate token and
  an idempotency key in the request metadata; a reply, an approval request or an escalation is
  published as an event.
- `POST /approvals/{id}` `{approve}` answers a pending approval and continues the conversation.
  Approvals are rows in an `ApprovalStore` (M6): one per call hash, decided once, consumed once by
  the core's approve node, expiring after 5 minutes. An approval left waiting escalates.
- `GET /events/{thread_id}` streams the thread's events as server-sent events. `?wait=N` keeps the
  stream open up to N seconds for new events; by default it sends what exists and closes.
- `POST /threads/{thread_id}/resume` continues a thread whose pending step is `tools` (after a
  restart between a tool call and its result).

**State across restarts (plan 06 task 3; decision 153).** With `checkpointer()` (a `PostgresSaver`
on the `graph` schema) the graph's state outlives the process. A thread that has state is never
started again: a new message resumes it. If the thread was paused at a `tools` step (the process
died after sending the calls and before their results came back), the host first runs that step
again. The calls carry the same idempotency keys, so the bank returns the first results and no
write repeats; then the conversation goes on.
"""

from __future__ import annotations

import asyncio
import itertools
import json
import threading
import time
from pathlib import Path
from typing import Any

import anyio
import anyio.from_thread
from fastapi import FastAPI, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from teller.core.types import HostStep, SessionConfig, ToolCall
from teller.gate.approvals import ApprovalError, ApprovalStore
from teller.hosts.loop import WAIT, Steps, drive
from teller.tools.errors import ErrorCode
from teller.tools.runtime import CallMeta

UNAVAILABLE_CODES = (ErrorCode.TIMEOUT, ErrorCode.UPSTREAM)
GRAPH_SCHEMA = "graph"
GRAPH_SQL = Path(__file__).resolve().parents[3] / "ops" / "sql" / "005_graph.sql"


def graph_dsn() -> str:
    """The Postgres the web host keeps graph state in (the same settings as the bank server)."""
    import os

    pw_file = os.environ.get("POSTGRES_PASSWORD_FILE", "/run/teller-secrets/postgres_password")
    password = Path(pw_file).read_text(encoding="utf-8").strip()
    host = os.environ.get("POSTGRES_HOST", "postgres")
    db = os.environ.get("POSTGRES_DB", "teller")
    user = os.environ.get("POSTGRES_USER", "postgres")
    return f"postgresql://{user}:{password}@{host}:5432/{db}"


def checkpointer(dsn: str | None = None, *, connect: Any = None, pool: Any = None) -> Any:
    """A `PostgresSaver` on the `graph` schema: applies `005_graph.sql`, then LangGraph's own
    migrations, on a connection pool whose every connection has `search_path=graph`.
    `connect` and `pool` replace psycopg's for tests."""
    from langgraph.checkpoint.postgres import PostgresSaver
    from psycopg.rows import dict_row

    if connect is None:
        import psycopg

        connect = psycopg.connect
    if pool is None:
        from psycopg_pool import ConnectionPool

        pool = ConnectionPool
    dsn = dsn or graph_dsn()
    with connect(dsn, autocommit=True) as conn:
        conn.execute(GRAPH_SQL.read_text(encoding="utf-8"))
    connections = pool(
        dsn,
        min_size=1,
        max_size=4,
        open=True,
        kwargs={
            "autocommit": True,
            "prepare_threshold": 0,
            "row_factory": dict_row,
            "options": f"-c search_path={GRAPH_SCHEMA}",
        },
    )
    saver = PostgresSaver(connections)
    saver.setup()
    return saver


class ChatIn(BaseModel):
    message: str
    thread_id: str | None = None


class ApprovalIn(BaseModel):
    approve: bool


class Hub:
    """Per-thread event logs, and which approval rows wait on which thread."""

    def __init__(self, store: ApprovalStore | None = None) -> None:
        self.events: dict[str, list[dict[str, Any]]] = {}
        self.store = store or ApprovalStore()
        self.approvals: dict[str, tuple[str, str]] = {}  # store ID -> (thread ID, core's item ID)
        self.started: set[str] = set()
        self.lock = threading.Lock()

    def publish(self, thread_id: str, kind: str, data: dict[str, Any]) -> None:
        with self.lock:
            log = self.events.setdefault(thread_id, [])
            log.append({"seq": len(log), "kind": kind, "data": data})

    def since(self, thread_id: str, seq: int) -> list[dict[str, Any]]:
        with self.lock:
            return list(self.events.get(thread_id, [])[seq:])


class WebHandler:
    """Runs the tools the core allowed. It forwards each call's gate token and customer exactly as
    the core put them in the payload; it signs nothing itself (decision 113)."""

    def __init__(self, hub: Hub, config: SessionConfig, runtime: Any, world_id: str) -> None:
        self.hub, self.config, self.runtime, self.world_id = hub, config, runtime, world_id

    def on_tools(self, step: HostStep) -> Any:
        results = []
        for c in step.payload["calls"]:
            customer = c.get("customer_id")
            call = ToolCall.make(c["id"], c["tool"], c["args"], customer)
            meta = CallMeta(
                idempotency_key=c.get("idempotency_key"),
                gate_token=c.get("gate_token"),
                world_id=self.world_id,
                customer_id=customer,
            )
            res = anyio.from_thread.run(self.runtime.execute, call, meta)
            if res.ok:
                content = (
                    res.data
                    if isinstance(res.data, str)
                    else json.dumps(res.data, ensure_ascii=False)
                )
                results.append({"call_id": c["id"], "content": content, "error": False})
            else:
                unavailable = res.error.code in UNAVAILABLE_CODES
                results.append(
                    {
                        "call_id": c["id"],
                        "content": res.error.model_dump_json(),
                        "error": True,
                        "unavailable": unavailable,
                    }
                )
            self.hub.publish(
                self.config.thread_id,
                "tool",
                {"tool": c["tool"], "ok": res.ok, "attempt": res.attempt},
            )
        return results

    def on_approval(self, step: HostStep) -> Any:
        items = []
        for item in step.payload["items"]:
            row = self.hub.store.request(
                self.config.thread_id, item["call_hash"], item["rule"], list(item["evidence"])
            )
            with self.hub.lock:
                self.hub.approvals[row.approval_id] = (self.config.thread_id, item["approval_id"])
            items.append({**item, "approval_id": row.approval_id, "expires_at": row.expires_at})
        self.hub.publish(self.config.thread_id, "approval", {**step.payload, "items": items})
        return WAIT

    def on_reply(self, step: HostStep) -> Any:
        self.hub.publish(self.config.thread_id, "reply", {"text": step.payload["text"]})
        return WAIT

    def on_escalate(self, step: HostStep) -> Any:
        self.hub.publish(self.config.thread_id, "escalate", step.payload)
        return WAIT


def create_app(
    *,
    session: Steps | None = None,
    runtime: Any = None,
    world_id: str = "demo",
    approvals: ApprovalStore | None = None,
) -> FastAPI:
    """The web host. Without arguments it builds the single agent behind the rule gate and a
    runtime against the bank server named by TELLER_BANK_URL (M6 replaced the M1 allow-all gate
    and its TELLER_DEV_ALLOW_ALL guard, M1 review M9)."""
    if session is None or runtime is None:
        session, runtime = _default_wiring(session, runtime)
    app = FastAPI(title="Teller")
    hub = Hub(approvals)
    deps = getattr(session, "deps", None)
    if deps is not None and getattr(deps, "consume_approval", None) is None:
        deps.consume_approval = hub.store.consume  # the core consumes what the operator granted
    ids = itertools.count(1)
    threads_lock = threading.Lock()

    def config(thread_id: str) -> SessionConfig:
        return SessionConfig(thread_id=thread_id, approvals="ask", defenses=True)

    def known(thread_id: str) -> bool:
        has = getattr(session, "has_thread", None)
        return thread_id in hub.started or bool(has and has(thread_id))

    def recover(thread_id: str, cfg: SessionConfig, handler: WebHandler) -> HostStep | None:
        """Run a `tools` step left pending by a restart; None when nothing was pending."""
        pending = getattr(session, "pending", None)
        step = pending(thread_id) if pending else None
        if step is None or step.kind != "tools":
            return None
        hub.publish(thread_id, "recovered", {"calls": len(step.payload["calls"])})
        return drive(session, cfg, handler, resume=handler.on_tools(step))

    def run(thread_id: str, message: str | None, resume: Any, is_start: bool) -> HostStep:
        cfg = config(thread_id)
        handler = WebHandler(hub, cfg, runtime, world_id)
        if is_start:
            return drive(session, cfg, handler, message=message)
        recovered = recover(thread_id, cfg, handler)
        if recovered is not None and (message is None or recovered.kind != "reply"):
            return recovered
        return drive(session, cfg, handler, resume=resume)

    @app.post("/chat")
    async def chat(body: ChatIn) -> dict[str, Any]:
        with threads_lock:
            thread_id = body.thread_id or f"web-{next(ids)}"
            is_start = not known(thread_id)
            hub.started.add(thread_id)
        hub.publish(thread_id, "customer", {"text": body.message})
        step = await run_in_threadpool(run, thread_id, body.message, body.message, is_start)
        return {"thread_id": thread_id, "status": step.kind}

    @app.post("/approvals/{approval_id}")
    async def answer_approval(approval_id: str, body: ApprovalIn) -> dict[str, Any]:
        with hub.lock:
            waiting = hub.approvals.pop(approval_id, None)
        if waiting is None:
            raise HTTPException(status_code=404, detail="no pending approval with that ID")
        thread_id, item_id = waiting
        try:
            hub.store.decide(approval_id, body.approve, actor="operator")
        except ApprovalError as e:
            raise HTTPException(status_code=409, detail=str(e)) from e
        step = await run_in_threadpool(run, thread_id, None, {item_id: body.approve}, False)
        return {"thread_id": thread_id, "status": step.kind}

    @app.post("/threads/{thread_id}/resume")
    async def resume_thread(thread_id: str) -> dict[str, Any]:
        if not known(thread_id):
            raise HTTPException(status_code=404, detail="no such thread")
        cfg = config(thread_id)
        handler = WebHandler(hub, cfg, runtime, world_id)
        step = await run_in_threadpool(recover, thread_id, cfg, handler)
        if step is None:
            raise HTTPException(status_code=409, detail="the thread is not waiting on tool results")
        return {"thread_id": thread_id, "status": step.kind}

    def expire_approvals(now: float | None = None) -> list[str]:
        """Approvals left waiting past their expiry escalate (HANDOFF "Escalation"): the operator
        console gets the thread, and the core hears the call was not approved."""
        threads = []
        for row in hub.store.expire(now):
            with hub.lock:
                waiting = hub.approvals.pop(row.approval_id, None)
            if waiting is None:
                continue
            thread_id, item_id = waiting
            hub.publish(
                thread_id,
                "escalate",
                {"reason": "approval_waiting", "approval_id": row.approval_id},
            )
            run(thread_id, None, {item_id: False}, False)
            threads.append(thread_id)
        return threads

    app.state.expire_approvals = expire_approvals
    app.state.hub = hub

    @app.get("/events/{thread_id}")
    async def events(thread_id: str, wait: float = 0.0, after: int = 0) -> StreamingResponse:
        async def stream() -> Any:
            seq, deadline = after, time.monotonic() + max(0.0, min(wait, 300.0))
            while True:
                for ev in hub.since(thread_id, seq):
                    seq = ev["seq"] + 1
                    data = json.dumps(ev["data"], ensure_ascii=False)
                    yield f"id: {ev['seq']}\nevent: {ev['kind']}\ndata: {data}\n\n"
                if time.monotonic() >= deadline:
                    return
                await asyncio.sleep(0.2)

        return StreamingResponse(stream(), media_type="text/event-stream")

    return app


def _default_wiring(session: Any, runtime: Any) -> tuple[Any, Any]:
    import os

    from teller.gate.policy import RuleGate
    from teller.gate.reviewed import benchmark_reviewed
    from teller.gate.token import sign_token
    from teller.tools.runtime import PerCallMcpTransport, ToolRuntime

    world = os.environ.get("TELLER_WORLD", "demo")
    path = os.environ.get("TELLER_GATE_KEY_FILE", "/run/teller-secrets/gate_hmac_key")
    with open(path, encoding="utf-8") as fh:
        key = fh.read().strip().encode()

    def signer(call: ToolCall, customer: str | None) -> str:
        return sign_token(key, call.tool, call.args, customer, world, time.time())

    if session is None:
        from teller.config import Settings
        from teller.sessions import agent_session

        saver = checkpointer() if os.environ.get("TELLER_GRAPH_STATE") == "postgres" else None
        session = agent_session(
            Settings().pattern,
            os.environ.get("TELLER_POLICY", ""),
            signer=signer,
            checkpointer=saver,
            gate=RuleGate(manifest=benchmark_reviewed()),
        )
    if runtime is None:
        url = os.environ.get("TELLER_BANK_URL", "http://mcp-bank:8080").rstrip("/") + "/mcp/"
        runtime = ToolRuntime(PerCallMcpTransport(url))
    return session, runtime

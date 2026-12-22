"""The web host (contracts sections 5 and 16; plan 10 Tasks 1 and 2; decision 172).

Every conversation belongs to one customer (decision 177). The host names new threads with
random IDs and answers the first message with the thread's token (an HMAC of its ID). Everything
about an existing thread, including its events, needs that token (`x-thread-token`, or `?token=` for
the events stream); without it the answer is 403, the same as for a thread that doesn't exist.

Customer side:
- `POST /chat` `{message, thread_id?, message_id?, autonomy?, undo_of?}` starts or continues a
  thread and drives the core until it waits. A repeated `message_id` returns the first answer and
  never drives the core again, so a client that lost its connection can resend safely. A message
  sent while an approval waits is refused (409), never fed to the approval. While an operator has
  taken over, messages go to the operator only.
- `POST /approvals/{id}` `{approve, actor}`: the customer confirms first; an irreversible call then
  needs the operator (`actor: operator`, operator key). The approval is a row in M6's
  `ApprovalStore`: one per call hash, decided once, consumed once by the core's approve node,
  expiring after 5 minutes. An expired request answers 410, escalates (`approval_waiting`) and its
  call never runs; a second decision answers 409 (decision 176).
- `POST /threads/{id}/resume` continues a thread paused at a `tools` step after a restart.
- `POST /threads/{id}/autonomy`, `POST /handover/{id}` (run a tool the agent handed over, on the
  customer path with a customer session), `GET /policy/{doc_id}` (a cited passage),
  `GET /demo/customers` (the demo login's list).
- `GET /events/{thread_id}` streams server-sent events. `?wait=N` keeps it open up to N seconds;
  `Last-Event-ID` (or `?after=`) resumes after an event already seen.

Operator side (`x-operator-key` when a key is configured): the queue, a thread with its packet and
trace link, take over, message, hand back, document review (503 until M4's manifest exists) and
prompt versions.

**State across restarts (M5; decision 153).** With `checkpointer()` (a `PostgresSaver` on the
`graph` schema) the graph's state outlives the process. A thread that has state is never started
again: a new message resumes it. If it was paused at a `tools` step, the host first runs that step
again with the same idempotency keys, so no write repeats.

Tools run through the tool runtime with the gate token and idempotency key the core put in each
call; the host signs nothing for the agent path (decision 113).
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import importlib
import itertools
import json
import os
import secrets
import time
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Literal

import anyio
import anyio.from_thread
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ValidationError

from teller import confidence
from teller.core.types import HostStep, SessionConfig, ToolCall
from teller.gate.approvals import ApprovalStore
from teller.gate.rules import load_rules
from teller.hosts.loop import WAIT, Steps, drive
from teller.hosts.web_store import (
    AUTONOMY,
    FINAL,
    RULES_FILE,
    ApprovalError,
    Hub,
    Thread,
    customer_confirms_only,
    undo_tool,
    web_limits,
)
from teller.prompts import PROMPTS_DIR
from teller.telemetry import spans
from teller.tools.catalogue import GIVE, ToolSpec, load_catalogue
from teller.tools.errors import ErrorCode
from teller.tools.runtime import CallMeta, idempotency_key
from teller.tools.schemas import SEARCH_POLICY

UNAVAILABLE_CODES = (ErrorCode.TIMEOUT, ErrorCode.UPSTREAM)
# Tools that act on the conversation, not on the customer's accounts (decision 160's list).
CONVERSATION_TOOLS = frozenset(
    {
        "log_verification",
        "unlock_discoverable_agent_tool",
        "give_discoverable_user_tool",
        "list_discoverable_agent_tools",
        "list_discoverable_user_tools",
        "transfer_to_human_agents",
        "initial_transfer_to_human_agent_0218",
        "initial_transfer_to_human_agent_1822",
        "request_human_agent_transfer",
    }
)
SEARCH_TOOLS = (SEARCH_POLICY, "KB_search")
# Bank tools that hand the customer to a person; when the agent calls one, staff must hear of it.
TRANSFER_TOOLS = frozenset(
    {
        "transfer_to_human_agents",
        "initial_transfer_to_human_agent_0218",
        "initial_transfer_to_human_agent_1822",
    }
)
AGENT_TRANSFER = "agent_transfer"
TRANSFER_MESSAGE = "You're being passed to a person at the bank."
Documents = Callable[[str], dict[str, str] | None]


class ChatIn(BaseModel):
    message: str
    thread_id: str | None = None
    message_id: str | None = None
    autonomy: Literal["ask_first", "ask_important", "handle_it"] | None = None
    undo_of: int | None = None
    # Withdraw (decline) the approval the thread waits on before this message, e.g. to reach a
    # person while a request waits for the bank (decision 177). Never approves anything.
    withdraw_pending: bool = False


class ApprovalIn(BaseModel):
    approve: bool
    actor: Literal["customer", "operator"] = "customer"


class AutonomyIn(BaseModel):
    autonomy: Literal["ask_first", "ask_important", "handle_it"]


class OperatorMessageIn(BaseModel):
    text: str


def core_autonomy(setting: str) -> str:
    """The setting as the core's `SessionConfig` takes it: passed through once the core knows the
    three settings (M6), else "ask" for Ask me first and "act" for the other two."""
    try:
        return SessionConfig(thread_id="-", autonomy=setting).autonomy  # type: ignore[arg-type]
    except ValidationError:
        return "ask" if setting == "ask_first" else "act"


def _tool_names(log: list[dict[str, Any]]) -> dict[str, str]:
    names = {}
    for m in log:
        for c in m.get("tool_calls") or []:
            names[str(c.get("id"))] = str((c.get("function") or {}).get("name", ""))
    return names


def no_policy_found(log: list[dict[str, Any]]) -> bool:
    """The latest policy search in this turn found nothing."""
    names = _tool_names(log)
    searches = [
        m
        for m in log
        if m.get("role") == "tool" and names.get(str(m.get("tool_call_id"))) in SEARCH_TOOLS
    ]
    if not searches:
        return False
    return not confidence.parse_hits(str(searches[-1].get("content") or ""))


def progress_of(state: dict[str, Any]) -> dict[str, Any] | None:
    """Plan progress from the core's state (the multi-agent pattern's plan), else None."""
    plan = state.get("plan")
    if not isinstance(plan, dict) or not plan.get("steps"):
        return None
    steps = [
        {"intent": str(s.get("intent", "")), "status": str(s.get("status", "pending"))}
        for s in plan["steps"]
        if isinstance(s, dict)
    ]
    return {
        "goal": str(plan.get("goal", "")),
        "steps": steps,
        "done": sum(1 for s in steps if s["status"] == "done"),
        "total": len(steps),
    }


# The bank world of the thread the host is driving right now (contracts section 6: one copy of the
# bank's database per conversation; decision 211). The gate's signer and the customer's session
# read it, because a token is bound to its world and the core doesn't know which thread it serves.
_WORLD: ContextVar[str | None] = ContextVar("teller_world", default=None)


def current_world(default: str = "demo") -> str:
    """The world of the thread being driven; outside a thread, TELLER_WORLD or `default`."""
    return _WORLD.get() or os.environ.get("TELLER_WORLD", default)


@contextmanager
def in_world(world: str) -> Iterator[None]:
    token = _WORLD.set(world)
    try:
        yield
    finally:
        _WORLD.reset(token)


def thread_token(key: bytes, thread_id: str) -> str:
    """The customer's proof that a thread is theirs: an HMAC of its ID (decision 177)."""
    return hmac.new(key, f"thread:{thread_id}".encode(), hashlib.sha256).hexdigest()[:40]


def trace_url(trace_id: str) -> str:
    """Grafana Explore on Tempo, searching for the conversation's turns (their spans carry
    `thread_id`; the web host uses the thread ID as the trace ID)."""
    from urllib.parse import quote

    base = os.environ.get("TELLER_GRAFANA_URL", "http://localhost:3001").rstrip("/")
    query = '{ span.thread_id = "' + trace_id.replace('"', "") + '" }'
    pane = {
        "datasource": "tempo",
        "queries": [
            {
                "refId": "A",
                "datasource": {"type": "tempo", "uid": "tempo"},
                "queryType": "traceql",
                "query": query,
                "limit": 20,
            }
        ],
        "range": {"from": "now-24h", "to": "now"},
    }
    return str(web_limits()["trace_url"]).format(
        grafana=base, panes=quote(json.dumps({"a": pane}, separators=(",", ":")), safe="")
    )


class WebHandler:
    """Answers the core's steps for one thread: runs allowed tools, opens approval rows, publishes
    replies and escalations."""

    def __init__(self, app: WebApp, thread: Thread, config: SessionConfig) -> None:
        self.app, self.thread, self.config = app, thread, config
        self.hub = app.hub

    def _publish(self, kind: str, data: dict[str, Any]) -> int:
        return self.hub.publish(self.thread.thread_id, kind, data)

    def on_tools(self, step: HostStep) -> Any:
        results = []
        for c in step.payload["calls"]:
            customer = c.get("customer_id")
            call = ToolCall.make(c["id"], c["tool"], c["args"], customer)
            meta = CallMeta(
                idempotency_key=c.get("idempotency_key"),
                gate_token=c.get("gate_token"),
                world_id=self.app.world_of(self.thread),
                customer_id=customer,
            )
            inner = c.get("inner") or {}
            tool = str(inner.get("tool") or c["tool"])
            started = time.monotonic()
            with spans.tool_span(tool, context=spans.current_turn_context()) as span:
                res = anyio.from_thread.run(self.app.runtime.execute, call, meta)
                code = "ok" if res.ok else res.error.code.value.lower()
                spans.record_tool(span, tool=tool, code=code, latency_s=time.monotonic() - started)
            writes = self.app.writes(tool)
            undo = undo_tool(tool, self.app.rules_file)
            event: dict[str, Any] = {
                "call_id": c["id"],
                "tool": tool,
                "ok": res.ok,
                "attempt": res.attempt,
                "writes": writes,
                # Only a change to the customer's accounts is reported as "Done" (decision 177):
                # reads and conversation tools (verification, unlocks, hand-overs) are not.
                "account_change": writes and tool not in CONVERSATION_TOOLS,
                "reversible": bool(res.ok and writes and undo),
                "undo_tool": undo,
            }
            if res.ok:
                content = (
                    res.data
                    if isinstance(res.data, str)
                    else json.dumps(res.data, ensure_ascii=False)
                )
                if tool in SEARCH_TOOLS:
                    content = self.app.documents_for(self.thread.thread_id, c["args"], content)
                results.append({"call_id": c["id"], "content": content, "error": False})
            else:
                unavailable = res.error.code in UNAVAILABLE_CODES
                event.update(
                    {
                        "code": res.error.code.value,
                        "unavailable": unavailable,
                        "outcome_unknown": res.error.code == ErrorCode.TIMEOUT and writes,
                    }
                )
                results.append(
                    {
                        "call_id": c["id"],
                        "content": res.error.model_dump_json(),
                        "error": True,
                        "unavailable": unavailable,
                    }
                )
            seq = self._publish("tool", event)
            with self.thread.lock:
                self.thread.tool_events[seq] = event
            if res.ok and c["tool"] == GIVE:
                self._handover(c["args"])
            if res.ok and tool in TRANSFER_TOOLS:
                self._transferred(c["args"])
        return results

    def _transferred(self, args: dict[str, Any]) -> None:
        """The agent transferred the customer itself (decision 211). The core escalates only when
        its own code decides to, so the operator's queue hears of this transfer here, with the
        same packet."""
        from teller.core.escalation import build_packet

        if self.thread.escalation is not None:
            return  # an escalation already holds the packet; this transfer completes it
        state = self.app.state_of(self.thread.thread_id) or {}
        summary = str(args.get("summary") or "The agent transferred the customer to a person.")
        packet = build_packet(state, AGENT_TRANSFER, summary).model_dump()
        packet["suggested_next_action"] = packet.pop("suggested_action")
        with self.thread.lock:
            self.thread.escalation = {**packet, "detail": "", "at": self.hub.clock()}
        spans.escalation(AGENT_TRANSFER)
        self._publish("escalate", {"message": TRANSFER_MESSAGE, "reason": AGENT_TRANSFER})

    def _handover(self, args: dict[str, Any]) -> None:
        try:
            arguments = json.loads(args.get("arguments") or "{}")
        except (json.JSONDecodeError, TypeError):
            arguments = {}
        with self.thread.lock:
            hid = f"{self.thread.thread_id}-h{len(self.thread.handovers) + 1}"
            card = {
                "handover_id": hid,
                "tool": str(args.get("discoverable_tool_name", "")),
                "arguments": arguments if isinstance(arguments, dict) else {},
                "status": "waiting",
            }
            self.thread.handovers[hid] = card
        self._publish("handover", dict(card))

    def on_approval(self, step: HostStep) -> Any:
        items = []
        for item in step.payload["items"]:
            call = item.get("call") or {}
            tool = str((call.get("inner") or {}).get("tool") or call.get("tool") or "")
            reversible = undo_tool(tool, self.app.rules_file) is not None
            approver: Literal["operator", "customer"] = (
                "customer" if tool in customer_confirms_only() else "operator"
            )
            row = self.hub.add_approval(self.thread.thread_id, item, reversible, approver)
            items.append({**item, **row.view()})
        with self.thread.lock:
            self.thread.batch = [i["approval_id"] for i in items]
        self._publish("approval", {"items": items})
        return WAIT

    def on_reply(self, step: HostStep) -> Any:
        p = step.payload
        text = str(p.get("text") or "")
        state = self.app.state_of(self.thread.thread_id)
        cites = p.get("citations") or [c.model_dump() for c in confidence.parse_citations(text)]
        conf = p.get("confidence") or {}
        if conf.get("level") not in confidence.LEVELS:
            conf = self.app.score(state) if state is not None else None
        self._publish(
            "reply",
            {
                "text": text,
                "citations": cites,
                "confidence": conf,
                "progress": p.get("progress") or (progress_of(state) if state else None),
                "no_policy": no_policy_found(state.get("log") or []) if state else False,
            },
        )
        return WAIT

    def on_escalate(self, step: HostStep) -> Any:
        packet = dict(step.payload)
        with self.thread.lock:
            self.thread.escalation = {**packet, "at": self.hub.clock()}
        spans.escalation(str(packet.get("reason") or "unknown"))
        # The customer sees what happens next; the operator console reads the full packet.
        self._publish(
            "escalate",
            {"message": str(packet.get("message") or ""), "reason": packet.get("reason")},
        )
        return WAIT


class WebApp:
    """What the endpoints share: the hub, the core, the runtimes and the providers."""

    def __init__(
        self,
        *,
        session: Steps,
        runtime: Any,
        world_id: str,
        clock: Callable[[], float],
        calibrator: confidence.Calibrator | None,
        customer_runtime: Any,
        open_session: Callable[[str], str] | None,
        documents: Documents | None,
        customers: Callable[[], list[dict[str, str]]] | None,
        operator_key: str | None,
        rules_file: Path,
        catalogue: dict[str, ToolSpec],
        approvals: ApprovalStore | None,
        thread_key: bytes | None = None,
        world_per_thread: bool = False,
        new_world: Callable[[str], Any] | None = None,
    ) -> None:
        self.session, self.runtime, self.world_id = session, runtime, world_id
        # With world_per_thread each conversation has its own bank world, named after the thread
        # and created by `new_world` when the thread starts (decision 211); else all share world_id.
        self.world_per_thread, self.new_world = world_per_thread, new_world
        # Signs each thread's customer token; the default wiring passes the gate key, so a token
        # still works after a restart. Without one, a key for this process only.
        self.thread_key = thread_key or secrets.token_bytes(32)
        if approvals is None:
            # TELLER_APPROVAL_EXPIRY_S shortens the expiry for the browser test of an expired
            # request; otherwise the store reads gate.approval_expiry_s (5 minutes).
            override = os.environ.get("TELLER_APPROVAL_EXPIRY_S")
            approvals = ApprovalStore(clock=clock, expiry_s=float(override) if override else None)
        self.hub = Hub(approvals)
        deps = getattr(session, "deps", None)
        if deps is not None and getattr(deps, "consume_approval", None) is None:
            deps.consume_approval = approvals.consume  # the core consumes what was granted, once
        self.calibrator = calibrator or confidence.Calibrator.prior(0.5)
        self.customer_runtime, self.open_session = customer_runtime, open_session
        self.documents, self.customers = documents, customers
        self.operator_key, self.rules_file, self.catalogue = operator_key, rules_file, catalogue
        self.ids = itertools.count(1)
        # M7: False only for the red team's "before" arm; the default wiring never passes it.
        self.defenses = True
        # Decision 218: a search also brings the pages of the product it names, once a conversation.
        # The default wiring turns it on for the live agent.
        self.product_pages = False
        self._products: dict[str, set[str]] = {}

    def documents_for(self, thread_id: str, args: dict[str, Any], content: str) -> str:
        """A policy search's documents, then the pages of the product its query names."""
        if not self.product_pages:
            return content
        from teller.knowledge.search import with_product_pages

        try:
            found = json.loads(content)
        except ValueError:
            return content
        if not isinstance(found, list) or not found:
            return content
        seen = self._products.setdefault(thread_id, set())
        docs = with_product_pages(str(args.get("query", "")), found, seen)
        return json.dumps(docs, ensure_ascii=False)

    def state_of(self, thread_id: str) -> dict[str, Any] | None:
        get = getattr(self.session, "state", None)
        if get is None:
            return None
        try:
            return dict(get(thread_id))
        except Exception:  # noqa: BLE001 - a missing state means "not shown", never a failed reply
            return None

    def score(self, state: dict[str, Any]) -> dict[str, str]:
        return confidence.score_state(state, self.calibrator)

    def writes(self, tool: str) -> bool:
        """Whether a tool can change anything: never for a policy search or a rule's `read`."""
        if tool in SEARCH_TOOLS:
            return False
        rule = load_rules(self.rules_file).get(tool) if self.rules_file.is_file() else None
        if rule is not None and rule.cls == "read":
            return False
        spec = self.catalogue.get(tool)
        return spec.is_write if spec is not None else True

    def token(self, thread_id: str) -> str:
        return thread_token(self.thread_key, thread_id)

    def new_thread_id(self) -> str:
        """An ID no other conversation has. Random by default, so it can't be guessed or collide
        with a thread the checkpointer kept from before a restart (decision 177). With
        TELLER_THREAD_IDS=seeded (recording and replaying the browser flows), `web-<n>`, skipping
        every ID this process or the checkpointer already has."""
        if os.environ.get("TELLER_THREAD_IDS") != "seeded":
            return f"web-{secrets.token_urlsafe(18)}"
        while True:
            candidate = f"web-{next(self.ids)}"
            with self.hub.lock:
                taken = candidate in self.hub.threads
            if not taken and not self.has_thread(candidate):
                return candidate

    def world_of(self, t: Thread) -> str:
        return t.thread_id if self.world_per_thread else self.world_id

    def config(self, t: Thread) -> SessionConfig:
        return SessionConfig(
            thread_id=t.thread_id,
            approvals="ask",
            defenses=self.defenses,
            autonomy=core_autonomy(t.autonomy),  # type: ignore[arg-type]
        )

    def has_thread(self, thread_id: str) -> bool:
        """The checkpointer holds state for the thread (M5): it survives a restart."""
        has = getattr(self.session, "has_thread", None)
        return bool(has and has(thread_id))

    def known(self, thread_id: str) -> Thread | None:
        """This process's thread, or one the checkpointer still holds from before a restart."""
        with self.hub.lock:
            t = self.hub.threads.get(thread_id)
        if t is None and self.has_thread(thread_id):
            t = self.hub.thread(thread_id)
            t.started = True
        return t

    def recover(self, t: Thread, cfg: SessionConfig, handler: WebHandler) -> HostStep | None:
        """Run a `tools` step left pending by a restart (M5; decision 153): the calls carry the
        same idempotency keys, so the bank returns the first results. None when nothing was."""
        pending = getattr(self.session, "pending", None)
        step = pending(t.thread_id) if pending else None
        if step is None or step.kind != "tools":
            return None
        self.hub.publish(t.thread_id, "recovered", {"calls": len(step.payload["calls"])})
        with in_world(self.world_of(t)):
            return drive(self.session, cfg, handler, resume=handler.on_tools(step))

    def drive(self, t: Thread, message: str | None, resume: Any) -> HostStep:
        """Start or resume the core for `t` (the caller holds `t.lock`). A thread the checkpointer
        already holds is never started again; a `tools` step left by a restart runs first."""
        # One trace a turn, as in the benchmark host (decision 216): the operator's trace link and
        # the turn-time, tool-failure and escalation alerts read these.
        turn = spans.start_turn(t.thread_id)
        outcome = "error"
        try:
            with turn.attached(), in_world(self.world_of(t)):
                step = self._drive(t, message, resume)
            outcome = step.kind
            return step
        finally:
            turn.end(outcome)

    def _drive(self, t: Thread, message: str | None, resume: Any) -> HostStep:
        cfg = self.config(t)
        handler = WebHandler(self, t, cfg)
        if not t.started and not self.has_thread(t.thread_id):
            t.started = True
            if self.world_per_thread and self.new_world is not None:
                self.new_world(self.world_of(t))
            step = drive(self.session, cfg, handler, message=message)
        else:
            t.started = True
            recovered = self.recover(t, cfg, handler)
            if recovered is not None and (message is None or recovered.kind != "reply"):
                step = recovered
            else:
                step = drive(self.session, cfg, handler, resume=resume)
        t.status = step.kind
        if step.kind != "approval":
            t.batch = []
        return step

    def settle(self, t: Thread) -> HostStep | None:
        """Resume the core once every approval of the step it waits on is final. An expired one
        escalates (HANDOFF "Escalation": approval waiting): the operator console gets the thread,
        and the core hears the call was not approved."""
        answer = self.hub.batch_answer(t)
        if answer is None:
            return None
        for aid in t.batch:
            row = self.hub.approvals.get(aid)
            if row is not None and row.status == "expired":
                self.hub.publish(t.thread_id, "approval_expired", {"approval_id": aid})
                t.escalation = {
                    "reason": "approval_waiting",
                    "approval_id": aid,
                    "summary": f"An approval for {row.tool} expired before it was decided.",
                    "trace_id": t.thread_id,
                    "at": self.hub.clock(),
                }
                self.hub.publish(
                    t.thread_id, "escalate", {"reason": "approval_waiting", "approval_id": aid}
                )
        t.batch = []
        return self.drive(t, None, answer)

    def sweep(self, only: Thread | None = None, now: float | None = None) -> list[str]:
        """Expire overdue approvals and resume each thread whose step is now fully decided; return
        those threads. With `only` (whose lock the caller holds), only that thread is resumed, so
        no two thread locks are ever held at once."""
        rows = self.hub.expire_due(now)
        threads = {r.thread_id for r in rows}
        if only is not None:
            if only.thread_id in threads or self.hub.batch_answer(only) is not None:
                self.settle(only)
            return [only.thread_id] if only.thread_id in threads else []
        settled = []
        for thread_id in sorted(threads):
            t = self.hub.thread(thread_id)
            with t.lock:
                if self.settle(t) is not None:
                    settled.append(thread_id)
        return settled


def create_app(
    *,
    session: Steps | None = None,
    runtime: Any = None,
    world_id: str = "demo",
    clock: Callable[[], float] = time.time,
    calibrator: confidence.Calibrator | None = None,
    customer_runtime: Any = None,
    open_session: Callable[[str], str] | None = None,
    documents: Documents | None = None,
    customers: Callable[[], list[dict[str, str]]] | None = None,
    operator_key: str | None = None,
    rules_file: Path = RULES_FILE,
    approvals: ApprovalStore | None = None,
    defenses: bool = True,
    thread_key: bytes | None = None,
    sweep_interval_s: float | None = None,
    world_per_thread: bool | None = None,
    new_world: Callable[[str], Any] | None = None,
    product_pages: bool = False,
) -> FastAPI:
    """The web host. Without a session and runtime it builds the agent (`Settings().pattern`)
    behind the rule gate, and runtimes against the bank server named by TELLER_BANK_URL (M6
    replaced the M1 allow-all gate and its TELLER_DEV_ALLOW_ALL guard). `approvals` is M6's
    `ApprovalStore`; without one, an in-memory store on `clock`. `thread_key` signs each thread's
    customer token (decision 177). While the app runs (its lifespan), expired approvals are swept
    every `sweep_interval_s`."""
    if session is None or runtime is None:
        session, runtime = _default_wiring(session, runtime)
        wired = _default_extras(world_id)
        customer_runtime = customer_runtime or wired["customer_runtime"]
        open_session = open_session or wired["open_session"]
        documents = documents or wired["documents"]
        customers = customers or wired["customers"]
        operator_key = operator_key or wired["operator_key"]
        thread_key = thread_key or wired["thread_key"]
        calibrator = calibrator or confidence.load_default()
        # The product gives each conversation its own bank world (decision 211), unless
        # TELLER_WEB_WORLDS=shared keeps the one long-lived world.
        if world_per_thread is None:
            world_per_thread = os.environ.get("TELLER_WEB_WORLDS", "thread") != "shared"
        new_world = new_world or wired["new_world"]
        from teller.config import Settings

        product_pages = product_pages or Settings().product_pages()
    assert session is not None
    w = WebApp(
        session=session,
        runtime=runtime,
        world_id=world_id,
        clock=clock,
        calibrator=calibrator,
        customer_runtime=customer_runtime,
        open_session=open_session,
        documents=documents,
        customers=customers,
        operator_key=operator_key,
        rules_file=rules_file,
        catalogue=load_catalogue(),
        approvals=approvals,
        thread_key=thread_key,
        world_per_thread=bool(world_per_thread),
        new_world=new_world,
    )
    w.defenses = defenses
    w.product_pages = product_pages
    hub = w.hub
    interval = float(
        web_limits()["sweep_interval_s"] if sweep_interval_s is None else sweep_interval_s
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        """Find expired approvals without waiting for anyone to ask, so an approval nobody
        decides escalates and the customer hears so (decision 177)."""

        async def sweeper() -> None:
            while True:
                await asyncio.sleep(interval)
                try:
                    await run_in_threadpool(w.sweep)
                except Exception:  # noqa: BLE001 - one failed sweep must not stop the next
                    pass

        task = asyncio.create_task(sweeper())
        try:
            yield
        finally:
            task.cancel()

    app = FastAPI(title="Teller", lifespan=lifespan)
    app.state.web = w
    app.state.hub = hub
    # Approvals left waiting past their expiry escalate; returns the threads that moved on.
    app.state.expire_approvals = lambda now=None: w.sweep(now=now)

    def operator(x_operator_key: str | None = Header(default=None)) -> None:
        if w.operator_key is None:
            return
        if not x_operator_key or not hmac.compare_digest(x_operator_key, w.operator_key):
            raise HTTPException(status_code=401, detail="operator key required")

    def known(thread_id: str) -> Thread:
        t = w.known(thread_id)
        if t is None:
            raise HTTPException(status_code=404, detail="no such conversation")
        return t

    def owned(thread_id: str, token: str | None) -> Thread:
        """The thread, only for the customer holding its token (decision 177). A wrong or missing
        token gets the same answer as a thread that doesn't exist, so IDs can't be probed."""
        if not token or not hmac.compare_digest(token, w.token(thread_id)):
            raise HTTPException(status_code=403, detail="this conversation isn't yours")
        return known(thread_id)

    def withdraw(t: Thread) -> None:
        """The customer withdraws every open approval of the waiting step: each is declined, so
        nothing runs, and the core hears so before the customer's next message."""
        for aid in list(t.batch):
            row = hub.approvals.get(aid)
            if row is None or row.status in FINAL:
                continue
            try:
                row.decide("customer", False, hub.store)
            except ApprovalError:
                continue
            hub.publish(t.thread_id, "approval_update", {**row.view(), "withdrawn": True})
        w.settle(t)

    def answer(t: Thread, step: HostStep | None) -> dict[str, Any]:
        return {"thread_id": t.thread_id, "status": step.kind if step else t.status}

    # -- customer ---------------------------------------------------------------------------------

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/chat")
    async def chat(
        body: ChatIn, x_thread_token: str | None = Header(default=None)
    ) -> dict[str, Any]:
        created = False
        if body.thread_id:
            thread_id = body.thread_id
            if w.known(thread_id) is not None:
                owned(thread_id, x_thread_token)  # an existing thread only for its own customer
            else:
                created = True
        else:
            with hub.lock:
                opened = hub.first_messages.get(body.message_id or "")
            # A first message resent after a lost answer reaches the thread it opened, never a
            # second one (its message ID is random, so only that customer holds it).
            thread_id = opened or w.new_thread_id()
            created = opened is None
        t = hub.thread(thread_id)
        if created and body.message_id:
            with hub.lock:
                hub.first_messages[body.message_id] = thread_id

        def work() -> dict[str, Any]:
            with t.lock:
                if body.message_id and body.message_id in t.messages:
                    return {**t.messages[body.message_id], "duplicate": True}
                if not t.taken_over:
                    w.sweep(only=t)
                if not t.taken_over and t.waiting_on_approval(hub.approvals):
                    if body.withdraw_pending:
                        withdraw(t)
                    else:
                        waiting_on_bank = any(
                            hub.approvals[a].status == "awaiting_operator"
                            for a in t.batch
                            if a in hub.approvals
                        )
                        raise HTTPException(
                            status_code=409,
                            detail=(
                                "approval_waiting_operator: a person at the bank is still to "
                                "decide the request; cancel it or talk to a person"
                                if waiting_on_bank
                                else "approval_pending: answer the waiting request first"
                            ),
                        )
                if body.undo_of is not None:
                    ev = t.tool_events.get(body.undo_of)
                    if ev is None or not ev.get("reversible"):
                        raise HTTPException(
                            status_code=409, detail="that action can't be undone from here"
                        )
                if body.autonomy and body.autonomy != t.autonomy:
                    t.autonomy = body.autonomy
                    hub.publish(thread_id, "autonomy", {"autonomy": t.autonomy})
                event: dict[str, Any] = {"text": body.message}
                if body.message_id:
                    event["message_id"] = body.message_id
                if body.undo_of is not None:
                    event["undo_of"] = body.undo_of
                hub.publish(thread_id, "customer", event)
                if t.taken_over:
                    out: dict[str, Any] = {"thread_id": thread_id, "status": "operator"}
                else:
                    out = answer(t, w.drive(t, body.message, body.message))
                out["thread_token"] = w.token(thread_id)
                if body.message_id:
                    t.messages[body.message_id] = out
                return out

        return await run_in_threadpool(work)

    @app.post("/approvals/{approval_id}")
    async def answer_approval(
        approval_id: str,
        body: ApprovalIn,
        x_operator_key: str | None = Header(default=None),
        x_thread_token: str | None = Header(default=None),
    ) -> dict[str, Any]:
        if body.actor == "operator":
            operator(x_operator_key)
        with hub.lock:
            row = hub.approvals.get(approval_id)
        if row is None:
            raise HTTPException(status_code=404, detail="no approval request with that ID")
        if body.actor == "customer":
            owned(row.thread_id, x_thread_token)
        t = hub.thread(row.thread_id)

        def work() -> dict[str, Any]:
            with t.lock:
                try:
                    status = row.decide(body.actor, body.approve, hub.store)
                except ApprovalError as e:
                    if e.code == "expired":
                        hub.expire_due()
                        w.settle(t)
                        raise HTTPException(status_code=410, detail=f"expired: {e}") from e
                    raise HTTPException(status_code=409, detail=f"{e.code}: {e}") from e
                hub.publish(t.thread_id, "approval_update", row.view())
                step = w.settle(t)
                return {**answer(t, step), "approval": status}

        return await run_in_threadpool(work)

    @app.post("/threads/{thread_id}/resume", dependencies=[Depends(operator)])
    async def resume_thread(thread_id: str) -> dict[str, Any]:
        """Continue a thread whose pending step is `tools`, after a restart between a tool call
        and its result (M5; decision 153). A host operation: operator key when one is set."""
        t = w.known(thread_id)
        if t is None:
            raise HTTPException(status_code=404, detail="no such thread")

        def work() -> HostStep | None:
            with t.lock:
                step = w.recover(t, w.config(t), WebHandler(w, t, w.config(t)))
                if step is not None:
                    t.status = step.kind
                return step

        step = await run_in_threadpool(work)
        if step is None:
            raise HTTPException(status_code=409, detail="the thread is not waiting on tool results")
        return {"thread_id": thread_id, "status": step.kind}

    @app.post("/threads/{thread_id}/autonomy")
    async def autonomy(
        thread_id: str, body: AutonomyIn, x_thread_token: str | None = Header(default=None)
    ) -> dict[str, Any]:
        t = owned(thread_id, x_thread_token)
        with t.lock:
            t.autonomy = body.autonomy
        hub.publish(thread_id, "autonomy", {"autonomy": body.autonomy})
        return {"thread_id": thread_id, "autonomy": body.autonomy}

    @app.get("/threads/{thread_id}")
    async def thread_view(
        thread_id: str, x_thread_token: str | None = Header(default=None)
    ) -> dict[str, Any]:
        t = owned(thread_id, x_thread_token)
        return {
            "thread_id": thread_id,
            "status": t.status,
            "autonomy": t.autonomy,
            "taken_over": t.taken_over,
            "autonomy_options": list(AUTONOMY),
        }

    @app.post("/handover/{handover_id}")
    async def handover(
        handover_id: str, x_thread_token: str | None = Header(default=None)
    ) -> dict[str, Any]:
        thread_id = handover_id.rsplit("-h", 1)[0]
        t = owned(thread_id, x_thread_token)

        def work() -> dict[str, Any]:
            with t.lock:
                card = t.handovers.get(handover_id)
                if card is None:
                    raise HTTPException(status_code=404, detail="no such hand-over")
                if card["status"] != "waiting":
                    raise HTTPException(status_code=409, detail=f"already {card['status']}")
                state = w.state_of(thread_id) or {}
                customer = state.get("customer_id")
                if not customer:
                    raise HTTPException(
                        status_code=409, detail="verify your identity in the chat first"
                    )
                if w.customer_runtime is None or w.open_session is None:
                    raise HTTPException(status_code=503, detail="the customer path is not set up")
                card["status"] = "running"
                call = ToolCall.make(handover_id, card["tool"], card["arguments"], customer)
                world = w.world_of(t)
                with in_world(world):
                    session_token = w.open_session(str(customer))
                meta = CallMeta(
                    idempotency_key=idempotency_key(thread_id, "handover", call.call_hash, 0),
                    gate_token=None,
                    world_id=world,
                    customer_id=customer,
                    customer_session=session_token,
                )
                res = anyio.from_thread.run(w.customer_runtime.execute, call, meta)
                card["status"] = "done" if res.ok else "failed"
                done = {"handover_id": handover_id, "tool": card["tool"], "ok": res.ok}
                if not res.ok:
                    done["code"] = res.error.code.value
                hub.publish(thread_id, "handover_done", done)
                said = f"I ran {card['tool']}." + (
                    " It worked." if res.ok else f" It failed ({res.error.code.value})."
                )
                hub.publish(thread_id, "customer", {"text": said})
                if t.taken_over or t.waiting_on_approval(hub.approvals):
                    return {"thread_id": thread_id, "status": t.status, "ok": res.ok}
                return {**answer(t, w.drive(t, said, said)), "ok": res.ok}

        return await run_in_threadpool(work)

    @app.get("/policy/{doc_id}")
    async def policy(doc_id: str) -> dict[str, Any]:
        if w.documents is None:
            raise HTTPException(status_code=503, detail="policy documents are not available")
        doc = await run_in_threadpool(w.documents, doc_id)
        if doc is None:
            raise HTTPException(status_code=404, detail="no such policy document")
        return {"doc_id": doc_id, **doc}

    @app.get("/demo/customers")
    async def demo_customers() -> list[dict[str, str]]:
        return w.customers() if w.customers else []

    @app.get("/events/{thread_id}")
    async def events(
        thread_id: str,
        request: Request,
        wait: float = 0.0,
        after: int = 0,
        token: str | None = None,
    ) -> StreamingResponse:
        # EventSource can't send headers, so the token may come as `?token=`.
        owned(thread_id, token or request.headers.get("x-thread-token"))
        last = request.headers.get("last-event-id")
        if last is not None and last.strip().lstrip("-").isdigit():
            after = max(after, int(last) + 1)
        limit = float(web_limits()["events_wait_max_s"])

        keepalive = float(web_limits()["keepalive_s"])

        async def stream() -> Any:
            seq, deadline = after, time.monotonic() + max(0.0, min(wait, limit))
            if wait > 0:
                # Bytes at once, so the browser (and any proxy between) sees the stream open, and
                # a quick reconnect when the host closes it after `wait` (decision 177).
                yield "retry: 1000\n: open\n\n"
            quiet_since = time.monotonic()
            while True:
                for ev in hub.since(thread_id, seq):
                    seq = ev["seq"] + 1
                    quiet_since = time.monotonic()
                    data = json.dumps(ev["data"], ensure_ascii=False)
                    yield f"id: {ev['seq']}\nevent: {ev['kind']}\ndata: {data}\n\n"
                if time.monotonic() >= deadline or await request.is_disconnected():
                    return
                if time.monotonic() - quiet_since >= keepalive:
                    quiet_since = time.monotonic()
                    yield ": ping\n\n"
                await asyncio.sleep(0.2)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    # -- operator ---------------------------------------------------------------------------------

    @app.get("/operator/queue", dependencies=[Depends(operator)])
    async def queue() -> dict[str, Any]:
        await run_in_threadpool(w.sweep)
        with hub.lock:
            rows = [r.view() for r in hub.approvals.values() if r.status not in FINAL]
            threads = list(hub.threads.values())
        escalations = [
            {
                "thread_id": t.thread_id,
                "reason": t.escalation.get("reason"),
                "summary": t.escalation.get("summary"),
                "at": t.escalation.get("at"),
                "taken_over": t.taken_over,
            }
            for t in threads
            if t.escalation is not None
        ]
        return {
            "approvals": sorted(rows, key=lambda r: r["requested_at"]),
            "escalations": escalations,
            "threads": [
                {
                    "thread_id": t.thread_id,
                    "status": t.status,
                    "taken_over": t.taken_over,
                    "autonomy": t.autonomy,
                    "updated_at": t.updated_at,
                }
                for t in sorted(threads, key=lambda t: -t.updated_at)
            ],
        }

    @app.get("/operator/threads/{thread_id}", dependencies=[Depends(operator)])
    async def operator_thread(thread_id: str) -> dict[str, Any]:
        t = known(thread_id)
        state = w.state_of(thread_id) or {}
        with hub.lock:
            rows = [r.view() for r in hub.approvals.values() if r.thread_id == thread_id]
        trace_id = str((t.escalation or {}).get("trace_id") or thread_id)
        return {
            "thread_id": thread_id,
            "status": t.status,
            "autonomy": t.autonomy,
            "taken_over": t.taken_over,
            "customer_id": state.get("customer_id"),
            "escalation": t.escalation,
            "approvals": rows,
            "events": hub.since(thread_id, 0),
            "trace_id": trace_id,
            "trace_url": trace_url(trace_id),
        }

    @app.post("/operator/threads/{thread_id}/takeover", dependencies=[Depends(operator)])
    async def takeover(thread_id: str) -> dict[str, Any]:
        t = known(thread_id)
        with t.lock:
            t.taken_over = True
        hub.publish(thread_id, "takeover", {})
        return {"thread_id": thread_id, "taken_over": True}

    @app.post("/operator/threads/{thread_id}/message", dependencies=[Depends(operator)])
    async def operator_message(thread_id: str, body: OperatorMessageIn) -> dict[str, Any]:
        t = known(thread_id)
        if not t.taken_over:
            raise HTTPException(status_code=409, detail="take over the conversation first")
        hub.publish(thread_id, "operator", {"text": body.text})
        return {"thread_id": thread_id, "sent": True}

    @app.post("/operator/threads/{thread_id}/handback", dependencies=[Depends(operator)])
    async def handback(thread_id: str) -> dict[str, Any]:
        t = known(thread_id)
        with t.lock:
            t.taken_over = False
            t.escalation = None
        hub.publish(thread_id, "handback", {})
        return {"thread_id": thread_id, "taken_over": False}

    @app.get("/operator/documents", dependencies=[Depends(operator)])
    async def operator_documents() -> dict[str, Any]:
        manifest = _manifest()
        docs = getattr(manifest, "documents", None)
        rows = docs() if callable(docs) else (docs or [])
        return {"documents": [d if isinstance(d, dict) else dict(d) for d in rows]}

    @app.post("/operator/documents/{doc_id}/review", dependencies=[Depends(operator)])
    async def review(doc_id: str) -> dict[str, Any]:
        manifest = _manifest()
        manifest.mark_reviewed(doc_id, "operator")
        return {"doc_id": doc_id, "reviewed": True}

    @app.get("/operator/prompts", dependencies=[Depends(operator)])
    async def prompts() -> dict[str, Any]:
        return {"versions": prompt_versions(PROMPTS_DIR)}

    return app


def _manifest() -> Any:
    """M4's knowledge manifest; until it exists, document review answers 503."""
    try:
        manifest_cls: Any = importlib.import_module("teller.knowledge.manifest").Manifest
    except (ImportError, AttributeError) as e:
        raise HTTPException(
            status_code=503, detail="document review needs the knowledge manifest (M4)"
        ) from e
    load = getattr(manifest_cls, "load", None)
    return load() if callable(load) else manifest_cls()


def prompt_versions(root: Path) -> list[dict[str, Any]]:
    """Each prompt folder: its version, files, a hash of its contents and its manifest if any."""
    out = []
    for folder in sorted(p for p in root.iterdir() if p.is_dir() and p.name.startswith("v")):
        h = hashlib.sha256()
        files = sorted(f for f in folder.iterdir() if f.is_file())
        for f in files:
            h.update(f.name.encode() + b"\0" + f.read_bytes() + b"\0")
        manifest: dict[str, Any] = {}
        if (folder / "manifest.json").is_file():
            manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        out.append(
            {
                "version": folder.name,
                "files": [f.name for f in files],
                "hash": h.hexdigest()[:16],
                "parent": manifest.get("parent"),
                "reason": manifest.get("reason"),
                "stage": manifest.get("stage"),
            }
        )
    return out


GRAPH_SCHEMA = "graph"
GRAPH_SQL = Path(__file__).resolve().parents[3] / "ops" / "sql" / "005_graph.sql"


def graph_dsn() -> str:
    """The Postgres the web host keeps graph state in (the same settings as the bank server)."""
    pw_file = os.environ.get("POSTGRES_PASSWORD_FILE", "/run/teller-secrets/postgres_password")
    password = Path(pw_file).read_text(encoding="utf-8").strip()
    host = os.environ.get("POSTGRES_HOST", "postgres")
    db = os.environ.get("POSTGRES_DB", "teller")
    user = os.environ.get("POSTGRES_USER", "postgres")
    return f"postgresql://{user}:{password}@{host}:5432/{db}"


def checkpointer(dsn: str | None = None, *, connect: Any = None, pool: Any = None) -> Any:
    """A `PostgresSaver` on the `graph` schema (M5; decision 153): applies `005_graph.sql`, then
    LangGraph's own migrations, on a connection pool whose every connection has
    `search_path=graph`. `connect` and `pool` replace psycopg's for tests."""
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


def _gate_key() -> bytes:
    path = os.environ.get("TELLER_GATE_KEY_FILE", "/run/teller-secrets/gate_hmac_key")
    with open(path, encoding="utf-8") as fh:
        return fh.read().strip().encode()


def _default_wiring(session: Any, runtime: Any) -> tuple[Any, Any]:
    """M6's wiring: the agent for `Settings().pattern` behind the rule gate (reviewed documents
    from the benchmark's manifest), with graph state in Postgres when TELLER_GRAPH_STATE=postgres,
    and a runtime against the bank server."""
    from teller.gate.policy import RuleGate
    from teller.gate.reviewed import benchmark_reviewed
    from teller.gate.token import sign_token
    from teller.tools.runtime import PerCallMcpTransport, ToolRuntime

    key = _gate_key()

    def signer(call: ToolCall, customer: str | None) -> str:
        # Bound to the world of the thread being driven (decision 211).
        return sign_token(key, call.tool, call.args, customer, current_world(), time.time())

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


def _default_extras(world: str) -> dict[str, Any]:
    """The product's other providers: the customer path for hand-overs, cited passages, the demo
    login's list, and the operator key from the secrets volume."""
    from teller.gate.token import sign_session
    from teller.tools.runtime import PerCallMcpTransport, ToolRuntime

    world = os.environ.get("TELLER_WORLD", world)
    key = _gate_key()
    base = os.environ.get("TELLER_BANK_URL", "http://mcp-bank:8080").rstrip("/")
    op_path = os.environ.get("TELLER_OPERATOR_KEY_FILE", "/run/teller-secrets/operator_password")
    op_key = Path(op_path).read_text(encoding="utf-8").strip() if Path(op_path).is_file() else None

    def new_world(world_id: str) -> None:
        """Create the thread's bank world from the benchmark's seed (POST /host/worlds, signed
        with the host key, as mcp_server/admin.py does)."""
        import urllib.request

        from teller.gate.token import sign_request

        path = "/host/worlds"
        raw = json.dumps({"world_id": world_id, "seed": None}, sort_keys=True).encode("utf-8")
        ts = int(time.time())
        req = urllib.request.Request(base + path, data=raw, method="POST")
        req.add_header("content-type", "application/json")
        req.add_header("x-teller-ts", str(ts))
        req.add_header("x-teller-signature", sign_request(key, "POST", path, raw, ts))
        with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310 - the bank server
            resp.read()

    return {
        "customer_runtime": ToolRuntime(PerCallMcpTransport(base + "/customer/mcp/")),
        "open_session": lambda user_id: sign_session(key, current_world(world), user_id),
        "new_world": new_world,
        "documents": _tau_document,
        "customers": _tau_customers,
        "operator_key": op_key,
        "thread_key": key,
    }


def _tau_document(doc_id: str) -> dict[str, str] | None:  # pragma: no cover - needs the benchmark
    from tau2.domains.banking_knowledge.environment import get_knowledge_base
    from tau2.domains.banking_knowledge.retrieval import create_bm25_retrieval_pipeline

    pipeline = create_bm25_retrieval_pipeline(get_knowledge_base(), top_k=1)
    content = pipeline.get_document_content(doc_id)
    if content is None:
        return None
    return {"title": pipeline.get_document_title(doc_id) or doc_id, "content": content}


def _tau_customers() -> list[dict[str, str]]:  # pragma: no cover - needs the benchmark
    """The demo login's list: seeded customers' names and IDs (identity is still verified in the
    chat)."""
    from tau2.domains.banking_knowledge.environment import get_db

    table = get_db().model_dump().get("users") or {}
    rows = table.get("data", table) if isinstance(table, dict) else {}
    return [
        {"user_id": str(uid), "name": str(u.get("name") or uid)}
        for uid, u in rows.items()
        if isinstance(u, dict)
    ]

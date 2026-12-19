"""The web host's in-memory state: per-thread event logs, threads, hand-overs, and the customer's
and operator's view of each approval (plan 10 Tasks 1 and 2; decisions 172 and 176).

The approval itself is a row in M6's `ApprovalStore`: one call hash, decided once, consumed once by
the core's approve node, expiring after `gate.approval_expiry_s`. This module adds the stages of
"Autonomy the customer controls" on top: the customer confirms first; an irreversible call then
needs the operator, whose decision is the one the store records. A reversible call is decided in
the store by the customer's confirmation. An expired row counts as declined, so its call never runs.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import yaml

from teller.config import LIMITS_FILE, SRC
from teller.gate.approvals import ApprovalError as StoreError
from teller.gate.approvals import ApprovalStore

Actor = Literal["customer", "operator"]
AUTONOMY = ("ask_first", "ask_important", "handle_it")
DEFAULT_AUTONOMY = "ask_important"
FINAL = ("approved", "declined", "expired")
RULES_FILE = SRC / "gate" / "rules.yaml"


def web_limits() -> dict[str, Any]:
    return dict(yaml.safe_load(LIMITS_FILE.read_text(encoding="utf-8"))["web"])


def undo_tool(tool: str, rules_file: Path = RULES_FILE) -> str | None:
    """The tool that undoes `tool`, from `rules.yaml`. Without an `undo` entry, the tool is
    irreversible whatever its class says (CLAUDE.md design rules)."""
    if not rules_file.is_file():
        return None
    rules = yaml.safe_load(rules_file.read_text(encoding="utf-8")) or {}
    entry = rules.get(tool) if isinstance(rules, dict) else None
    undo = entry.get("undo") if isinstance(entry, dict) else None
    return str(undo) if undo else None


def customer_confirms_only() -> frozenset[str]:
    """Irreversible tools whose approval is the customer's own confirmation, with no operator step
    (decision 177): `web.customer_confirms_only` in limits.yaml. The gate still asks for one."""
    return frozenset(str(t) for t in web_limits().get("customer_confirms_only") or [])


class ApprovalError(Exception):
    def __init__(self, code: Literal["expired", "decided", "stage"], message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass
class ApprovalRow:
    """The web's view of one `ApprovalStore` row: its stage for the customer and the operator."""

    approval_id: str  # the store's ID, the one clients use
    item_id: str  # the core's ID for the same call (its resume value is keyed by it)
    thread_id: str
    call_hash: str
    tool: str
    rule: str
    reason: str
    reversible: bool
    requested_at: float
    expires_at: float
    status: str = "awaiting_customer"
    decisions: list[dict[str, Any]] = field(default_factory=list)
    approver: Literal["operator", "customer"] = "operator"

    @property
    def needs_operator(self) -> bool:
        return not self.reversible and self.approver == "operator"

    def view(self) -> dict[str, Any]:
        return {
            "approval_id": self.approval_id,
            "thread_id": self.thread_id,
            "call_hash": self.call_hash,
            "tool": self.tool,
            "rule": self.rule,
            "reason": self.reason,
            "reversible": self.reversible,
            "needs_operator": self.needs_operator,
            "approver": self.approver,
            "requested_at": self.requested_at,
            "expires_at": self.expires_at,
            "status": self.status,
            "decisions": list(self.decisions),
        }

    def decide(self, actor: Actor, approve: bool, store: ApprovalStore) -> str:
        """Apply one decision. The store records the decision that settles the row: a decline from
        anyone, the customer's yes on a reversible call, the operator's yes on an irreversible one.
        Raises `ApprovalError` for an expired row, a row already decided, or an actor at the wrong
        stage. Either side can decline (withdraw) at any open stage; the customer approves only at
        the first, the operator only after the customer."""
        if self.status in FINAL:
            raise ApprovalError("decided", f"this request was already {self.status}")
        if store.clock() >= self.expires_at:
            self.status = "expired"
            raise ApprovalError("expired", "this request expired before it was decided")
        if actor == "customer" and approve and self.status != "awaiting_customer":
            raise ApprovalError("stage", "the customer has already confirmed this request")
        if actor == "operator" and approve and self.status != "awaiting_operator":
            raise ApprovalError("stage", "the customer has not confirmed this request yet")
        settles = not approve or actor == "operator" or not self.needs_operator
        if settles:
            try:
                store.decide(self.approval_id, approve, actor=actor)
            except StoreError as e:
                row = store.get(self.approval_id)
                if (row is not None and row.status == "expired") or "expired" in str(e):
                    self.status = "expired"
                    raise ApprovalError("expired", str(e)) from e
                raise ApprovalError("decided", str(e)) from e
            self.status = "approved" if approve else "declined"
        else:
            self.status = "awaiting_operator"
        self.decisions.append({"actor": actor, "approve": approve, "at": store.clock()})
        return self.status


@dataclass
class Thread:
    thread_id: str
    autonomy: str = DEFAULT_AUTONOMY
    started: bool = False
    status: str = "new"
    taken_over: bool = False
    escalation: dict[str, Any] | None = None
    batch: list[str] = field(default_factory=list)
    messages: dict[str, dict[str, Any]] = field(default_factory=dict)
    handovers: dict[str, dict[str, Any]] = field(default_factory=dict)
    tool_events: dict[int, dict[str, Any]] = field(default_factory=dict)
    updated_at: float = 0.0
    lock: threading.RLock = field(default_factory=threading.RLock)

    def waiting_on_approval(self, rows: dict[str, ApprovalRow]) -> bool:
        return any(rows[a].status not in FINAL for a in self.batch if a in rows)


class Hub:
    """Per-thread event logs, threads and approval views, over M6's `ApprovalStore`."""

    def __init__(self, store: ApprovalStore, clock: Callable[[], float] | None = None) -> None:
        self.store = store
        self.clock = clock or store.clock
        self.events: dict[str, list[dict[str, Any]]] = {}
        self.threads: dict[str, Thread] = {}
        self.approvals: dict[str, ApprovalRow] = {}
        self.first_messages: dict[str, str] = {}  # message ID that opened a thread -> thread ID
        self.lock = threading.Lock()

    def thread(self, thread_id: str) -> Thread:
        with self.lock:
            t = self.threads.get(thread_id)
            if t is None:
                t = self.threads[thread_id] = Thread(thread_id, updated_at=self.clock())
            return t

    def publish(self, thread_id: str, kind: str, data: dict[str, Any]) -> int:
        with self.lock:
            log = self.events.setdefault(thread_id, [])
            seq = len(log)
            log.append({"seq": seq, "kind": kind, "data": data})
            t = self.threads.get(thread_id)
            if t is not None:
                t.updated_at = self.clock()
            return seq

    def since(self, thread_id: str, seq: int) -> list[dict[str, Any]]:
        with self.lock:
            return list(self.events.get(thread_id, [])[max(0, seq) :])

    def add_approval(
        self,
        thread_id: str,
        item: dict[str, Any],
        reversible: bool,
        approver: Literal["operator", "customer"] = "operator",
    ) -> ApprovalRow:
        call = item.get("call") or {}
        inner = call.get("inner") or {}
        stored = self.store.request(
            thread_id,
            str(item.get("call_hash", "")),
            str(item.get("rule", "")),
            list(item.get("evidence") or []),
        )
        row = ApprovalRow(
            approval_id=stored.approval_id,
            item_id=str(item["approval_id"]),
            thread_id=thread_id,
            call_hash=stored.call_hash,
            tool=str(inner.get("tool") or call.get("tool") or ""),
            rule=stored.rule_id,
            reason=str(item.get("reason", "")),
            reversible=reversible,
            requested_at=stored.requested_at,
            expires_at=stored.expires_at,
            approver=approver,
        )
        with self.lock:
            self.approvals[row.approval_id] = row
        return row

    def expire_due(self, now: float | None = None) -> list[ApprovalRow]:
        """Expire overdue rows in the store, and every open view past its expiry; return the views
        that changed."""
        now = self.store.clock() if now is None else now
        expired = {a.approval_id for a in self.store.expire(now)}
        out = []
        with self.lock:
            for row in self.approvals.values():
                if row.status not in FINAL and (
                    row.approval_id in expired or now >= row.expires_at
                ):
                    row.status = "expired"
                    out.append(row)
        return out

    def batch_answer(self, t: Thread) -> dict[str, bool] | None:
        """The core's resume value once every row of the step it waits on is final, else None."""
        with self.lock:
            rows = [self.approvals[a] for a in t.batch if a in self.approvals]
            if not rows or any(r.status not in FINAL for r in rows):
                return None
            return {r.item_id: r.status == "approved" for r in rows}

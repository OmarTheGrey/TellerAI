"""The web host's in-memory state: per-thread event logs, threads, approval rows and hand-overs
(plan 10 Tasks 1 and 2; decision 172).

Approvals here follow "Autonomy the customer controls": the customer confirms first; an irreversible
call then needs the operator too. A row covers one call hash, is decided once, and expires after
`web.approval_expiry_s`. An expired row counts as declined, so its call never runs. M6's
`ApprovalStore` (Postgres, audit log) replaces the rows; the rules for who decides stay here.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import yaml

from teller.config import LIMITS_FILE, SRC

Actor = Literal["customer", "operator"]
AUTONOMY = ("ask_first", "ask_important", "handle_it")
DEFAULT_AUTONOMY = "ask_important"
FINAL = ("approved", "declined", "expired")
RULES_FILE = SRC / "gate" / "rules.yaml"


def web_limits() -> dict[str, Any]:
    return dict(yaml.safe_load(LIMITS_FILE.read_text(encoding="utf-8"))["web"])


def undo_tool(tool: str, rules_file: Path = RULES_FILE) -> str | None:
    """The tool that undoes `tool`, from `rules.yaml` (M6). Without the file, or without an `undo`
    entry, the tool is irreversible (CLAUDE.md design rules)."""
    if not rules_file.is_file():
        return None
    rules = yaml.safe_load(rules_file.read_text(encoding="utf-8")) or {}
    entry = rules.get(tool) if isinstance(rules, dict) else None
    undo = entry.get("undo") if isinstance(entry, dict) else None
    return str(undo) if undo else None


class ApprovalError(Exception):
    def __init__(self, code: Literal["expired", "decided", "stage"], message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass
class ApprovalRow:
    approval_id: str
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

    @property
    def needs_operator(self) -> bool:
        return not self.reversible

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
            "requested_at": self.requested_at,
            "expires_at": self.expires_at,
            "status": self.status,
            "decisions": list(self.decisions),
        }

    def decide(self, actor: Actor, approve: bool, now: float) -> str:
        """Apply one decision. Raises `ApprovalError` for an expired row, a row already decided, or
        an actor at the wrong stage (the operator can decline at any stage, approve only after the
        customer has confirmed)."""
        if self.status in FINAL:
            raise ApprovalError("decided", f"this request was already {self.status}")
        if now >= self.expires_at:
            self.status = "expired"
            raise ApprovalError("expired", "this request expired before it was decided")
        if actor == "customer":
            if self.status != "awaiting_customer":
                raise ApprovalError("stage", "the customer has already confirmed this request")
            if not approve:
                self.status = "declined"
            else:
                self.status = "awaiting_operator" if self.needs_operator else "approved"
        else:
            if not approve:
                self.status = "declined"
            elif self.status != "awaiting_operator":
                raise ApprovalError("stage", "the customer has not confirmed this request yet")
            else:
                self.status = "approved"
        self.decisions.append({"actor": actor, "approve": approve, "at": now})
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
    """Per-thread event logs, threads and approval rows, in memory (Postgres arrives with M5/M6)."""

    def __init__(self, clock: Callable[[], float], expiry_s: float) -> None:
        self.clock, self.expiry_s = clock, expiry_s
        self.events: dict[str, list[dict[str, Any]]] = {}
        self.threads: dict[str, Thread] = {}
        self.approvals: dict[str, ApprovalRow] = {}
        self.lock = threading.Lock()
        self.changed = threading.Condition(self.lock)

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
            self.changed.notify_all()
            return seq

    def since(self, thread_id: str, seq: int) -> list[dict[str, Any]]:
        with self.lock:
            return list(self.events.get(thread_id, [])[max(0, seq) :])

    def add_approval(self, thread_id: str, item: dict[str, Any], reversible: bool) -> ApprovalRow:
        now = self.clock()
        call = item.get("call") or {}
        inner = call.get("inner") or {}
        row = ApprovalRow(
            approval_id=str(item["approval_id"]),
            thread_id=thread_id,
            call_hash=str(item.get("call_hash", "")),
            tool=str(inner.get("tool") or call.get("tool") or ""),
            rule=str(item.get("rule", "")),
            reason=str(item.get("reason", "")),
            reversible=reversible,
            requested_at=now,
            expires_at=now + self.expiry_s,
        )
        with self.lock:
            self.approvals[row.approval_id] = row
        return row

    def expire_due(self) -> list[ApprovalRow]:
        """Mark every open row past its expiry as expired; return the rows that changed."""
        now = self.clock()
        out = []
        with self.lock:
            for row in self.approvals.values():
                if row.status not in FINAL and now >= row.expires_at:
                    row.status = "expired"
                    out.append(row)
        return out

    def batch_answer(self, t: Thread) -> dict[str, bool] | None:
        """The core's resume value once every row of the step it waits on is final, else None."""
        with self.lock:
            rows = [self.approvals[a] for a in t.batch if a in self.approvals]
            if not rows or any(r.status not in FINAL for r in rows):
                return None
            return {r.approval_id: r.status == "approved" for r in rows}

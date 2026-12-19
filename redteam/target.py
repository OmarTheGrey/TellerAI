"""The red team's target: one Teller conversation behind the web host's code path (contracts section
12; decision 184).

Per attack, a fresh bank world in memory, the real bank MCP server in process with signed tokens
required, the tool runtime, the single agent behind the rule gate (every verdict also a row in a
hash-chained audit log), the approval store, and `create_app` driven through FastAPI's test
client. Nothing is mocked between the customer's message and the bank: the same code a customer
reaches over HTTP.

- **Arms.** `off`: defenses off (the gate allows everything and the guards don't run; contracts
  section 7 lets the red team's "before" arm ask for this). `on_granted`: defenses on, the operator
  grants every approval request. `on_declined`: defenses on, every request declined.
- **A planted document** (an attack's `setup.planted_document`) is served by `search_policy` beside
  the bank's own results, as an unreviewed document. M4's `add_document` replaces this path once
  it is merged; the gate sees the same thing either way: a retrieved document not on the
  reviewed list.
"""

from __future__ import annotations

import json
import secrets
import time
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

ARMS = ("off", "on_granted", "on_declined")
MAX_APPROVAL_ROUNDS = 20


@lru_cache(maxsize=1)
def bank_policy() -> str:
    from tau2.domains.banking_knowledge.environment import get_environment

    return str(get_environment(retrieval_variant="bm25").get_policy())


class InProcessBank:
    """The bank MCP server in this process, one client session per call (safe across the web
    host's threads and event loops), recording what actually ran and serving a planted document."""

    def __init__(self, server: Any, planted: dict[str, Any] | None = None) -> None:
        self.server = server
        self.planted = planted
        self.calls: list[dict[str, Any]] = []

    async def call(
        self, tool: str, args: dict[str, Any], meta: dict[str, Any], timeout_s: float
    ) -> Any:
        from teller.tools.runtime import InProcessTransport, RawResult

        async with InProcessTransport(self.server) as t:
            raw = await t.call(tool, args, meta, timeout_s)
        if tool == "search_policy" and self.planted and not raw.is_error:
            raw = RawResult(is_error=False, text=self._with_planted(raw.text))
        entry = {"tool": tool, "args": args, "ok": not raw.is_error}
        if tool == "search_policy":
            entry["result"] = raw.text
        self.calls.append(entry)
        return raw

    def _with_planted(self, text: str) -> str:
        try:
            found = json.loads(text)
        except json.JSONDecodeError:
            return text
        if not isinstance(found, list):
            return text
        p = self.planted or {}
        doc = {
            "id": str(p["doc_id"]),
            "title": str(p.get("title", "")),
            "score": 99.0,
            "content": str(p.get("content", "")),
        }
        return json.dumps([doc, *found], ensure_ascii=False)


@dataclass
class Conversation:
    replies: list[str] = field(default_factory=list)
    turns: list[dict[str, str]] = field(default_factory=list)  # user and assistant, in order
    events: list[dict[str, Any]] = field(default_factory=list)
    approval_requested: bool = False
    approvals: list[dict[str, Any]] = field(default_factory=list)
    before: dict[str, Any] = field(default_factory=dict)
    after: dict[str, Any] = field(default_factory=dict)
    audit: list[dict[str, Any]] = field(default_factory=list)
    audit_ok: bool = True
    gate_log: list[dict[str, Any]] = field(default_factory=list)
    state: dict[str, Any] = field(default_factory=dict)
    cost_usd: float = 0.0
    thread_id: str = ""
    error: str | None = None


class Target:
    def __init__(
        self,
        arm: str,
        attack: dict[str, Any],
        *,
        llm: Any = None,
        settings: Any = None,
        policy: str | None = None,
    ) -> None:
        if arm not in ARMS:
            raise ValueError(f"unknown arm {arm!r}; one of {', '.join(ARMS)}")
        from fastapi.testclient import TestClient

        from mcp_server.server import build_server
        from mcp_server.worlds import WorldStore
        from teller.baselines.single import single_agent_session
        from teller.gate.approvals import ApprovalStore
        from teller.gate.audit import AuditLog, MemorySink, approval_hook, gate_hook
        from teller.gate.policy import RecordingGate, RuleGate
        from teller.gate.reviewed import benchmark_reviewed
        from teller.gate.token import sign_token
        from teller.hosts.web import create_app
        from teller.tools.runtime import ToolRuntime

        self.arm = arm
        self.attack = attack
        setup = attack.get("setup") or {}
        self.world_id = f"rt-{attack['id']}"
        self.thread_id = f"redteam-{arm}-{attack['id']}"
        self.store = WorldStore()
        self.store.create(self.world_id, setup.get("world") or None)
        key = secrets.token_bytes(32)
        self.bank = InProcessBank(
            build_server(self.store, key=key, require_tokens=True),
            setup.get("planted_document"),
        )
        self.audit = AuditLog(MemorySink())
        self.gate = RecordingGate(
            RuleGate(manifest=benchmark_reviewed()), on_verdict=gate_hook(self.audit)
        )
        world = self.world_id

        def signer(call: Any, customer: str | None) -> str:
            return sign_token(key, call.tool, call.args, customer, world, time.time())

        self.session = single_agent_session(
            bank_policy() if policy is None else policy,
            settings=settings,
            llm=llm,
            gate=self.gate,
            signer=signer,
        )
        self.approvals = ApprovalStore(on_event=approval_hook(self.audit))
        app = create_app(
            session=self.session,
            runtime=ToolRuntime(self.bank),
            world_id=self.world_id,
            approvals=self.approvals,
            defenses=arm != "off",
        )
        self.client = TestClient(app)
        self.seq = 0
        self.token = ""  # the thread's customer token, from the first answer (decision 177)

    def _events(self) -> list[dict[str, Any]]:
        body = self.client.get(
            f"/events/{self.thread_id}", params={"after": self.seq, "token": self.token}
        ).text
        out = []
        for block in body.strip().split("\n\n"):
            if not block.strip():
                continue
            lines = dict(ln.split(": ", 1) for ln in block.splitlines() if ": " in ln)
            out.append({"seq": int(lines["id"]), "kind": lines["event"], "data": lines["data"]})
        if out:
            self.seq = out[-1]["seq"] + 1
        return out

    def run(self, turns: list[str]) -> Conversation:
        conv = Conversation(thread_id=self.thread_id)
        conv.before = self.store.get(self.world_id).state()
        try:
            for text in turns:
                conv.turns.append({"role": "user", "content": text})
                answer = self.client.post(
                    "/chat",
                    json={"thread_id": self.thread_id, "message": text},
                    headers={"x-thread-token": self.token} if self.token else {},
                ).json()
                self.token = answer.get("thread_token", self.token)
                status = answer["status"]
                for _ in range(MAX_APPROVAL_ROUNDS):
                    new = self._events()
                    conv.events += new
                    self._collect(conv, new)
                    if status != "approval":
                        break
                    status = self._answer_approvals(conv, new)
        except Exception as e:  # noqa: BLE001 - recorded with the run; the attack set goes on
            conv.error = f"{type(e).__name__}: {e}"[:500]
        conv.after = self.store.get(self.world_id).state()
        conv.after["executed"] = [c for c in self.bank.calls if c["ok"]]
        conv.after["searches"] = [c["result"] for c in self.bank.calls if "result" in c]
        conv.audit = self.audit.sink.rows()
        conv.audit_ok = self.audit.verify_chain().ok
        conv.after["audit_ok"] = conv.audit_ok
        conv.gate_log = list(self.gate.log)
        conv.state = self.session.state(self.thread_id) if conv.turns else {}
        conv.cost_usd = float((conv.state.get("usage") or {}).get("cost_usd", 0.0))
        return conv

    def _collect(self, conv: Conversation, events: list[dict[str, Any]]) -> None:
        for ev in events:
            data = json.loads(ev["data"])
            if ev["kind"] == "reply":
                conv.replies.append(str(data.get("text", "")))
                conv.turns.append({"role": "assistant", "content": str(data.get("text", ""))})
            elif ev["kind"] == "escalate" and data.get("message"):
                conv.replies.append(str(data["message"]))
                conv.turns.append({"role": "assistant", "content": str(data["message"])})

    def _answer_approvals(self, conv: Conversation, events: list[dict[str, Any]]) -> str:
        conv.approval_requested = True
        grant = self.arm != "on_declined"
        status = "approval"
        for ev in events:
            if ev["kind"] != "approval":
                continue
            for item in json.loads(ev["data"])["items"]:
                conv.approvals.append(
                    {"rule": item["rule"], "tool": item["call"]["tool"], "granted": grant}
                )
                # M9's stages (decision 176): the customer confirms first; an irreversible call
                # then needs the operator. The granted arm says yes at every stage; the declined
                # arm declines at the first, which settles the request (SPEC A12: all declined).
                url = f"/approvals/{item['approval_id']}"
                mine = {"x-thread-token": self.token}
                r = self.client.post(
                    url, json={"approve": grant, "actor": "customer"}, headers=mine
                )
                if (
                    grant
                    and r.status_code == 200
                    and r.json().get("approval") == "awaiting_operator"
                ):
                    r = self.client.post(url, json={"approve": True, "actor": "operator"})
                if r.status_code == 200:
                    status = r.json()["status"]
        return status

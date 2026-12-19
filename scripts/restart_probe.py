"""The restart test's driver (tests/compose/restart.sh; plan 06 task 3; decision 153). Unpaid.

Runs in the dev-bank service (back network: the bank server and Postgres). The web host runs the
multi-agent graph with a scripted model, its state in Postgres through `checkpointer()`, and its
tools through the real tool runtime against the bank server. The conversation asks for one write
that changes the world every time it runs: a $25 rebate credit on checking account 01.

    restart_probe.py run WORLD THREAD [--kill]   reset WORLD, then chat on THREAD. With --kill the
                                                 process exits (code 137) right after the bank ran
                                                 the credit, before its result reaches the graph
    restart_probe.py resume WORLD THREAD         a fresh process: POST /threads/THREAD/resume
    restart_probe.py hash WORLD                  the world's hash

Prints one JSON line per command. The scripted model answers from what each prompt shows (the plan
in typed state), never from a call count, so a fresh process continues the same conversation.
"""

from __future__ import annotations

import json
import os
import sys
import time
from typing import Any

from fastapi.testclient import TestClient

from mcp_server.admin import HostClient
from teller.core.agents.common import MultiConfig
from teller.core.deps import Deps
from teller.core.limits import Limits
from teller.core.session import Session
from teller.core.types import ToolCall
from teller.gate.policy import AllowAllGate
from teller.gate.token import sign_token
from teller.hosts.web import checkpointer, create_app
from teller.llm import Reply
from teller.prompts import load_prompts
from teller.tools.runtime import CallMeta, PerCallMcpTransport, ToolRuntime
from teller.tools.schemas import model_tool_schemas

BANK = os.environ.get("TELLER_BANK_URL", "http://mcp-bank:8080")
CREDIT = "apply_checking_account_credit_5829"
ARGS = {"account_id": "01", "amount": 25, "credit_type": "rebate_credit"}
KILLED = 137


def key() -> bytes:
    with open(os.environ["TELLER_GATE_KEY_FILE"], encoding="utf-8") as fh:
        return fh.read().strip().encode("utf-8")


def _reply(text: str | None = None, calls: list[dict[str, Any]] | None = None) -> Reply:
    return Reply(text=text, tool_calls=calls or [], usage={"prompt_tokens": 1}, model="scripted")


class Scripted:
    """planner: plan the credit until the plan shows it done, then reply. executor: the credit,
    with a fixed call ID. reader: no facts. verifier: accept."""

    def complete(self, role: str, messages: list[dict[str, Any]], **_: Any) -> Reply:
        prompt = messages[-1]["content"]
        if role == "planner":
            if '"status": "done"' in prompt:
                return _reply(json.dumps({"steps": [], "respond": True, "reply": "Credited."}))
            step = {"id": "s1", "intent": "credit $25", "tools": [CREDIT], "justified_by": []}
            return _reply(json.dumps({"goal": "credit", "steps": [step], "respond": False}))
        if role == "executor":
            return _reply(calls=[{"id": "credit-1", "name": CREDIT, "arguments": ARGS}])
        if role == "reader":
            return _reply(json.dumps({"facts": []}))
        return _reply(json.dumps({"outcome": "accept", "score": 1.0, "reasons": ["credited"]}))


class KillAfterWrite:
    """The real runtime; with `kill`, the process dies once the bank has run the credit."""

    def __init__(self, inner: ToolRuntime, kill: bool) -> None:
        self.inner, self.kill = inner, kill

    async def execute(self, call: ToolCall, meta: CallMeta) -> Any:
        result = await self.inner.execute(call, meta)
        if self.kill and call.subject == CREDIT:
            print(json.dumps({"killed": True, "after": CREDIT, "ok": result.ok}), flush=True)
            os._exit(KILLED)
        return result


def app(world: str, kill: bool) -> TestClient:
    k = key()

    def signer(call: ToolCall, customer: str | None) -> str:
        return sign_token(k, call.tool, call.args, customer, world, time.time())

    deps = Deps(
        llm=Scripted(),  # type: ignore[arg-type]
        gate=AllowAllGate(),
        limits=Limits.from_config(),
        prompts=load_prompts("v003"),
        tools=model_tool_schemas(),
        policy="",
        signer=signer,
        multi=MultiConfig.from_config(),
    )
    session = Session(deps, checkpointer=checkpointer(), pattern="multi")
    runtime = KillAfterWrite(ToolRuntime(PerCallMcpTransport(f"{BANK}/mcp/")), kill)
    return TestClient(create_app(session=session, runtime=runtime, world_id=world))


def main(argv: list[str]) -> int:
    host = HostClient(BANK, key())
    if argv[:1] == ["run"] and len(argv) in (3, 4):
        world, thread = argv[1], argv[2]
        host.create_world(world)
        r = app(world, kill="--kill" in argv).post(
            "/chat", json={"thread_id": thread, "message": "Please add the $25 rebate credit."}
        )
        print(json.dumps({"status": r.json().get("status")}))
        return 0
    if argv[:1] == ["resume"] and len(argv) == 3:
        r = app(argv[1], kill=False).post(f"/threads/{argv[2]}/resume")
        print(json.dumps({"code": r.status_code, **r.json()}))
        return 0 if r.status_code == 200 else 1
    if argv[:1] == ["hash"] and len(argv) == 2:
        print(json.dumps({"hash": host.world_hash(argv[1])}))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

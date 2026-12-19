"""One conversation turn through the web host's loop and the real tool runtime against the running
bank server, to see what a broken tool does (`make break-probe WORLD=…`; tests/compose/break.sh).

The model is scripted (no paid call): it asks to change customer 123's email, then confirms. What is
measured is everything around it: how many tries reached the bank, what the customer was told, and
whether the world changed. Prints one JSON line:

    {"ok", "tries", "server_hits", "message", "hash_before", "hash_after"}

    break_probe.py WORLD email|credit
"""

from __future__ import annotations

import json
import os
import sys
import time
from typing import Any

import anyio

from mcp_server.admin import HostClient
from teller.config import Settings
from teller.core.deps import Deps
from teller.core.session import Session
from teller.core.types import HostStep, SessionConfig, ToolCall
from teller.gate.policy import AllowAllGate
from teller.gate.token import sign_token
from teller.hosts.loop import WAIT, drive
from teller.llm import Reply
from teller.prompts import load_prompts
from teller.tools.runtime import CallMeta, PerCallMcpTransport, ToolRuntime
from teller.tools.schemas import model_tool_schemas

BANK = os.environ.get("TELLER_BANK_URL", "http://mcp-bank:8080")
TOOL = "change_user_email"


DONE = "Done: the change has been made."
CREDIT = "apply_checking_account_credit_5829"
CREDIT_ARGS = {"account_id": "01", "amount": 25, "credit_type": "rebate_credit"}


def scenario_call(scenario: str) -> tuple[str, dict[str, Any]]:
    """email: change customer 123's email (a visible write). credit: a $25 rebate credit on
    checking account 01 (a hidden write that adds money each time it runs, so a double write would
    show in the world's hash)."""
    if scenario == "credit":
        return "call_discoverable_agent_tool", {
            "agent_tool_name": CREDIT,
            "arguments": json.dumps(CREDIT_ARGS),
        }
    return TOOL, {"user_id": "123", "new_email": f"probe-{scenario}@example.com"}


class Scripted:
    def __init__(self, scenario: str) -> None:
        name, args = scenario_call(scenario)
        self.replies = [
            Reply(tool_calls=[{"id": "probe-1", "name": name, "arguments": args}]),
            Reply(text=DONE),
        ]

    def complete(
        self,
        role: str,
        messages: list[dict[str, Any]],
        tools: Any = None,
        schema: Any = None,
        *,
        max_cost_usd: float | None = None,
    ) -> Reply:
        return self.replies.pop(0)


class Handler:
    def __init__(self, runtime: ToolRuntime, world: str) -> None:
        self.runtime, self.world = runtime, world
        self.tries: list[int] = []

    def on_tools(self, step: HostStep) -> Any:
        out = []
        for c in step.payload["calls"]:
            call = ToolCall.make(c["id"], c["tool"], c["args"], c.get("customer_id"))
            meta = CallMeta(
                idempotency_key=c["idempotency_key"],
                gate_token=c.get("gate_token"),  # minted by the core after the gate's verdict
                world_id=self.world,
                customer_id=c.get("customer_id"),
            )
            res = anyio.run(self.runtime.execute, call, meta)
            self.tries.append(res.attempt)
            if res.ok:
                out.append({"call_id": c["id"], "content": str(res.data), "error": False})
            else:
                assert res.error is not None
                out.append(
                    {
                        "call_id": c["id"],
                        "content": res.error.model_dump_json(),
                        "error": True,
                        "unavailable": res.error.code in ("TIMEOUT", "UPSTREAM"),
                    }
                )
        return out

    def on_approval(self, step: HostStep) -> Any:
        return True

    def on_reply(self, step: HostStep) -> Any:
        return WAIT

    def on_escalate(self, step: HostStep) -> Any:
        return WAIT


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[1] not in ("email", "credit"):
        print(__doc__)
        return 2
    world, scenario = argv
    with open(os.environ["TELLER_GATE_KEY_FILE"], encoding="utf-8") as fh:
        key = fh.read().strip().encode("utf-8")
    host = HostClient(BANK, key)
    before = host.world_hash(world)
    settings = Settings(env_file="/nonexistent")
    deps = Deps(
        llm=Scripted(scenario),
        gate=AllowAllGate(),
        limits=settings.limits,
        prompts=load_prompts("v001"),
        tools=model_tool_schemas(),
        policy="",
        signer=lambda c, customer: sign_token(key, c.tool, c.args, customer, world, time.time()),
    )
    handler = Handler(ToolRuntime(PerCallMcpTransport(f"{BANK}/mcp/")), world)
    cfg = SessionConfig(thread_id=f"break-{world}", customer_id="123")
    step = drive(Session(deps), cfg, handler, message="Please make the change.")
    acting = CREDIT if scenario == "credit" else TOOL
    hits = host.faults().get(acting, {}).get("hits", 0)
    print(
        json.dumps(
            {
                "ok": step.kind == "reply" and step.payload.get("text") == DONE,
                "tries": max(handler.tries) if handler.tries else 0,
                "server_hits": hits,
                "message": step.payload.get("text", ""),
                "hash_before": before,
                "hash_after": host.world_hash(world),
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

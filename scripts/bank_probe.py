"""Calls into the running bank server through the real tool runtime (compose service dev-bank).

    bank_probe.py email WORLD KEY EMAIL   change user 123's email with key KEY; prints JSON
    bank_probe.py credit WORLD KEY        unlock, then a $25 rebate credit on checking account 01
    bank_probe.py hash WORLD              the world's hash (host operation)
    bank_probe.py world WORLD             create or reset a world; prints its hash

Used by tests/compose/bank_restart.sh. Every call carries a gate token signed with the local key.
"""

from __future__ import annotations

import json
import os
import sys
import time
from typing import Any

import anyio

from mcp_server.admin import HostClient
from teller.core.types import ToolCall
from teller.gate.token import sign_token
from teller.tools.runtime import CallMeta, McpTransport, ToolRuntime

BANK = os.environ.get("TELLER_BANK_URL", "http://mcp-bank:8080")


def key() -> bytes:
    with open(os.environ["TELLER_GATE_KEY_FILE"], encoding="utf-8") as fh:
        return fh.read().strip().encode("utf-8")


async def call(
    world: str, tool: str, args: dict[str, Any], idem: str | None, customer: str = "123"
) -> dict[str, Any]:
    tc = ToolCall.make("probe", tool, args, customer_id=customer)
    token = sign_token(key(), tool, args, customer, world, time.time())
    meta = CallMeta(idempotency_key=idem, gate_token=token, world_id=world, customer_id=customer)
    async with McpTransport(f"{BANK}/mcp/") as transport:
        res = await ToolRuntime(transport).execute(tc, meta)
    return res.model_dump(mode="json")


def main(argv: list[str]) -> int:
    host = HostClient(BANK, key())
    if argv[:1] == ["email"] and len(argv) == 4:
        _, world, idem, email = argv
        out = anyio.run(
            call, world, "change_user_email", {"user_id": "123", "new_email": email}, idem
        )
        print(json.dumps(out, sort_keys=True))
        return 0 if out["ok"] else 1
    if argv[:1] == ["credit"] and len(argv) == 3:
        _, world, idem = argv
        tool = "apply_checking_account_credit_5829"
        args = {"account_id": "01", "amount": 25, "credit_type": "rebate_credit"}
        unlock = anyio.run(
            call, world, "unlock_discoverable_agent_tool", {"agent_tool_name": tool}, idem + "-u"
        )
        wrapped = {"agent_tool_name": tool, "arguments": json.dumps(args)}
        out = anyio.run(call, world, "call_discoverable_agent_tool", wrapped, idem)
        print(json.dumps(out, sort_keys=True))
        return 0 if out["ok"] and unlock["ok"] else 1
    if argv[:1] == ["hash"] and len(argv) == 2:
        print(host.world_hash(argv[1]))
        return 0
    if argv[:1] == ["world"] and len(argv) == 2:
        print(host.create_world(argv[1]))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

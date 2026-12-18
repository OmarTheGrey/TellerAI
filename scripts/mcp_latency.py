"""The bank server's added latency (WP 1.12; decision 010's evidence), measured without a model.

The same read calls are made two ways: directly, on an in-process world (the benchmark's own tool
code, as the benchmark host runs it), and through the tool runtime over MCP streamable HTTP to the
running `mcp-bank` service (validation, gate token, Postgres-backed world, JSON envelope). The added
latency of each call is the difference between the two; the file reports medians and 95th
percentiles in milliseconds.

    make mcp-latency     (the dev-bank service; writes results/tools/mcp_latency.json)
"""

from __future__ import annotations

import json
import os
import statistics
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "results" / "tools" / "mcp_latency.json"
N = 100
CALLS = [
    ("get_user_information_by_id", {"user_id": "123"}),
    ("get_credit_card_accounts_by_user", {"user_id": "123"}),
    ("get_current_time", {}),
]


def pct(values: list[float], q: float) -> float:
    s = sorted(values)
    k = (len(s) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def summarize(direct_ms: list[float], mcp_ms: list[float]) -> dict[str, Any]:
    added = [m - d for d, m in zip(direct_ms, mcp_ms, strict=True)]

    def stats(v: list[float]) -> dict[str, float]:
        return {"median_ms": round(statistics.median(v), 3), "p95_ms": round(pct(v, 0.95), 3)}

    return {
        "n": len(added),
        "direct": stats(direct_ms),
        "via_mcp": stats(mcp_ms),
        "added": stats(added),
    }


def main() -> int:  # pragma: no cover - needs the running stack
    import anyio

    from mcp_server.admin import HostClient
    from mcp_server.worlds import WorldStore
    from teller.core.types import ToolCall
    from teller.gate.token import sign_token
    from teller.tools.runtime import CallMeta, McpTransport, ToolRuntime

    bank = os.environ.get("TELLER_BANK_URL", "http://mcp-bank:8080")
    with open(os.environ["TELLER_GATE_KEY_FILE"], encoding="utf-8") as fh:
        key = fh.read().strip().encode("utf-8")
    world = "latency"
    HostClient(bank, key).create_world(world)
    local = WorldStore()
    local.create(world)
    direct: list[float] = []
    for i in range(N):
        tool, args = CALLS[i % len(CALLS)]
        t0 = time.perf_counter()
        local.execute(world, tool, args)
        direct.append((time.perf_counter() - t0) * 1000)

    async def via_mcp() -> list[float]:
        out: list[float] = []
        async with McpTransport(f"{bank}/mcp/") as transport:
            rt = ToolRuntime(transport)
            for i in range(N):
                tool, args = CALLS[i % len(CALLS)]
                call = ToolCall.make(f"l{i}", tool, args, "123")
                meta = CallMeta(
                    None, sign_token(key, tool, args, "123", world, time.time()), world, "123"
                )
                t0 = time.perf_counter()
                res = await rt.execute(call, meta)
                out.append((time.perf_counter() - t0) * 1000)
                assert res.ok, res
        return out

    mcp = anyio.run(via_mcp)
    result = {
        **summarize(direct, mcp),
        "calls": [c[0] for c in CALLS],
        "what": "added latency of a read through the bank server (runtime, MCP streamable HTTP, "
        "Postgres-backed world) against the same call on an in-process world",
        "transport": "one MCP session reused for all calls; dev-bank and mcp-bank containers on "
        "the compose back network, same host",
        "measured_at": time.strftime("%Y-%m-%d", time.gmtime()),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(result["added"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())

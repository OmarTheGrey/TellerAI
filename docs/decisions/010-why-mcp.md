# 010: Why MCP for the bank tools?

**Context:** the agent's tools could run in-process (as τ-bench runs them) or behind a server.

**Options:** run the bank tools in-process, as τ-bench does; or put them behind an MCP server the agent reaches over the network.

**Evidence:**
- **Isolation:** the bank server is non-root, has a read-only disk, no added privileges, memory and CPU limits, and no route out. `tests/compose/sandbox.sh` passed: uid 10001, no DNS, no outbound connection, writes refused, no capabilities, 1 GiB and 1 CPU.
- **Signed calls:** it accepts a write only with a gate token the host signed after the gate allowed it. `tests/compose/direct_call.sh` passed: direct calls refused, signed call accepted.
- **Reuse:** the same server answers the web host, the simulator's stack and any MCP client, and offers `search_policy` and `policy://{doc_id}`.
- **Added latency** (`results/tools/mcp_latency.json`, 100 reads on the compose network): median 1.45 ms and p95 1.68 ms more than the same call in-process (1.55 ms against 0.09 ms).

**Decision:** MCP (streamable HTTP, `mcp.server.MCPServer`) for the bank tools in the app. The benchmark host keeps τ-bench's in-process tools, which the benchmark scores.

**What would change it:** added latency that matters against model latency. Today it is about 1.5 ms against seconds per model call.

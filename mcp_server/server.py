"""The bank server: Rho-Bank's tools over MCP streamable HTTP (HANDOFF "Tools and MCP server").

Three surfaces, one process:
- `/mcp`, the agent side: the same tools the benchmark shows an agent (the unlock and wrapper tools
  included, so transcripts match between hosts), plus `search_policy(query, k)` and the resource
  `policy://{doc_id}`. Every call needs a gate token for that call, customer and world.
- `/customer/mcp`, the customer side: the customer's tools, behind a customer session.
- `/host/*`, host-only operations: create, hash and dump a world; set and clear a fault; open a
  customer session. Requests are signed with the host key.

Request metadata (`_meta`) carries `teller/world`, `teller/idempotency_key`, `teller/gate_token` and
`teller/customer_session`; tool arguments stay exactly the benchmark's. Arguments are validated
before execution. A bank error is raised as a `ToolError` whose text is the JSON envelope
`{code, message, retryable, hint}`, never returned as if it were a result. A success answers
`{"result": <the bank's text>}`.
"""

from __future__ import annotations

import json
import logging
import os
import time
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Any, NoReturn

import anyio
import yaml
from mcp.server import MCPServer
from mcp.server.mcpserver.context import Context
from mcp.server.mcpserver.exceptions import ResourceNotFoundError
from mcp.server.mcpserver.exceptions import ToolError as McpToolError
from mcp_types import CallToolResult, TextContent
from mcp_types import Tool as McpTool
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Mount, Route

from mcp_server.faults import FaultBook
from mcp_server.worlds import DEMO, IdempotencyConflict, WorldNotFound, WorldStore
from teller.gate.token import verify_request, verify_session, verify_token
from teller.tools.catalogue import ToolSpec, load_catalogue
from teller.tools.errors import ErrorCode, ToolError, map_bank_error
from teller.tools.schemas import SEARCH_POLICY, SEARCH_POLICY_SCHEMA, inner_call, validate_args

log = logging.getLogger("mcp_server")

META_WORLD = "teller/world"
META_IDEM = "teller/idempotency_key"
META_TOKEN = "teller/gate_token"
META_SESSION = "teller/customer_session"
META_CUSTOMER = "teller/customer"
_LIMITS_FILE = Path(__file__).resolve().parent.parent / "src" / "teller" / "limits.yaml"
_LIMITS = yaml.safe_load(_LIMITS_FILE.read_text(encoding="utf-8"))
SEARCH = _LIMITS["search"]
ROOT = Path(__file__).resolve().parent.parent
SCHEMA_SQL = ROOT / "ops" / "sql" / "001_bank.sql"


def _raise(err: ToolError) -> NoReturn:
    raise McpToolError(err.to_json())


def _meta(context: Context[Any, Any] | None) -> dict[str, Any]:
    if context is None:
        return {}
    try:
        meta = context.request_context.meta
    except ValueError:
        return {}
    if meta is None:
        return {}
    if isinstance(meta, dict):
        return dict(meta)
    dump = getattr(meta, "model_dump", None)
    return dict(dump(by_alias=True)) if dump else {}


@lru_cache(maxsize=1)
def _retriever_name() -> str:
    """The configured retriever (Settings.retriever: TELLER_RETRIEVER, else limits.yaml)."""
    from teller.config import Settings

    return str(Settings().retriever)


def search_policy(
    query: str, k: int = int(SEARCH["default_k"]), retriever: str | None = None
) -> list[dict[str, Any]]:
    """The best-matching documents: ID, title, score and content, the shape it had before M4
    (decision 142). Deterministic: no timing. A query that matches nothing returns []."""
    from teller.knowledge.search import search_policy as search

    return search(query, k, retriever or _retriever_name())


class BankServer(MCPServer[Any]):
    """An MCPServer whose bank tools are dispatched with the raw arguments, so validation sees
    exactly what the caller sent and the bank receives exactly that."""

    def __init__(
        self,
        name: str,
        store: WorldStore,
        tools: dict[str, ToolSpec],
        *,
        side: str,
        faults: FaultBook,
        key: bytes | None,
        require_tokens: bool,
        clock: Callable[[], float] = time.time,
        extra: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(name=name, warn_on_duplicate_resources=False)
        self.store = store
        self.bank_tools = tools
        self.side = side
        self.faults = faults
        self.key = key
        self.require_tokens = require_tokens
        self.clock = clock
        self.extra = extra or {}

    async def list_tools(self) -> list[McpTool]:
        listed = [
            McpTool(name=s.name, description=s.description, input_schema=s.params_schema)
            for s in self.bank_tools.values()
        ]
        for name, schema in self.extra.items():
            fn = schema["function"]
            listed.append(
                McpTool(name=name, description=fn["description"], input_schema=fn["parameters"])
            )
        return listed

    async def call_tool(
        self, name: str, arguments: dict[str, Any], context: Context[Any, Any] | None = None
    ) -> CallToolResult:
        if name not in self.bank_tools and name not in self.extra:
            return await super().call_tool(name, arguments, context)  # type: ignore[return-value]
        meta = _meta(context)
        world = str(meta.get(META_WORLD) or DEMO)
        try:
            validate_args(name, arguments)
        except ToolError as e:
            _raise(e)
        if name == SEARCH_POLICY:
            # `make break TOOL=KB_search` works too: that is the benchmark's name for this search.
            fault = self.faults.match(name, "KB_search")
            garbled = await self._broken(name, fault)
            if garbled is not None:
                return garbled
            if fault is not None and fault[1] == "slow":
                await anyio.sleep(self.faults.slow_s)
            from teller.knowledge.search import search_errors

            try:
                found = await anyio.to_thread.run_sync(
                    lambda: search_policy(
                        arguments["query"], int(arguments.get("k") or SEARCH["default_k"])
                    )
                )
            except search_errors() as e:  # no key, no index, a failed rerank: say so, don't guess
                _raise(ToolError(ErrorCode.UPSTREAM, f"search_policy: {e}", retryable=False))
            return _ok(json.dumps(found, ensure_ascii=False))
        self._authorize(name, arguments, world, meta)
        inner = inner_call(name, arguments)
        fault = self.faults.match(name, *([inner[0]] if inner else []))
        garbled = await self._broken(name, fault)
        if garbled is not None:
            return garbled
        requestor = "user" if self.side == "customer" else "assistant"
        key = meta.get(META_IDEM)
        try:
            out = await anyio.to_thread.run_sync(
                lambda: self.store.execute(
                    world, name, arguments, requestor=requestor, idempotency_key=key
                )
            )
        except WorldNotFound:
            _raise(
                ToolError(ErrorCode.NOT_FOUND, f"world {world!r} does not exist", retryable=False)
            )
        except IdempotencyConflict:
            _raise(ToolError(ErrorCode.CONFLICT, "idempotency key reused for a different call"))
        if fault is not None and fault[1] == "slow":
            await anyio.sleep(self.faults.slow_s)
        err = map_bank_error(out.text)
        if err is None and out.error:
            err = ToolError(ErrorCode.UPSTREAM, out.text, retryable=False)
        if err is not None:
            _raise(err)
        body = {"result": out.text, "replayed": out.replayed}
        return _ok(json.dumps(body, ensure_ascii=False))

    async def _broken(self, name: str, fault: tuple[str, str] | None) -> CallToolResult | None:
        """An injected fault that replaces the call: it raises, or returns a garbled reply."""
        mode = fault[1] if fault is not None else None
        if mode == "timeout":
            await anyio.sleep(self.faults.hang_s)
            _raise(ToolError(ErrorCode.TIMEOUT, f"{name}: the bank did not answer"))
        if mode == "error":
            _raise(ToolError(ErrorCode.UPSTREAM, f"{name}: the bank system failed (injected)"))
        return _ok("<<garbled bank reply>>", raw=True) if mode == "malformed" else None

    def _authorize(self, name: str, args: dict[str, Any], world: str, meta: dict[str, Any]) -> None:
        if self.key is None:
            return
        if self.side == "customer":
            if verify_session(self.key, meta.get(META_SESSION), world) is None:
                _raise(
                    ToolError(
                        ErrorCode.POLICY_BLOCKED,
                        "the customer-side path needs a valid customer session",
                        retryable=False,
                    )
                )
            return
        if not self.require_tokens:
            return
        why = verify_token(
            self.key,
            meta.get(META_TOKEN),
            name,
            args,
            world,
            self.clock(),
            customer_id=meta.get(META_CUSTOMER),
        )
        if why is not None:
            _raise(ToolError(ErrorCode.POLICY_BLOCKED, f"call refused: {why}", retryable=False))


def _ok(text: str, raw: bool = False) -> CallToolResult:
    return CallToolResult(content=[TextContent(type="text", text=text)], is_error=False)


def _agent_tools() -> dict[str, ToolSpec]:
    return {
        n: s
        for n, s in load_catalogue().items()
        if s.side == "agent" and not s.hidden and n != "KB_search"
    }


def _customer_tools() -> dict[str, ToolSpec]:
    return {n: s for n, s in load_catalogue().items() if s.side == "customer" and not s.hidden}


def _add_policy_resource(server: MCPServer[Any]) -> None:
    @server.resource("policy://{doc_id}", name="policy", mime_type="text/plain")
    def policy(doc_id: str) -> str:
        """One policy document by ID (the 698 and any added): its title, then its content."""
        from teller.knowledge.corpus import all_documents

        doc = next((d for d in all_documents() if d.id == doc_id), None)
        if doc is None:
            raise ResourceNotFoundError(f"no policy document {doc_id!r}")
        return f"{doc.title}\n\n{doc.content}"


def build_server(
    store: WorldStore,
    *,
    faults: FaultBook | None = None,
    key: bytes | None = None,
    require_tokens: bool = True,
    clock: Callable[[], float] = time.time,
) -> MCPServer[Any]:
    """The agent-side server: bank tools, `search_policy`, and `policy://{doc_id}`."""
    server = BankServer(
        "rho-bank",
        store,
        _agent_tools(),
        side="agent",
        faults=faults or FaultBook(),
        key=key,
        require_tokens=require_tokens,
        clock=clock,
        extra={SEARCH_POLICY: SEARCH_POLICY_SCHEMA},
    )
    _add_policy_resource(server)
    return server


def build_customer_server(
    store: WorldStore,
    *,
    faults: FaultBook | None = None,
    key: bytes | None = None,
) -> MCPServer[Any]:
    """The customer-side server: the customer's tools, each needing a customer session."""
    return BankServer(
        "rho-bank-customer",
        store,
        _customer_tools(),
        side="customer",
        faults=faults or FaultBook(),
        key=key,
        require_tokens=False,
    )


# ---------------------------------------------------------------------------------------------
# Host-only operations and the ASGI app
# ---------------------------------------------------------------------------------------------


def host_routes(
    store: WorldStore, faults: FaultBook, key: bytes, clock: Callable[[], float] = time.time
) -> list[Route]:
    from teller.gate.token import sign_session

    async def signed(request: Request) -> bytes | None:
        body = await request.body()
        try:
            ts = int(request.headers.get("x-teller-ts", "0"))
        except ValueError:
            return None
        sig = request.headers.get("x-teller-signature", "")
        if not verify_request(key, request.method, request.url.path, body, ts, sig, clock()):
            return None
        return body

    def refused() -> Response:
        return JSONResponse({"error": "host signature missing or invalid"}, status_code=401)

    async def create_world(request: Request) -> Response:
        body = await signed(request)
        if body is None:
            return refused()
        data = json.loads(body or b"{}")
        world_id = str(data["world_id"])
        h = await anyio.to_thread.run_sync(
            lambda: store.create(
                world_id, data.get("seed"), read_log_allowlist=data.get("read_log_allowlist")
            )
        )
        return JSONResponse({"world_id": world_id, "hash": h})

    async def world_hash(request: Request) -> Response:
        if await signed(request) is None:
            return refused()
        world_id = request.path_params["world_id"]
        try:
            h = await anyio.to_thread.run_sync(lambda: store.hash(world_id))
        except WorldNotFound:
            return JSONResponse({"error": "no such world"}, status_code=404)
        return JSONResponse({"world_id": world_id, "hash": h})

    async def world_dump(request: Request) -> Response:
        if await signed(request) is None:
            return refused()
        world_id = request.path_params["world_id"]
        try:
            d = await anyio.to_thread.run_sync(lambda: store.dump(world_id))
        except WorldNotFound:
            return JSONResponse({"error": "no such world"}, status_code=404)
        return JSONResponse(d)

    async def set_fault(request: Request) -> Response:
        body = await signed(request)
        if body is None:
            return refused()
        data = json.loads(body or b"{}")
        try:
            faults.set(str(data["tool"]), str(data["mode"]), data.get("times"))
        except ValueError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return JSONResponse(faults.snapshot())

    async def clear_faults(request: Request) -> Response:
        body = await signed(request)
        if body is None:
            return refused()
        data = json.loads(body or b"{}")
        faults.clear(data.get("tool"))
        return JSONResponse(faults.snapshot())

    async def list_faults(request: Request) -> Response:
        if await signed(request) is None:
            return refused()
        return JSONResponse(faults.snapshot())

    async def open_session(request: Request) -> Response:
        body = await signed(request)
        if body is None:
            return refused()
        data = json.loads(body or b"{}")
        return JSONResponse(
            {"session": sign_session(key, str(data["world_id"]), str(data["user_id"]))}
        )

    return [
        Route("/host/worlds", create_world, methods=["POST"]),
        Route("/host/worlds/{world_id}/hash", world_hash, methods=["GET"]),
        Route("/host/worlds/{world_id}/dump", world_dump, methods=["GET"]),
        Route("/host/faults", set_fault, methods=["POST"]),
        Route("/host/faults/clear", clear_faults, methods=["POST"]),
        Route("/host/faults", list_faults, methods=["GET"]),
        Route("/host/sessions", open_session, methods=["POST"]),
    ]


def read_key(path: str | None = None) -> bytes:
    p = Path(path or os.environ.get("TELLER_GATE_KEY_FILE", "/run/teller-secrets/gate_hmac_key"))
    return p.read_text(encoding="utf-8").strip().encode("utf-8")


def postgres_dsn() -> str:
    pw_file = os.environ.get("POSTGRES_PASSWORD_FILE", "/run/teller-secrets/postgres_password")
    password = Path(pw_file).read_text(encoding="utf-8").strip()
    host = os.environ.get("POSTGRES_HOST", "postgres")
    db = os.environ.get("POSTGRES_DB", "teller")
    user = os.environ.get("POSTGRES_USER", "postgres")
    return f"postgresql://{user}:{password}@{host}:5432/{db}"


def build_app(
    store: WorldStore | None = None,
    *,
    faults: FaultBook | None = None,
    key: bytes | None = None,
) -> Starlette:
    """The whole bank server as one ASGI app (what the `mcp-bank` service runs)."""
    import contextlib

    if store is None:
        from mcp_server.worlds import PostgresBackend

        store = WorldStore(PostgresBackend(postgres_dsn(), SCHEMA_SQL.read_text(encoding="utf-8")))
        try:
            store.get(DEMO)
        except WorldNotFound:
            store.create(DEMO)
    faults = faults or FaultBook()
    key = key if key is not None else read_key()
    agent = build_server(store, faults=faults, key=key)
    customer = build_customer_server(store, faults=faults, key=key)
    agent_app = agent.streamable_http_app(streamable_http_path="/", host="0.0.0.0")
    customer_app = customer.streamable_http_app(streamable_http_path="/", host="0.0.0.0")

    @contextlib.asynccontextmanager
    async def lifespan(app: Starlette) -> Any:
        async with agent.session_manager.run(), customer.session_manager.run():
            yield

    async def healthz(request: Request) -> Response:
        return JSONResponse({"ok": True})

    routes = [
        Route("/healthz", healthz, methods=["GET"]),
        *host_routes(store, faults, key),
        Mount("/customer/mcp", app=customer_app),
        Mount("/mcp", app=agent_app),
    ]
    return Starlette(routes=routes, lifespan=lifespan)


def main() -> None:  # pragma: no cover - the service entry point
    import uvicorn

    logging.basicConfig(level=logging.INFO)
    if _retriever_name() == "bm25":  # nothing at start-up may need a key or the network
        search_policy("warm-up")
    uvicorn.run(build_app(), host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))


if __name__ == "__main__":  # pragma: no cover
    main()

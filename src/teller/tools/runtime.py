"""The tool runtime, host side (contracts section 6; HANDOFF "Tools and MCP server").

`ToolRuntime.execute(call, meta)` validates the arguments, then sends the call through a transport
with a time limit (5 s reads, 10 s writes), retries up to 3 tries with randomized growing waits
when the error is retryable, and keeps a circuit breaker per tool (5 failures within 60 s open it
for 30 s). A write is retried only with an idempotency key, which travels in the request metadata
with the gate token; the tool's arguments stay exactly the benchmark's. A reply that is not the
server's envelope is an UPSTREAM error; a result longer than the cap is truncated and flagged.

In the benchmark host there is no runtime: the benchmark runs the tools.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import random
import time
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Any, Protocol

import yaml
from pydantic import BaseModel

from teller.core.types import ToolCall
from teller.tools.catalogue import load_catalogue
from teller.tools.errors import ErrorCode, ToolError, ToolResult, parse_envelope
from teller.tools.schemas import SEARCH_POLICY, validate_args

LIMITS_FILE = Path(__file__).resolve().parent.parent / "limits.yaml"
UNAVAILABLE = "unavailable"


def _runtime_defaults() -> dict[str, Any]:
    data = yaml.safe_load(LIMITS_FILE.read_text(encoding="utf-8"))
    return dict(data["tool_runtime"])


class RuntimeLimits(BaseModel):
    """The tool runtime's numbers. Defaults come from `src/teller/limits.yaml`."""

    read_timeout_s: float = _runtime_defaults()["read_timeout_s"]
    write_timeout_s: float = _runtime_defaults()["write_timeout_s"]
    max_tries: int = _runtime_defaults()["max_tries"]
    retry_base_s: float = _runtime_defaults()["retry_base_s"]
    retry_max_s: float = _runtime_defaults()["retry_max_s"]
    breaker_failures: int = _runtime_defaults()["breaker_failures"]
    breaker_window_s: float = _runtime_defaults()["breaker_window_s"]
    breaker_open_s: float = _runtime_defaults()["breaker_open_s"]
    max_result_chars: int = _runtime_defaults()["max_result_chars"]


@dataclass(frozen=True)
class CallMeta:
    idempotency_key: str | None
    gate_token: str | None
    world_id: str
    customer_id: str | None
    customer_session: str | None = None

    def as_request_meta(self) -> dict[str, Any]:
        meta: dict[str, Any] = {"teller/world": self.world_id}
        if self.idempotency_key:
            meta["teller/idempotency_key"] = self.idempotency_key
        if self.gate_token:
            meta["teller/gate_token"] = self.gate_token
        if self.customer_id:
            meta["teller/customer"] = self.customer_id
        if self.customer_session:
            meta["teller/customer_session"] = self.customer_session
        return meta


@dataclass(frozen=True)
class RawResult:
    is_error: bool
    text: str


class Transport(Protocol):
    async def call(
        self, tool: str, args: dict[str, Any], meta: dict[str, Any], timeout_s: float
    ) -> RawResult: ...


def idempotency_key(thread_id: str, step_id: str, call_hash: str, occurrence: int) -> str:
    """Deterministic: the same call at the same point of the same conversation gets the same key."""
    raw = f"{thread_id}|{step_id}|{call_hash}|{occurrence}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def _text_of(result: Any) -> str:
    return "".join(
        getattr(block, "text", "") or "" for block in getattr(result, "content", []) or []
    )


class _McpBase:
    """Shared by the HTTP and in-process transports: one MCP client session, reused."""

    def __init__(self, target: Any) -> None:
        self._target = target
        self._client: Any = None

    async def __aenter__(self) -> _McpBase:
        from mcp import Client

        self._client = Client(self._target)
        await self._client.__aenter__()
        return self

    async def __aexit__(
        self, et: type[BaseException] | None, e: BaseException | None, tb: TracebackType | None
    ) -> None:
        if self._client is not None:
            await self._client.__aexit__(et, e, tb)
            self._client = None

    async def call(
        self, tool: str, args: dict[str, Any], meta: dict[str, Any], timeout_s: float
    ) -> RawResult:
        from mcp.shared.exceptions import MCPError
        from mcp_types import REQUEST_TIMEOUT

        assert self._client is not None, "use the transport as an async context manager"
        try:
            # MCP calls have no time limit by default: always pass one.
            result = await self._client.call_tool(
                tool, args, read_timeout_seconds=timeout_s, meta=meta
            )
        except MCPError as e:
            if getattr(getattr(e, "error", None), "code", None) == REQUEST_TIMEOUT:
                raise TimeoutError(str(e)) from e
            raise ConnectionError(f"bank server protocol error: {e}") from e
        return RawResult(is_error=bool(result.is_error), text=_text_of(result))


class McpTransport(_McpBase):
    """Streamable HTTP to the bank server, e.g. `http://mcp-bank:8080/mcp/`."""

    def __init__(self, url: str) -> None:
        super().__init__(url)


class InProcessTransport(_McpBase):
    """The same MCP client talking to a server object in this process (tests, latency baseline)."""


class _Breaker:
    def __init__(self) -> None:
        self.failures: deque[float] = deque()
        self.open_until = 0.0


class ToolRuntime:
    def __init__(
        self,
        transport: Transport,
        limits: RuntimeLimits | None = None,
        *,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
        wait_for: Callable[[Awaitable[Any], float], Awaitable[Any]] | None = None,
        seed: int = 0,
    ) -> None:
        self.transport = transport
        self.limits = limits or RuntimeLimits()
        self.sleep = sleep
        self.clock = clock
        self.wait_for = wait_for or asyncio.wait_for
        self.rng = random.Random(seed)
        self.breakers: dict[str, _Breaker] = {}
        self.catalogue = load_catalogue()

    # -- policy ---------------------------------------------------------------------------------

    def backoff(self, attempt: int) -> float:
        """Randomized, growing: base * 2^(n-1), times 0.75 to 1.25, capped."""
        wait = self.limits.retry_base_s * (2 ** (attempt - 1)) * self.rng.uniform(0.75, 1.25)
        return float(min(wait, self.limits.retry_max_s))

    def _kind(self, call: ToolCall) -> tuple[bool, bool]:
        """(slow limit: the acting tool writes, needs a key: any part of the call changes state)."""
        if call.tool == SEARCH_POLICY:
            return False, False
        outer = self.catalogue[call.tool]
        acting = self.catalogue.get(call.subject, outer)
        return acting.is_write, outer.is_write or acting.is_write

    def _breaker(self, tool: str) -> _Breaker:
        return self.breakers.setdefault(tool, _Breaker())

    def _is_open(self, tool: str) -> bool:
        return self.clock() < self._breaker(tool).open_until

    def _failed(self, tool: str) -> None:
        b, now = self._breaker(tool), self.clock()
        b.failures.append(now)
        while b.failures and now - b.failures[0] > self.limits.breaker_window_s:
            b.failures.popleft()
        if len(b.failures) >= self.limits.breaker_failures:
            b.open_until = now + self.limits.breaker_open_s
            b.failures.clear()

    def _succeeded(self, tool: str) -> None:
        self._breaker(tool).failures.clear()

    # -- results ----------------------------------------------------------------------------------

    def _cap(self, text: str) -> tuple[str, bool]:
        n = self.limits.max_result_chars
        if len(text) <= n:
            return text, False
        return text[:n] + f" …[truncated {len(text) - n} characters]", True

    def _parse(self, call: ToolCall, raw: RawResult) -> tuple[Any, bool, bool] | ToolError:
        if raw.is_error:
            text = raw.text
            start = text.find("{")
            err = parse_envelope(text[start:]) if start >= 0 else None
            if err is None:
                capped, _ = self._cap(text)
                return ToolError(
                    ErrorCode.UPSTREAM, f"malformed error from the bank: {capped}", retryable=False
                )
            err.message, _ = self._cap(err.message)
            return err
        try:
            body = json.loads(raw.text)
        except (json.JSONDecodeError, TypeError):
            return ToolError(ErrorCode.UPSTREAM, "malformed reply from the bank", retryable=False)
        if call.tool == SEARCH_POLICY and isinstance(body, list):
            text, cut = self._cap(json.dumps(body, ensure_ascii=False))
            return (body if not cut else text), cut, False
        if not isinstance(body, dict) or not isinstance(body.get("result"), str):
            return ToolError(ErrorCode.UPSTREAM, "malformed reply from the bank", retryable=False)
        data, cut = self._cap(body["result"])
        return data, cut, bool(body.get("replayed", False))

    # -- the call -------------------------------------------------------------------------------

    async def execute(self, call: ToolCall, meta: CallMeta) -> ToolResult:
        spec = self.catalogue.get(call.tool)
        version = spec.version if spec is not None else ""
        try:
            validate_args(call.tool, call.args)
        except ToolError as e:
            return ToolResult.failure(e, call.tool, version, attempt=0)
        slow, needs_key = self._kind(call)
        timeout = self.limits.write_timeout_s if slow else self.limits.read_timeout_s
        may_retry = not needs_key or bool(meta.idempotency_key)
        subject = call.subject
        request_meta = meta.as_request_meta()
        last: ToolError | None = None
        for attempt in range(1, self.limits.max_tries + 1):
            if self._is_open(subject):
                err = ToolError(
                    ErrorCode.UPSTREAM,
                    f"{subject} is {UNAVAILABLE} for now: too many recent failures",
                    retryable=False,
                    hint="Tell the customer this action is unavailable right now; do not retry it.",
                )
                return ToolResult.failure(err, call.tool, version, attempt=max(attempt - 1, 0))
            try:
                raw = await self.wait_for(
                    self.transport.call(call.tool, call.args, request_meta, timeout), timeout
                )
                parsed = self._parse(call, raw)
            except TimeoutError:
                parsed = ToolError(
                    ErrorCode.TIMEOUT, f"{subject} did not answer within {timeout:g} s"
                )
            except (ConnectionError, OSError) as e:
                parsed = ToolError(ErrorCode.UPSTREAM, f"could not reach the bank server: {e}")
            if not isinstance(parsed, ToolError):
                self._succeeded(subject)
                data, truncated, replayed = parsed
                return ToolResult(
                    ok=True,
                    data=data,
                    tool=call.tool,
                    tool_version=version,
                    attempt=attempt,
                    truncated=truncated,
                    replayed=replayed,
                )
            last = parsed
            if parsed.code in (ErrorCode.TIMEOUT, ErrorCode.UPSTREAM):
                self._failed(subject)
            if not parsed.retryable or not may_retry or attempt == self.limits.max_tries:
                return ToolResult.failure(parsed, call.tool, version, attempt=attempt)
            await self.sleep(self.backoff(attempt))
        assert last is not None
        return ToolResult.failure(last, call.tool, version, attempt=self.limits.max_tries)


class PerCallMcpTransport:
    """Opens a fresh streamable-HTTP session for each call: no connection outlives a request, so
    the transport can be shared across threads and event loops (the web host)."""

    def __init__(self, url: str) -> None:
        self.url = url

    async def call(
        self, tool: str, args: dict[str, Any], meta: dict[str, Any], timeout_s: float
    ) -> RawResult:
        async with McpTransport(self.url) as t:
            return await t.call(tool, args, meta, timeout_s)

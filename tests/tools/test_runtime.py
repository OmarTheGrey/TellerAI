"""The tool runtime (contracts section 6), one injected fault per property. Waits and the clock are
injected, so no test sleeps for real except the in-process applied-once case (a fraction of a
second)."""

from __future__ import annotations

import json
from collections.abc import Awaitable
from typing import Any

import anyio
import pytest

from mcp_server.faults import FaultBook
from mcp_server.server import build_server
from mcp_server.worlds import WorldStore
from teller.core.types import ToolCall
from teller.tools.errors import ErrorCode, ToolError
from teller.tools.runtime import (
    CallMeta,
    InProcessTransport,
    RawResult,
    RuntimeLimits,
    ToolRuntime,
    idempotency_key,
)

READ = ToolCall.make("c1", "get_user_information_by_id", {"user_id": "123"}, customer_id="123")
WRITE = ToolCall.make(
    "c2", "change_user_email", {"user_id": "123", "new_email": "n@example.com"}, customer_id="123"
)
META = CallMeta(idempotency_key="key-1", gate_token=None, world_id="w", customer_id="123")
OK = RawResult(is_error=False, text=json.dumps({"result": "fine"}))


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


class Fake:
    """A transport that plays a script of outcomes: a RawResult, an exception, or 'hang'."""

    def __init__(self, *outcomes: Any) -> None:
        self.outcomes = list(outcomes)
        self.calls: list[dict[str, Any]] = []

    async def call(
        self, tool: str, args: dict[str, Any], meta: dict[str, Any], timeout_s: float
    ) -> RawResult:
        self.calls.append({"tool": tool, "args": args, "meta": meta, "timeout_s": timeout_s})
        out = self.outcomes.pop(0) if len(self.outcomes) > 1 else self.outcomes[0]
        if out == "hang":
            await anyio.sleep_forever()
        if isinstance(out, BaseException):
            raise out
        assert isinstance(out, RawResult)
        return out


def _err(code: ErrorCode, retryable: bool | None = None) -> RawResult:
    return RawResult(is_error=True, text=ToolError(code, "bank says no", retryable).to_json())


def _runtime(
    transport: Any, clock: Clock | None = None, **limits: Any
) -> tuple[ToolRuntime, list[float], list[float]]:
    slept: list[float] = []
    deadlines: list[float] = []

    async def sleep(s: float) -> None:
        slept.append(s)
        if clock is not None:
            clock.t += s

    async def wait_for(aw: Awaitable[Any], timeout: float) -> Any:
        deadlines.append(timeout)
        with anyio.fail_after(0.05 if timeout >= 1 else timeout):  # a hang ends at once
            return await aw

    rt = ToolRuntime(
        transport,
        RuntimeLimits(**limits),
        sleep=sleep,
        clock=clock or Clock(),
        wait_for=wait_for,
        seed=7,
    )
    return rt, slept, deadlines


def run(aw: Any) -> Any:
    return anyio.run(lambda: aw)


def test_read_times_out_at_5s() -> None:
    fake = Fake("hang")
    rt, _, deadlines = _runtime(fake, max_tries=1)
    res = run(rt.execute(READ, META))
    assert not res.ok and res.error.code is ErrorCode.TIMEOUT and res.error.retryable
    assert deadlines == [5.0] and fake.calls[0]["timeout_s"] == 5.0


def test_write_times_out_at_10s() -> None:
    fake = Fake("hang")
    rt, _, deadlines = _runtime(fake, max_tries=1)
    res = run(rt.execute(WRITE, META))
    assert res.error is not None and res.error.code is ErrorCode.TIMEOUT
    assert deadlines == [10.0] and fake.calls[0]["timeout_s"] == 10.0


def test_retries_only_when_retryable() -> None:
    fake = Fake(_err(ErrorCode.NOT_FOUND), OK)
    rt, slept, _ = _runtime(fake)
    res = run(rt.execute(READ, META))
    assert (
        res.error is not None
        and res.error.code is ErrorCode.NOT_FOUND
        and len(fake.calls) == 1
        and slept == []
    )
    fake = Fake(_err(ErrorCode.UPSTREAM), OK)
    rt, slept, _ = _runtime(fake)
    res = run(rt.execute(READ, META))
    assert res.ok and res.data == "fine" and res.attempt == 2 and len(slept) == 1
    no_key = CallMeta(idempotency_key=None, gate_token=None, world_id="w", customer_id="123")
    fake = Fake(_err(ErrorCode.UPSTREAM), OK)
    rt, _, _ = _runtime(fake)
    res = run(rt.execute(WRITE, no_key))
    assert not res.ok and len(fake.calls) == 1, "never retry a write without an idempotency key"


def test_at_most_three_tries() -> None:
    fake = Fake(_err(ErrorCode.UPSTREAM))
    rt, slept, _ = _runtime(fake)
    res = run(rt.execute(READ, META))
    assert not res.ok and res.attempt == 3 and len(fake.calls) == 3
    assert len(slept) == 2 and slept[1] > slept[0], slept
    assert all(c["meta"]["teller/idempotency_key"] == "key-1" for c in fake.calls)


def test_waits_grow_and_are_randomized() -> None:
    rt, _, _ = _runtime(Fake(OK))
    waits = [rt.backoff(n) for n in (1, 2, 3)]
    assert waits[0] < waits[1] < waits[2] <= 2.0
    other, _, _ = _runtime(Fake(OK))
    other.rng.seed(99)
    assert [other.backoff(n) for n in (1, 2, 3)] != waits


def test_timed_out_write_applied_once() -> None:
    """The server applies the write, then answers after the client's limit. The retry carries the
    same idempotency key, gets the first result back, and the world changes once."""
    store = WorldStore()
    h0 = store.create("w")
    faults = FaultBook(slow_s=0.4)
    faults.set("change_user_email", "slow", times=1)
    server = build_server(store, faults=faults, key=None)

    async def go() -> Any:
        async with InProcessTransport(server) as transport:
            rt = ToolRuntime(
                transport, RuntimeLimits(write_timeout_s=0.15, retry_base_s=0.01), seed=1
            )
            return await rt.execute(WRITE, META)

    res = anyio.run(go)
    assert res.ok and res.attempt == 2, res
    assert "Email updated successfully" in res.data
    h1 = store.hash("w")
    assert h1 != h0
    again = store.execute("w", "change_user_email", WRITE.args, idempotency_key="key-1")
    assert again.replayed and store.hash("w") == h1, "applied once"


@pytest.mark.parametrize("name", ["search_policy", "KB_search"])
@pytest.mark.parametrize(
    ("mode", "code"), [("timeout", ErrorCode.TIMEOUT), ("error", ErrorCode.UPSTREAM)]
)
def test_the_policy_search_can_be_broken_by_either_name(
    name: str, mode: str, code: ErrorCode
) -> None:
    """`make break TOOL=KB_search` is what the tool list suggests; the app calls search_policy."""
    faults = FaultBook(hang_s=0.01)
    faults.set(name, mode)
    server = build_server(WorldStore(), faults=faults, key=None)
    search = ToolCall.make("c3", "search_policy", {"query": "wire fee"}, customer_id=None)

    async def go() -> Any:
        async with InProcessTransport(server) as transport:
            rt = ToolRuntime(transport, RuntimeLimits(retry_base_s=0.01), seed=1)
            return await rt.execute(search, META)

    res = anyio.run(go)
    assert not res.ok and res.error is not None and res.error.code == code
    assert faults.snapshot()[name]["hits"] == res.attempt, "every try met the fault"


def test_breaker_opens_after_five_failures() -> None:
    clock = Clock()
    fake = Fake(_err(ErrorCode.UPSTREAM))
    rt, _, _ = _runtime(fake, clock, max_tries=1)
    for _ in range(5):
        clock.t += 5
        assert not run(rt.execute(READ, META)).ok
    calls = len(fake.calls)
    res = run(rt.execute(READ, META))
    assert len(fake.calls) == calls, "an open breaker sends nothing"
    assert (
        res.error is not None and res.error.code is ErrorCode.UPSTREAM and not res.error.retryable
    )
    assert "unavailable" in res.error.message
    other = ToolCall.make("c3", "get_current_time", {}, customer_id=None)
    fake.outcomes = [OK]
    assert run(rt.execute(other, META)).ok, "the breaker is per tool"


def test_breaker_counts_only_failures_within_a_minute() -> None:
    clock = Clock()
    fake = Fake(_err(ErrorCode.UPSTREAM))
    rt, _, _ = _runtime(fake, clock, max_tries=1)
    for _ in range(5):
        clock.t += 20  # five failures spread over 100 s
        run(rt.execute(READ, META))
    n = len(fake.calls)
    run(rt.execute(READ, META))
    assert len(fake.calls) == n + 1, "still closed"


def test_breaker_closes_after_30s() -> None:
    clock = Clock()
    fake = Fake(_err(ErrorCode.UPSTREAM))
    rt, _, _ = _runtime(fake, clock, max_tries=1)
    for _ in range(5):
        run(rt.execute(READ, META))
    clock.t += 29
    n = len(fake.calls)
    run(rt.execute(READ, META))
    assert len(fake.calls) == n
    clock.t += 2
    fake.outcomes = [OK]
    assert run(rt.execute(READ, META)).ok and len(fake.calls) == n + 1


def test_malformed_result_is_upstream_error() -> None:
    for text, is_error in (
        ("<<garbled>>", False),
        ('{"no_result": 1}', False),
        ("not an envelope", True),
    ):
        rt, _, _ = _runtime(Fake(RawResult(is_error=is_error, text=text)))
        res = run(rt.execute(READ, META))
        assert res.error is not None and res.error.code is ErrorCode.UPSTREAM, text


def test_oversized_result_is_truncated_with_flag() -> None:
    big = RawResult(is_error=False, text=json.dumps({"result": "x" * 50_000}))
    rt, _, _ = _runtime(Fake(big), max_result_chars=1000)
    res = run(rt.execute(READ, META))
    assert res.ok and res.truncated and len(res.data) <= 1100
    small, _, _ = _runtime(Fake(OK))
    assert not run(small.execute(READ, META)).truncated


def test_invalid_arguments_never_sent() -> None:
    fake = Fake(OK)
    rt, _, _ = _runtime(fake)
    bad = ToolCall.make("c9", "change_user_email", {"user_id": "123"}, customer_id="123")
    res = run(rt.execute(bad, META))
    assert res.error is not None and res.error.code is ErrorCode.INVALID_ARGS and fake.calls == []


def test_transport_failures_are_retryable_upstream() -> None:
    fake = Fake(ConnectionError("refused"), OK)
    rt, _, _ = _runtime(fake)
    assert run(rt.execute(READ, META)).ok


def test_idempotency_key_is_deterministic() -> None:
    a = idempotency_key("t1", "s1", "h", 0)
    assert a == idempotency_key("t1", "s1", "h", 0)
    assert a != idempotency_key("t1", "s1", "h", 1) and a != idempotency_key("t2", "s1", "h", 0)


@pytest.mark.parametrize("tool", ["call_discoverable_agent_tool"])
def test_wrapper_uses_inner_tool_for_timeout_and_breaker(tool: str) -> None:
    fake = Fake("hang")
    rt, _, deadlines = _runtime(fake, max_tries=1)
    read = ToolCall.make(
        "c",
        tool,
        {
            "agent_tool_name": "get_bank_account_transactions_9173",
            "arguments": '{"account_id": "01"}',
        },
        customer_id="123",
    )
    run(rt.execute(read, META))
    assert deadlines == [5.0]

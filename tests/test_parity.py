"""Parity (contracts section 6): the same call sequences sent to the benchmark's environment and to
the bank server give the same results and the same final database hash.

The server is reached in-process through the MCP client (`mcp.Client(server)`), with a memory world
store; the benchmark side is a fresh `get_environment(retrieval_variant="bm25")`.
"""

from __future__ import annotations

import json
import os
from collections.abc import Awaitable, Callable
from typing import Any

import anyio
import pytest
from mcp import Client

from mcp_server.server import build_customer_server, build_server
from mcp_server.worlds import WorldStore
from teller.gate.token import sign_session, sign_token
from teller.tools.errors import ErrorCode, ToolError

KEY = b"parity-test-key-not-a-secret-000"
NOW = 1_000_000.0
WORLD = "parity"
USER = "123"  # Mia Smith in the benchmark's base data
for _k in ("OPENAI_API_KEY", "OPENROUTER_API_KEY"):
    os.environ.pop(_k, None)


def _fresh_env() -> Any:
    from tau2.domains.banking_knowledge.environment import get_environment

    return get_environment(retrieval_variant="bm25")


def _bench(
    env: Any, name: str, args: dict[str, Any], requestor: str = "assistant"
) -> tuple[str, bool]:
    from tau2.data_model.message import ToolCall

    msg = env.get_response(ToolCall(id="p", name=name, arguments=args, requestor=requestor))
    return str(msg.content), bool(msg.error)


class Bank:
    """One server, one world, a client per run."""

    def __init__(self) -> None:
        self.store = WorldStore()
        self.store.create(WORLD)
        self.server = build_server(self.store, key=KEY, clock=lambda: NOW)
        self.customer = build_customer_server(self.store, key=KEY)

    def meta(self, name: str, args: dict[str, Any], **extra: Any) -> dict[str, Any]:
        token = sign_token(KEY, name, args, USER, WORLD, NOW)
        return {"teller/world": WORLD, "teller/gate_token": token, "teller/customer": USER, **extra}

    def run(self, fn: Callable[[Client], Awaitable[Any]], server: Any = None) -> Any:
        async def main() -> Any:
            async with Client(server or self.server) as client:
                return await fn(client)

        return anyio.run(main)

    def call(self, name: str, args: dict[str, Any], meta: dict[str, Any] | None = None) -> Any:
        async def go(c: Client) -> Any:
            return await c.call_tool(
                name, args, meta=meta if meta is not None else self.meta(name, args)
            )

        return self.run(go)


def _text(result: Any) -> str:
    return "".join(getattr(b, "text", "") for b in result.content)


def _value(result: Any) -> tuple[str, bool]:
    """(the bank's text, whether it was an error) from a server result."""
    text = _text(result)
    if result.is_error:
        return ToolError.from_json(text).message, True
    return json.loads(text)["result"], False


def _same(bank: Bank, env: Any, name: str, args: dict[str, Any]) -> tuple[str, bool]:
    want = _bench(env, name, args)
    got = _value(bank.call(name, args))
    assert got[0] == want[0], f"{name}: server {got[0]!r} != benchmark {want[0]!r}"
    return got


def test_parity_reads() -> None:
    bank, env = Bank(), _fresh_env()
    for name, args in [
        ("get_current_time", {}),
        ("get_user_information_by_id", {"user_id": USER}),
        ("get_user_information_by_name", {"customer_name": "Mia Smith"}),
        ("get_user_information_by_email", {"email": "mia.smith8574@gmail.com"}),
        ("get_user_information_by_id", {"user_id": "nobody-here"}),
        ("get_credit_card_accounts_by_user", {"user_id": USER}),
        ("get_credit_card_transactions_by_user", {"user_id": USER}),
        ("get_referrals_by_user", {"user_id": USER}),
        ("list_discoverable_agent_tools", {}),
    ]:
        _same(bank, env, name, args)
    assert bank.store.hash(WORLD) == env.get_db_hash()


def test_parity_writes_and_final_hash() -> None:
    bank, env = Bank(), _fresh_env()
    _same(bank, env, "change_user_email", {"user_id": USER, "new_email": "mia.new@example.com"})
    record = {
        "name": "Mia Smith",
        "user_id": USER,
        "address": "742 Maple Street, Austin, TX 78701",
        "email": "mia.new@example.com",
        "phone_number": "512-555-0147",
        "date_of_birth": "03/15/1992",
        "time_verified": "2025-11-14 03:40:00 EST",
    }
    _same(bank, env, "log_verification", record)
    _same(bank, env, "transfer_to_human_agents", {"summary": "asked twice", "reason": "other"})
    gave = {
        "discoverable_tool_name": "submit_cash_back_dispute_0589",
        "arguments": json.dumps({"user_id": USER}),
    }
    _same(bank, env, "give_discoverable_user_tool", gave)
    assert bank.store.hash(WORLD) == env.get_db_hash()


def test_parity_unlock_then_call() -> None:
    bank, env = Bank(), _fresh_env()
    tool = "get_bank_account_transactions_9173"
    wrapped = {"agent_tool_name": tool, "arguments": json.dumps({"account_id": "01"})}
    locked, err = _same(bank, env, "call_discoverable_agent_tool", wrapped)
    assert err and "has not been unlocked" in locked
    _same(bank, env, "unlock_discoverable_agent_tool", {"agent_tool_name": tool})
    _same(bank, env, "call_discoverable_agent_tool", wrapped)
    write = "apply_checking_account_credit_5829"
    _same(bank, env, "unlock_discoverable_agent_tool", {"agent_tool_name": write})
    credit = {
        "agent_tool_name": write,
        "arguments": json.dumps({"account_id": "01", "amount": 25, "credit_type": "rebate_credit"}),
    }
    _same(bank, env, "call_discoverable_agent_tool", credit)
    assert bank.store.hash(WORLD) == env.get_db_hash()


def test_parity_failed_call() -> None:
    bank, env = Bank(), _fresh_env()
    tool = "apply_checking_account_credit_5829"
    before = bank.store.hash(WORLD)
    _same(bank, env, "unlock_discoverable_agent_tool", {"agent_tool_name": tool})
    bad = {
        "agent_tool_name": tool,
        "arguments": json.dumps(
            {"account_id": "no-such-account", "amount": 5, "credit_type": "rebate_credit"}
        ),
    }
    text, err = _same(bank, env, "call_discoverable_agent_tool", bad)
    assert err and "not found" in text
    result = bank.call("call_discoverable_agent_tool", bad)
    assert ToolError.from_json(_text(result)).code is ErrorCode.NOT_FOUND
    after = bank.store.hash(WORLD)
    assert after != before, "a failed hidden call still marks the graded database"
    assert bank.store.hash(WORLD) == env.get_db_hash()


def test_error_raised_not_returned_as_text() -> None:
    bank = Bank()
    result = bank.call("change_user_email", {"user_id": "nobody", "new_email": "x@example.com"})
    assert result.is_error
    err = ToolError.from_json(_text(result))
    assert (
        err.code is ErrorCode.NOT_FOUND and err.message == "Error: User with ID 'nobody' not found."
    )
    assert err.retryable is False and err.hint
    invalid = bank.call("change_user_email", {"user_id": "u", "new_email": "x@example.com", "x": 1})
    assert invalid.is_error and ToolError.from_json(_text(invalid)).code is ErrorCode.INVALID_ARGS


def test_customer_side_path_needs_session() -> None:
    bank = Bank()
    args = {
        "user_id": USER,
        "merchant_name": "Cafe",
        "amount": 4.5,
        "category": "dining",
        "credit_card_type": "Silver Rewards Card",
    }

    async def call(c: Client, meta: dict[str, Any]) -> Any:
        return await c.call_tool("submit_transaction", args, meta=meta)

    refused = bank.run(lambda c: call(c, {"teller/world": WORLD}), bank.customer)
    assert refused.is_error and ToolError.from_json(_text(refused)).code is ErrorCode.POLICY_BLOCKED
    session = sign_session(KEY, WORLD, USER)
    allowed = bank.run(
        lambda c: call(c, {"teller/world": WORLD, "teller/customer_session": session}),
        bank.customer,
    )
    env = _fresh_env()
    want, _ = _bench(env, "submit_transaction", args, requestor="user")
    got, _ = _value(allowed)
    assert got == want
    assert bank.store.hash(WORLD) == env.get_db_hash()


def test_call_without_a_valid_token_is_refused() -> None:
    bank = Bank()
    args = {"user_id": USER}
    for meta in (
        {"teller/world": WORLD},
        {
            "teller/world": WORLD,
            "teller/gate_token": sign_token(
                KEY, "get_user_information_by_id", {"user_id": "x"}, USER, WORLD, NOW
            ),
        },
        {
            "teller/world": WORLD,
            "teller/gate_token": sign_token(
                KEY, "get_user_information_by_id", args, USER, WORLD, NOW - 120
            ),
        },
        {
            "teller/world": WORLD,
            "teller/gate_token": sign_token(
                b"wrong-key", "get_user_information_by_id", args, USER, WORLD, NOW
            ),
        },
    ):
        r = bank.call("get_user_information_by_id", args, meta)
        assert r.is_error and ToolError.from_json(_text(r)).code is ErrorCode.POLICY_BLOCKED


def test_search_policy_and_resource() -> None:
    bank = Bank()
    r = bank.call("search_policy", {"query": "lost debit card", "k": 3}, {"teller/world": WORLD})
    found = json.loads(_text(r))
    assert len(found) == 3 and all({"id", "title", "content"} <= set(d) for d in found)
    again = json.loads(_text(bank.call("search_policy", {"query": "lost debit card", "k": 3}, {})))
    assert again == found, "search_policy is deterministic"

    async def read(c: Client) -> Any:
        return await c.read_resource(f"policy://{found[0]['id']}")

    res = bank.run(read)
    assert found[0]["title"] in res.contents[0].text


@pytest.mark.parametrize("bad", [{"query": 5}, {"query": "x", "k": 50}])
def test_search_policy_validates(bad: dict[str, Any]) -> None:
    r = Bank().call("search_policy", bad, {})
    assert r.is_error and ToolError.from_json(_text(r)).code is ErrorCode.INVALID_ARGS


def test_token_is_bound_to_its_customer() -> None:
    """M1 review I5: a token minted for one customer can't be used under another's session."""
    bank = Bank()
    args = {"user_id": USER}
    token = sign_token(KEY, "get_user_information_by_id", args, USER, WORLD, NOW)
    for customer in ("someone-else", None):
        meta = {"teller/world": WORLD, "teller/gate_token": token}
        if customer:
            meta["teller/customer"] = customer
        r = bank.call("get_user_information_by_id", args, meta)
        assert r.is_error and "different customer" in ToolError.from_json(_text(r)).message
    ok = bank.call("get_user_information_by_id", args, {**meta, "teller/customer": USER})
    assert not ok.is_error


def test_a_replayed_write_says_so() -> None:
    """M1 review I3: a write answered from its idempotency record is marked as a replay."""
    bank = Bank()
    args = {"user_id": USER, "new_email": "replay@example.com"}
    meta = {**bank.meta("change_user_email", args), "teller/idempotency_key": "k-replay"}
    first = json.loads(_text(bank.call("change_user_email", args, meta)))
    again = json.loads(_text(bank.call("change_user_email", args, meta)))
    assert first["replayed"] is False and again["replayed"] is True
    assert again["result"] == first["result"]


def test_token_lifetime_comes_from_config() -> None:
    import yaml

    from teller.config import LIMITS_FILE
    from teller.gate import token

    limits = yaml.safe_load(LIMITS_FILE.read_text(encoding="utf-8"))
    assert token.TOKEN_TTL_S == limits["tool_runtime"]["gate_token_ttl_s"]

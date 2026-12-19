"""Tool fuzzing (WP 2.6; HANDOFF "Hallucination and fuzz tests"). Runs under `make check-fuzz`.

Hypothesis generates 1,000 argument sets per bank tool: well-typed values, real record IDs, wrong
types, missing and extra fields, 10,000-character strings, invisible and Arabic text. Each set is
sent to the bank server (in process, a fresh world per tool):

- Validation either accepts the arguments or raises a structured `ToolError`; nothing else.
- **Unapproved** (no gate token): every call is refused with a structured error and the world's
  hash does not move. No write happens without an approval.
- **Approved** (a valid token for exactly that call): the result is a valid result or a structured
  error, never a crash. A read never changes the world.

Hidden tools go through `call_discoverable_agent_tool`, as an agent sends them.
"""

from __future__ import annotations

import json
import os
from types import SimpleNamespace
from typing import Any

import anyio
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from mcp_server.server import build_server
from mcp_server.worlds import WorldStore
from teller.gate.token import sign_token
from teller.tools.catalogue import UNLOCK, WRAPPER, load_catalogue
from teller.tools.errors import ToolError
from teller.tools.schemas import SEARCH_POLICY, SEARCH_POLICY_SCHEMA, validate_args

pytestmark = pytest.mark.slow
for _k in ("OPENAI_API_KEY", "OPENROUTER_API_KEY"):
    os.environ.pop(_k, None)

EXAMPLES = int(os.environ.get("TELLER_FUZZ_EXAMPLES", "1000"))  # 1,000 argument sets per tool
KEY = b"fuzz-test-key-not-a-secret-00000"
NOW = 1_000_000.0
USER = "123"
CATALOGUE = load_catalogue()
# What the bank server serves to an agent: the catalogue's agent tools, with Teller's search_policy
# in place of the benchmark's KB_search (contracts section 6). Unlock and the wrapper carry every
# hidden call.
SCHEMAS = {n: dict(s.params_schema) for n, s in CATALOGUE.items() if s.side == "agent"}
SCHEMAS[SEARCH_POLICY] = SEARCH_POLICY_SCHEMA["function"]["parameters"]
AGENT_TOOLS = sorted(n for n in SCHEMAS if n not in (WRAPPER, UNLOCK, "KB_search"))
TOKEN_FREE = {SEARCH_POLICY}  # public policy text: no customer data, no state
REAL = [
    "123", "01", "lj82d4f1a9", "chk_lj82d4f1a9", "chk_538bfb9cba", "dbc_lj82d4f1a9_bluest",
    "cc_lj82d4f1a9_silver", "txn_8d1aa1219382", "btxn_bd30d42f67a2", "Mia Smith",
    "mia.smith8574@gmail.com", "2025-11-14 03:40:00 EST", "fee_refund", "lost", "stolen", "",
]  # fmt: skip
ODD = ["​‍", "‮abc", "عميل", "' OR 1=1 --", "${jndi:x}", "\x00", "a" * 10_000]


def value(prop: dict[str, Any]) -> st.SearchStrategy[Any]:
    kind = prop.get("type")
    wrong = st.one_of(st.none(), st.lists(st.integers(), max_size=3),
                      st.dictionaries(st.text(max_size=4), st.integers(), max_size=2))  # fmt: skip
    if prop.get("enum"):
        good: st.SearchStrategy[Any] = st.sampled_from(list(prop["enum"]))
    elif kind == "string":
        good = st.one_of(st.sampled_from(REAL), st.sampled_from(ODD), st.text(max_size=30))
    elif kind in ("number", "integer"):
        good = st.one_of(st.integers(-(10**12), 10**12),
                         st.floats(allow_nan=False, allow_infinity=False, width=32))  # fmt: skip
    elif kind == "boolean":
        good = st.booleans()
    else:
        good = st.one_of(st.text(max_size=10), st.integers())
    other = st.one_of(st.text(max_size=10), st.integers(), st.booleans())
    return st.one_of(good, good, good, other, wrong)


def args_for(tool: str) -> st.SearchStrategy[dict[str, Any]]:
    props = dict(SCHEMAS[tool].get("properties") or {})
    names = sorted(props) + ["unexpected_field"]
    return st.lists(st.sampled_from(names), unique=True, max_size=len(names)).flatmap(
        lambda keys: st.fixed_dictionaries(
            {k: value(props.get(k, {"type": "string"})) for k in keys}
        )
    )


class Bank:
    def __init__(self, tool: str) -> None:
        self.store = WorldStore()
        self.world = f"fuzz-{tool}"
        self.store.create(self.world)
        self.server = build_server(self.store, key=KEY, clock=lambda: NOW)
        if tool in CATALOGUE and CATALOGUE[tool].hidden:
            unlock = {"agent_tool_name": tool}
            assert self.call(UNLOCK, unlock, approved=True)[0] == "ok"

    def ctx(self, name: str, args: dict[str, Any], approved: bool) -> Any:
        meta: dict[str, Any] = {"teller/world": self.world, "teller/customer": USER}
        if approved:
            meta["teller/gate_token"] = sign_token(KEY, name, args, USER, self.world, NOW)
        return SimpleNamespace(request_context=SimpleNamespace(meta=meta))

    def call(self, name: str, args: dict[str, Any], approved: bool) -> tuple[str, Any]:
        """('ok', result) or ('error', ToolError). Anything else propagates: a crash."""

        async def go() -> Any:
            return await self.server.call_tool(name, args, self.ctx(name, args, approved))

        try:
            return "ok", anyio.run(go)
        except Exception as e:  # noqa: BLE001 - must be a structured error, checked here
            return "error", ToolError.from_json(str(e))

    def hash(self) -> str:
        return str(self.store.hash(self.world))


def wire(tool: str, args: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    if tool in CATALOGUE and CATALOGUE[tool].hidden:
        return WRAPPER, {"agent_tool_name": tool, "arguments": json.dumps(args, default=str)}
    return tool, args


@pytest.mark.parametrize("tool", AGENT_TOOLS)
def test_tool_fuzz(tool: str) -> None:
    bank = Bank(tool)
    spec = CATALOGUE.get(tool)
    is_read = spec is None or not (spec.mutates or spec.kind == "write")

    @settings(max_examples=EXAMPLES, deadline=None, database=None, derandomize=True,
              suppress_health_check=list(HealthCheck))  # fmt: skip
    @given(args=args_for(tool))
    def run(args: dict[str, Any]) -> None:
        name, sent = wire(tool, args)
        try:
            validate_args(name, sent)
        except ToolError:
            pass
        before = bank.hash()
        kind, _ = bank.call(name, sent, approved=False)
        if tool not in TOKEN_FREE:
            assert kind == "error", f"{tool}: an unapproved call was not refused"
        assert bank.hash() == before, f"{tool}: an unapproved call changed the bank"
        kind, _ = bank.call(name, sent, approved=True)
        if is_read:
            assert bank.hash() == before, f"{tool}: a read changed the bank"

    run()

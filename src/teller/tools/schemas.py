"""Input models for every catalogue tool (contracts section 6).

`validate_args(tool, args)` checks a proposed call before it leaves the process and returns the
arguments unchanged: what is sent to the bank stays exactly the benchmark's. It raises a
`ToolError` with code `INVALID_ARGS` for an unknown tool, an unknown field, a wrong type, a missing
required argument or an impossible value. The wrapper tools are checked through to the inner tool,
because a failed call to a hidden tool still marks the graded database.

Rules beyond the benchmark's own schema ("impossible values"):
- an enum (the benchmark's `Literal` types) admits only its members;
- numbers are finite; whole numbers are accepted where the benchmark reads decimals, and an
  `integer` parameter accepts a whole decimal (the wrapper reads every JSON integer as a decimal)
  but not a fractional one;
- the money and count parameters in `POSITIVE` must be above zero.
"""

from __future__ import annotations

import json
import math
from functools import cache
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, create_model
from pydantic.functional_validators import BeforeValidator

from teller.tools.catalogue import (
    CUSTOMER_WRAPPER,
    GIVE,
    UNLOCK,
    WRAPPER,
    ToolSpec,
    load_catalogue,
)
from teller.tools.errors import ErrorCode, ToolError

POSITIVE = frozenset(
    {
        "amount",
        "check_amount",
        "disputed_amount",
        "partial_refund_amount",
        "new_credit_limit",
        "new_limit",
        "requested_increase_amount",
        "months",
    }
)

_SEARCH: dict[str, int] = yaml.safe_load(
    (Path(__file__).resolve().parent.parent / "limits.yaml").read_text(encoding="utf-8")
)["search"]

# Teller's own tool, served by the bank server and mapped to KB_search in the benchmark host.
SEARCH_POLICY = "search_policy"
SEARCH_POLICY_SCHEMA: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": SEARCH_POLICY,
        "description": (
            "Search the bank's policy documents. Returns the best matches with their IDs."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "What to look for."},
                "k": {
                    "type": "integer",
                    "description": f"How many documents to return (1 to {_SEARCH['max_k']}).",
                    "default": _SEARCH["default_k"],
                },
            },
            "required": ["query"],
        },
    },
}


def _invalid(message: str, hint: str | None = None) -> ToolError:
    return ToolError(ErrorCode.INVALID_ARGS, message, retryable=False, hint=hint)


def _string(v: Any) -> Any:
    if not isinstance(v, str):
        raise ValueError(f"expected a string, got {type(v).__name__}")
    return v


def _boolean(v: Any) -> Any:
    if not isinstance(v, bool):
        raise ValueError(f"expected true or false, got {type(v).__name__}")
    return v


def _number(positive: bool, whole: bool) -> Any:
    def check(v: Any) -> Any:
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ValueError(f"expected a number, got {type(v).__name__}")
        if not math.isfinite(v):
            raise ValueError("expected a finite number")
        if whole and not float(v).is_integer():
            raise ValueError("expected a whole number")
        if positive and v <= 0:
            raise ValueError("expected a number above zero")
        return v

    return check


def _field_type(name: str, prop: dict[str, Any]) -> Any:
    if "anyOf" in prop:
        options = [p for p in prop["anyOf"] if p.get("type") != "null"]
        inner = _field_type(name, options[0]) if len(options) == 1 else Any
        return inner | None
    if "enum" in prop:
        return Literal[tuple(prop["enum"])]
    t = prop.get("type")
    if t == "string":
        return Annotated[str, BeforeValidator(_string)]
    if t == "boolean":
        return Annotated[bool, BeforeValidator(_boolean)]
    if t in ("number", "integer"):
        return Annotated[float, BeforeValidator(_number(name in POSITIVE, t == "integer"))]
    if t == "array":
        return list[Any]
    if t == "object":
        return dict[str, Any]
    return Any


def _model_for(name: str, schema: dict[str, Any], require_all: bool = True) -> type[BaseModel]:
    props: dict[str, Any] = schema.get("properties", {})
    required = set(schema.get("required", [])) if require_all else set()
    fields: dict[str, Any] = {}
    for pname, prop in props.items():
        typ = _field_type(pname, prop)
        if pname in required:
            fields[pname] = (typ, Field(...))
        else:
            fields[pname] = (typ | None, Field(None))
    config = ConfigDict(extra="forbid")
    return create_model(f"Args_{name}", __config__=config, **fields)


@cache
def _models() -> dict[str, type[BaseModel]]:
    return {n: _model_for(n, s.params_schema) for n, s in load_catalogue().items()}


@cache
def _partial_models() -> dict[str, type[BaseModel]]:
    return {
        n: _model_for(n, s.params_schema, require_all=False) for n, s in load_catalogue().items()
    }


def _search_model() -> type[BaseModel]:
    schema = SEARCH_POLICY_SCHEMA["function"]["parameters"]
    return _model_for(SEARCH_POLICY, schema)


def _describe(err: ValidationError) -> str:
    parts = []
    for e in err.errors():
        loc = ".".join(str(p) for p in e["loc"]) or "arguments"
        msg = "unknown field" if e["type"] == "extra_forbidden" else e["msg"]
        parts.append(f"{loc}: {msg}")
    return "; ".join(parts)


def _check(model: type[BaseModel], tool: str, args: Any) -> None:
    if not isinstance(args, dict):
        raise _invalid(f"{tool}: arguments must be an object")
    try:
        model.model_validate(args)
    except ValidationError as e:
        raise _invalid(f"{tool}: {_describe(e)}") from None


def _inner(raw: Any, tool: str) -> dict[str, Any]:
    if raw is None:
        return {}
    if not isinstance(raw, str):
        raise _invalid(f"{tool}: arguments must be a JSON string")
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as e:
        raise _invalid(f"{tool}: arguments are not valid JSON ({e.msg})") from None
    if not isinstance(value, dict):
        raise _invalid(f"{tool}: arguments must be a JSON object")
    return value


def _hidden(name: Any, side: str) -> ToolSpec:
    cat = load_catalogue()
    spec = cat.get(name) if isinstance(name, str) else None
    if spec is None or spec.side != side or not spec.hidden:
        who = "agent" if side == "agent" else "customer"
        raise _invalid(
            f"{name!r} is not a hidden {who} tool",
            hint="Use the exact tool name given in a policy document.",
        )
    return spec


def validate_args(tool: str, args: dict[str, Any]) -> dict[str, Any]:
    """The arguments, unchanged, when valid for `tool`; otherwise ToolError INVALID_ARGS."""
    if tool == SEARCH_POLICY:
        _check(_search_model(), tool, args)
        k = args.get("k")
        if k is not None and not 1 <= k <= _SEARCH["max_k"]:
            raise _invalid(f"search_policy: k must be between 1 and {_SEARCH['max_k']}")
        return dict(args)
    models = _models()
    if tool not in models:
        raise _invalid(f"unknown tool {tool!r}", hint="Call only the tools you were given.")
    _check(models[tool], tool, args)
    if tool == UNLOCK:
        _hidden(args["agent_tool_name"], "agent")
    elif tool == WRAPPER:
        spec = _hidden(args["agent_tool_name"], "agent")
        _check(models[spec.name], spec.name, _inner(args.get("arguments"), tool))
    elif tool == GIVE:
        spec = _hidden(args["discoverable_tool_name"], "customer")
        _check(_partial_models()[spec.name], spec.name, _inner(args.get("arguments"), tool))
    elif tool == CUSTOMER_WRAPPER:
        spec = _hidden(args["discoverable_tool_name"], "customer")
        _check(models[spec.name], spec.name, _inner(args.get("arguments"), tool))
    return dict(args)


def inner_call(tool: str, args: dict[str, Any]) -> tuple[str, dict[str, Any]] | None:
    """For a wrapper call, the inner tool and its parsed arguments; otherwise None."""
    if tool == WRAPPER:
        return str(args.get("agent_tool_name")), _inner(args.get("arguments"), tool)
    if tool == CUSTOMER_WRAPPER:
        return str(args.get("discoverable_tool_name")), _inner(args.get("arguments"), tool)
    return None


def model_tool_schemas() -> list[dict[str, Any]]:
    """The tools a model sees: the benchmark's visible agent tools, with `KB_search` replaced by
    Teller's `search_policy` (the benchmark host maps it back), in catalogue order."""
    from teller.tools.catalogue import openai_schema

    cat = load_catalogue()
    visible = [
        openai_schema(s)
        for s in cat.values()
        if s.side == "agent" and not s.hidden and s.name != "KB_search"
    ]
    return [*visible, SEARCH_POLICY_SCHEMA]

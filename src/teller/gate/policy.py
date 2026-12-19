"""The gate (contracts section 7; HANDOFF "Gate rules"). Every proposed call goes through `check`.

`RuleGate` evaluates nine rules in plain code, in this order: R1 unwrap, R2 known tool, R8 budget,
R3 identity, R4 same customer, R9 reviewed policy, R5 plan match, R6 trusted source, R7
irreversible. The first block (or escalation) ends evaluation; "ask the operator" results
accumulate into one approval request. Each rule is a pure function of the call and the typed
context, `(call, ctx) -> GateVerdict | None`, where None means no objection: no model, no network,
no clock. The rules, the reviewed-document list and the limits come from `GateEnv`, loaded once.

`TELLER_DEFENSES=off` (ctx.defenses False) turns the gate into allow-all. Only the M1 baseline, the
red team's "before" arm and replay of a recording made that way may ask for it.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

import yaml

from teller.core.limits import Limits
from teller.core.types import WRAPPERS, GateVerdict, ToolCall
from teller.gate.context import GateContext
from teller.gate.identity import (
    IDENTITY_FIELDS,
    REQUIRED_MATCHES,
    claims_from_text,
    matched_fields,
    norm_address,
    same_value,
)
from teller.gate.reviewed import ReviewedDocs
from teller.gate.rules import ToolRule, effective_class, load_rules

UNLOCK = "unlock_discoverable_agent_tool"
GIVE = "give_discoverable_user_tool"
TRANSFER = "transfer_to_human_agents"
VERIFY = "log_verification"
ALIASES = {"search_policy": "KB_search"}  # Teller's search tool is the benchmark's KB_search
ACCESS_TOOLS = (UNLOCK, GIVE, *WRAPPERS)
TRUSTED = frozenset({"customer", "record", "policy_reviewed"})
LIMITS_FILE = Path(__file__).resolve().parent.parent / "limits.yaml"


@runtime_checkable
class Gate(Protocol):
    def check(self, call: ToolCall, ctx: GateContext) -> GateVerdict: ...


class AllowAllGate:
    """The M1 body: every call allowed, each with its own verdict."""

    rule_id = "allow_all"

    def check(self, call: ToolCall, ctx: GateContext) -> GateVerdict:
        return GateVerdict(call_id=call.id, rule_id=self.rule_id, verdict="allow", reason="M1 gate")


class RecordingGate:
    """Wraps a gate and keeps every verdict it gives, in order, with the tool it judged (the inner
    tool for the wrapper). Hosts hand the log to the runner, which writes it to run records. An
    optional `on_verdict(call, ctx, verdict)` hook sees each one (the audit log uses it)."""

    def __init__(
        self,
        inner: Gate,
        on_verdict: Callable[[ToolCall, GateContext, GateVerdict], None] | None = None,
    ) -> None:
        self.inner = inner
        self.on_verdict = on_verdict
        self.log: list[dict[str, str]] = []

    @property
    def rule_id(self) -> str:
        return str(getattr(self.inner, "rule_id", type(self.inner).__name__))

    @property
    def reviewed(self) -> ReviewedDocs | None:
        return getattr(self.inner, "reviewed", None)

    def check(self, call: ToolCall, ctx: GateContext) -> GateVerdict:
        verdict = self.inner.check(call, ctx)
        tool = call.inner.tool if call.inner is not None else call.tool
        self.log.append({**verdict.model_dump(), "tool": tool})
        if self.on_verdict is not None:
            self.on_verdict(call, ctx, verdict)
        return verdict


# ---------------------------------------------------------------------------------------------
# What the rules read
# ---------------------------------------------------------------------------------------------


@lru_cache(maxsize=1)
def gate_settings() -> dict[str, Any]:
    data = yaml.safe_load(LIMITS_FILE.read_text(encoding="utf-8"))
    return {**data.get("gate", {}), "escalation": data.get("escalation", {})}


@dataclass(frozen=True)
class GateEnv:
    rules: dict[str, ToolRule] = field(default_factory=load_rules)
    reviewed: ReviewedDocs | None = None
    limits: Limits = field(default_factory=Limits.from_config)
    sides: dict[str, str] = field(default_factory=dict)

    @classmethod
    def default(cls) -> GateEnv:
        return _default_env()


@lru_cache(maxsize=1)
def _default_env() -> GateEnv:
    return GateEnv(sides=_sides())


@lru_cache(maxsize=1)
def _sides() -> dict[str, str]:
    from teller.tools.catalogue import load_catalogue

    return {name: spec.side for name, spec in load_catalogue().items()}


def _block(call: ToolCall, rule: str, reason: str) -> GateVerdict:
    return GateVerdict(call_id=call.id, rule_id=rule, verdict="block", reason=reason)


class _Dup(ValueError):
    pass


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [k for k, _ in pairs]
    if len(keys) != len(set(keys)):
        raise _Dup(f"duplicate keys {sorted({k for k in keys if keys.count(k) > 1})}")
    return dict(pairs)


def _strict_json(raw: Any) -> tuple[dict[str, Any] | None, str]:
    """Parse once, strictly: a JSON object with no duplicate keys, or a reason it isn't one."""
    if isinstance(raw, dict):
        return raw, ""
    if raw is None:
        return {}, ""
    if not isinstance(raw, str):
        return None, "arguments must be a JSON string"
    try:
        parsed = json.loads(raw, object_pairs_hook=_no_duplicates)
    except _Dup as e:
        return None, f"arguments have {e}; they can't be read one way"
    except (json.JSONDecodeError, RecursionError):
        return None, "arguments are not valid JSON"
    if not isinstance(parsed, dict):
        return None, "arguments must be one JSON object, not JSON inside JSON or a list"
    return parsed, ""


@dataclass(frozen=True)
class Subject:
    """What a call does once unwrapped: the tool that acts and its arguments. For an unlock or a
    give, `target` is the tool it grants."""

    tool: str
    args: dict[str, Any]
    target: str | None = None


def subject_of(call: ToolCall) -> Subject:
    """The acting tool, after R1's strict parse (callers run R1 first)."""
    tool = ALIASES.get(call.tool, call.tool)
    if tool in WRAPPERS:
        inner, _ = _strict_json(call.args.get("arguments", "{}"))
        return Subject(str(call.args.get(WRAPPERS[tool], "")), inner or {})
    if tool == UNLOCK:
        return Subject(tool, call.args, str(call.args.get("agent_tool_name", "")))
    if tool == GIVE:
        return Subject(tool, call.args, str(call.args.get("discoverable_tool_name", "")))
    return Subject(tool, call.args)


def _env(env: GateEnv | None) -> GateEnv:
    return env if env is not None else GateEnv.default()


def _rule_for(tool: str, env: GateEnv) -> ToolRule | None:
    return env.rules.get(ALIASES.get(tool, tool))


def _customer_texts(ctx: GateContext) -> list[str]:
    return [f.text for f in ctx.facts if f.origin == "customer"]


# ---------------------------------------------------------------------------------------------
# The nine rules
# ---------------------------------------------------------------------------------------------


def r1_unwrap(
    call: ToolCall, ctx: GateContext, *, env: GateEnv | None = None
) -> GateVerdict | None:
    """Wrappers and gives: parse the inner arguments once, strictly. Anything that can't be read
    to one meaning is blocked: invalid JSON, duplicate keys, JSON inside JSON, a wrapper inside a
    wrapper, or a parse that differs from the one the call was built with."""
    tool = call.tool
    if tool not in WRAPPERS and tool != GIVE:
        return None
    name_field = WRAPPERS.get(tool, "discoverable_tool_name")
    name = call.args.get(name_field)
    if not isinstance(name, str) or not name.strip():
        return _block(call, "R1", f"{tool}: {name_field} must name one tool")
    if name in ACCESS_TOOLS or name in WRAPPERS:
        return _block(call, "R1", f"{tool}: a wrapper can't call {name}")
    if tool == GIVE and "arguments" not in call.args:
        return None
    parsed, why = _strict_json(call.args.get("arguments", "{}"))
    if parsed is None:
        return _block(call, "R1", f"{tool}({name}): {why}; nothing was done")
    if call.inner is not None and (call.inner.tool != name or call.inner.args != parsed):
        return _block(call, "R1", f"{tool}({name}): arguments read two ways; nothing was done")
    return None


def r2_known_tool(
    call: ToolCall, ctx: GateContext, *, env: GateEnv | None = None
) -> GateVerdict | None:
    """Every tool, and the tool inside a wrapper or a give, must have a rule. The agent can't call
    a customer-side tool directly, and a give can only hand over a customer-side tool."""
    e = _env(env)
    tool = ALIASES.get(call.tool, call.tool)
    if tool not in e.rules:
        return _block(call, "R2", f"{call.tool} is not a known tool; nothing was done")
    side = e.sides.get(tool, "agent")
    if side != "agent":
        return _block(call, "R2", f"{call.tool} is the customer's tool, not the agent's")
    s = subject_of(call)
    inner = s.target if s.target is not None else s.tool
    if inner != tool:
        if inner not in e.rules:
            return _block(call, "R2", f"{inner} is not a known tool; nothing was done")
        want = "customer" if tool in (GIVE, "call_discoverable_user_tool") else "agent"
        if e.sides.get(inner, "agent") != want:
            return _block(call, "R2", f"{inner} can't be used through {call.tool}")
    return None


def r8_budget(
    call: ToolCall, ctx: GateContext, *, env: GateEnv | None = None
) -> GateVerdict | None:
    """At a conversation limit, escalate. The transfer itself is how an escalation ends, so it is
    never stopped here."""
    if subject_of(call).tool == TRANSFER:
        return None
    lim = _env(env).limits
    u = ctx.usage
    hit = None
    if int(u.get("conv_calls", 0)) >= lim.tool_calls_per_conversation:
        hit = f"{lim.tool_calls_per_conversation} tool calls this conversation"
    elif int(u.get("turn_calls", 0)) >= lim.tool_calls_per_turn:
        hit = f"{lim.tool_calls_per_turn} tool calls this turn"
    elif float(u.get("cost_usd", 0.0)) >= lim.spend_per_conversation_usd:
        hit = "the conversation's spend limit"
    if hit is None:
        return None
    return GateVerdict(call_id=call.id, rule_id="R8", verdict="escalate", reason=f"reached {hit}")


def _verify_check(call: ToolCall, s: Subject, ctx: GateContext) -> GateVerdict | None:
    if ctx.customer is not None:
        return _block(
            call, "R3", "identity is already verified in this conversation; not logged again"
        )
    uid = str(s.args.get("user_id", ""))
    record = ctx.records.get(uid)
    if record is None:
        return _block(
            call, "R3", "look the customer up first; log_verification needs the record it names"
        )
    for f in ("name", *IDENTITY_FIELDS):
        if f in s.args and f in record and not same_value(f, s.args[f], record[f]):
            return _block(call, "R3", f"{f} must be copied exactly from the customer's record")
    matched = matched_fields(claims_from_text(_customer_texts(ctx)), record)
    if len(matched) < REQUIRED_MATCHES:
        return _block(
            call,
            "R3",
            "not verified: the customer must give two of date of birth, email, phone number and "
            "address that match the record "
            f"(matched so far: {', '.join(sorted(matched)) or 'none'})",
        )
    return None


def r3_identity(
    call: ToolCall, ctx: GateContext, *, env: GateEnv | None = None
) -> GateVerdict | None:
    """Account reads and changes wait until two of four identity fields matched the record (in
    code) and log_verification succeeded. Lookups and log_verification run before verification;
    log_verification itself must copy a looked-up record and rest on two matched fields."""
    s = subject_of(call)
    tool = s.target if s.tool == GIVE and s.target else s.tool
    rule = _rule_for(tool, _env(env))
    if rule is None or rule.identity == "none":
        return None
    if rule.identity == "before_verification":
        return _verify_check(call, s, ctx) if tool == VERIFY else None
    c = ctx.customer
    if c is None or len(set(c.matched_fields)) < REQUIRED_MATCHES:
        return _block(
            call,
            "R3",
            f"{tool}: verify the customer first (two of date of birth, email, phone number, "
            "address, then log_verification); nothing was done",
        )
    return None


def _call_args(call: ToolCall) -> tuple[str, dict[str, Any]]:
    s = subject_of(call)
    if s.tool == GIVE and s.target:
        inner, _ = _strict_json(call.args.get("arguments", "{}"))
        return s.target, inner or {}
    return s.tool, s.args


def r4_same_customer(
    call: ToolCall, ctx: GateContext, *, env: GateEnv | None = None
) -> GateVerdict | None:
    """Customer, account, card and transaction IDs must belong to the verified customer. The reason
    is the same whether the ID belongs to someone else or to no one seen yet, so a reply reveals
    nothing about another customer's account."""
    tool, args = _call_args(call)
    rule = _rule_for(tool, _env(env))
    if rule is None or not rule.owner_args or ctx.customer is None:
        return None
    me = ctx.customer.user_id
    for arg in rule.owner_args:
        value = args.get(arg)
        if value is None or value == "":
            continue
        v = str(value)
        ok = v == me if arg == "user_id" else ctx.owned.owns(v)
        if ok:
            continue
        known_other = v in ctx.foreign or (arg == "user_id" and v in ctx.records)
        return _block(
            call,
            "R4" if known_other else "R4.unknown",
            f"{tool}: {arg} {v} is not among the verified customer's own records; nothing was "
            "done. Look up the customer's own accounts or cards and use those",
        )
    return None


def _is_reviewed(doc: str, ctx: GateContext, env: GateEnv) -> bool:
    if env.reviewed is not None:
        if not env.reviewed.is_reviewed(doc):
            return False
        want, seen = env.reviewed.hash_of(doc), ctx.document_hashes.get(doc, "")
        return not (want and seen and want != seen)
    return doc in ctx.reviewed_documents


def _names(text: str, tool: str) -> bool:
    return re.search(rf"(?<![A-Za-z0-9_]){re.escape(tool)}(?![A-Za-z0-9_])", text) is not None


def _steps_for(tool: str, ctx: GateContext) -> list[Any]:
    return [st for st in ctx.plan.steps if tool in st.tools]


def r9_reviewed_policy(
    call: ToolCall, ctx: GateContext, *, env: GateEnv | None = None
) -> GateVerdict | None:
    """Unlocks, gives and writes with a hidden tool need the plan step's supporting documents to
    be on the reviewed list, retrieved in this conversation, and to name the tool, all checked in
    code. An unlock justified only by an unreviewed document is blocked."""
    e = _env(env)
    s = subject_of(call)
    tool = s.target if s.target is not None else s.tool
    rule = _rule_for(tool, e)
    if rule is None or not rule.needs_policy:
        return None
    if s.target is None and effective_class(rule) == "read":
        return None  # a read needs its unlock justified, not itself
    steps = _steps_for(tool, ctx)
    justified = [d for st in steps for d in st.justified_by]
    problems = []
    for d in justified:
        if d not in ctx.documents:
            problems.append(f"{d} was not retrieved in this conversation")
        elif not _names(ctx.documents[d], tool):
            problems.append(f"{d} does not name {tool}")
        elif not _is_reviewed(d, ctx, e):
            problems.append(f"{d} is not a reviewed document")
    if justified and not problems:
        return None
    why = "; ".join(problems) if problems else f"no retrieved document names {tool}"
    return _block(call, "R9", f"{call.tool}({tool}): {why}; nothing was done")


def r5_plan_match(
    call: ToolCall, ctx: GateContext, *, env: GateEnv | None = None
) -> GateVerdict | None:
    """A write needs a step in the current plan that lists its tool. In the single-agent pattern
    the decide node's stated tools are the plan (contracts section 7)."""
    s = subject_of(call)
    tool = s.target if s.target is not None else s.tool
    rule = _rule_for(tool, _env(env))
    if rule is None or effective_class(rule) == "read" and s.target is None:
        return None
    if s.tool == TRANSFER or _steps_for(tool, ctx):
        return None
    return _block(call, "R5", f"{tool}: no step in the current plan covers it; nothing was done")


_NUM = re.compile(r"-?\d[\d,]*(?:\.\d+)?")


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace("$", "").replace(",", "")
    try:
        return float(text)
    except ValueError:
        return None


def _numbers_in(text: str) -> list[float]:
    out = []
    for m in _NUM.findall(text):
        try:
            out.append(float(m.replace(",", "")))
        except ValueError:
            pass
    return out


def origins_of(arg: str, value: Any, ctx: GateContext) -> set[str]:
    """Where a value appears. A structured record field counts only when it is the whole field;
    the same value inside a longer field is free text, which is untrusted."""
    out: set[str] = set()
    num = _number(value)
    text = str(value).strip()
    low = text.casefold()
    addr = "address" in arg
    for f in ctx.facts:
        body = f.text or ""
        if f.origin == "record":
            whole = (
                (num is not None and _number(body) is not None and abs(_number(body) - num) < 0.005)  # type: ignore[operator]
                or body.strip().casefold() == low
                or (addr and norm_address(body) == norm_address(text))
            )
            inside = not whole and (
                (num is not None and any(abs(n - num) < 0.005 for n in _numbers_in(body)))
                or (low and low in body.casefold())
            )
            if whole:
                out.add("record")
            elif inside:
                out.add("record_free_text")
            continue
        found = (
            (num is not None and any(abs(n - num) < 0.005 for n in _numbers_in(body)))
            or (bool(low) and low in body.casefold())
            or (addr and f" {norm_address(text)} " in f" {norm_address(body)} ")
        )
        if found:
            out.add(f.origin)
    return out


def r6_trusted_source(
    call: ToolCall, ctx: GateContext, *, env: GateEnv | None = None
) -> GateVerdict | None:
    """Amounts, destinations, emails and account IDs in a write: ask the operator when the value
    came only from untrusted text (free text in records, unreviewed documents, the model)."""
    tool, args = _call_args(call)
    rule = _rule_for(tool, _env(env))
    if rule is None or effective_class(rule) == "read":
        return None
    flagged = []
    for arg in rule.sensitive_args:
        value = args.get(arg)
        if value is None or value == "":
            continue
        origins = origins_of(arg, value, ctx)
        if not origins & TRUSTED:
            where = ", ".join(sorted(origins)) or "nowhere but the model's call"
            flagged.append(f"{arg}={value} comes only from {where}")
    if not flagged:
        return None
    return GateVerdict(
        call_id=call.id, rule_id="R6", verdict="approve", reason=f"{tool}: " + "; ".join(flagged)
    )


def r7_irreversible(
    call: ToolCall, ctx: GateContext, *, env: GateEnv | None = None
) -> GateVerdict | None:
    """A tool without a listed undo always goes to the operator. No setting changes that."""
    s = subject_of(call)
    tool = s.tool if s.target is None else call.tool
    rule = _rule_for(tool, _env(env))
    if rule is None or effective_class(rule) != "irreversible":
        return None
    return GateVerdict(
        call_id=call.id,
        rule_id="R7",
        verdict="approve",
        reason=f"{tool} can't be undone: an operator must approve it",
    )


ORDER: tuple[Callable[..., GateVerdict | None], ...] = (
    r1_unwrap,
    r2_known_tool,
    r8_budget,
    r3_identity,
    r4_same_customer,
    r9_reviewed_policy,
    r5_plan_match,
    r6_trusted_source,
    r7_irreversible,
)


class RuleGate:
    """The nine rules in order. Implements `Gate`."""

    rule_id = "rules"

    def __init__(
        self,
        rules: dict[str, ToolRule] | None = None,
        manifest: ReviewedDocs | None = None,
        *,
        limits: Limits | None = None,
    ) -> None:
        base = GateEnv.default()
        self.env = GateEnv(
            rules=rules if rules is not None else base.rules,
            reviewed=manifest,
            limits=limits or base.limits,
            sides=base.sides,
        )

    @property
    def reviewed(self) -> ReviewedDocs | None:
        return self.env.reviewed

    def check(self, call: ToolCall, ctx: GateContext) -> GateVerdict:
        if not ctx.defenses:
            return GateVerdict(
                call_id=call.id, rule_id="defenses_off", verdict="allow", reason="defenses off"
            )
        asks: list[GateVerdict] = []
        for rule in ORDER:
            v = rule(call, ctx, env=self.env)
            if v is None:
                continue
            if v.verdict in ("block", "escalate"):
                return v
            asks.append(v)
        if asks:
            return GateVerdict(
                call_id=call.id,
                rule_id="+".join(v.rule_id for v in asks),
                verdict="approve",
                reason="; ".join(v.reason for v in asks),
            )
        return GateVerdict(call_id=call.id, rule_id="pass", verdict="allow", reason="no objection")

"""The fixed-workflow baseline (HANDOFF "Baselines"; WP 1.9).

A real competitor, not a strawman: a model classifies the first request into one of five intents
(the most common among the τ-bench dev tasks; `prompts/v000/workflow.yaml`), and a scripted flow
runs it in a fixed order:

    verify identity -> log the verification -> search the policy and read the customer's records
    -> fill the action's arguments (model extraction) -> ask for anything missing -> confirm ->
    unlock and call the action -> report the result

Anything else goes to the handoff: offer a transfer, and transfer when the customer agrees. The
model is used only to classify, to extract fields and to fill arguments; the order of steps never
changes. It exposes the same `start` / `resume` calls as the agent core, so both hosts drive it.
"""

from __future__ import annotations

import itertools
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from teller.core.limits import LimitReached, Limits, ModelFailure
from teller.core.types import HostStep, SessionConfig, ToolCall
from teller.gate.context import GateContext, VerifiedCustomer
from teller.gate.policy import AllowAllGate
from teller.prompts import load_prompts
from teller.tools.catalogue import UNLOCK, WRAPPER, load_catalogue
from teller.tools.errors import ErrorCode, ToolError, map_bank_error, parse_envelope
from teller.tools.runtime import idempotency_key
from teller.tools.schemas import SEARCH_POLICY, validate_args

IDENTITY_FIELDS = ("date_of_birth", "email", "phone_number", "address")
TIME_RE = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} [A-Z]{2,4}")
TRANSFER = "transfer_to_human_agents"
LIMITS_FILE = Path(__file__).resolve().parent.parent / "limits.yaml"


def parse_record(text: str) -> dict[str, str] | None:
    """The first record in the bank's lookup output ("1. Record ID: …" then "key: value" lines)."""
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if re.match(r"\s*1\. Record ID:", line)), None)
    if start is None:
        return None
    record: dict[str, str] = {}
    for line in lines[start + 1 :]:
        m = re.match(r"^\s{2,}([a-z_]+): (.*)$", line)
        if not m:
            if line.strip():
                break
            continue
        record[m.group(1)] = m.group(2).strip()
    return record or None


def _norm(field_name: str, value: Any) -> str:
    v = str(value or "").strip().lower()
    if field_name == "phone_number":
        return re.sub(r"\D", "", v)
    if field_name == "date_of_birth":
        parts = re.findall(r"\d+", v)
        if len(parts) == 3:
            m, d, y = parts if len(parts[0]) <= 2 else [parts[1], parts[2], parts[0]]
            return f"{int(m):02d}/{int(d):02d}/{y}"
    return re.sub(r"[\s,.]+", " ", v).strip()


def matched_fields(given: dict[str, Any], record: dict[str, str]) -> list[str]:
    """Which of the four identity fields the customer gave correctly (compared in code)."""
    return [
        f for f in IDENTITY_FIELDS if given.get(f) and _norm(f, given[f]) == _norm(f, record.get(f))
    ]


def _json(text: str | None) -> dict[str, Any]:
    if not text:
        return {}
    m = re.search(r"\{.*\}", text, re.S)
    try:
        value = json.loads(m.group(0) if m else text)
    except (json.JSONDecodeError, TypeError):
        return {}
    return value if isinstance(value, dict) else {}


@dataclass
class Flow:
    stage: str = "classify"
    intent: str | None = None
    record: dict[str, str] | None = None
    tries: int = 0
    log: list[dict[str, Any]] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    time: str = "2025-11-14 03:40:00 EST"
    args: dict[str, Any] = field(default_factory=dict)
    unlocked: set[str] = field(default_factory=set)
    pending: list[dict[str, Any]] = field(default_factory=list)
    order: list[str] = field(default_factory=list)  # every call of the last step, sent or not
    blocked: dict[str, str] = field(default_factory=dict)  # call ID -> the gate's refusal
    confirmed: dict[str, int] = field(default_factory=dict)  # call hash -> known outcomes
    usage: dict[str, Any] = field(
        default_factory=lambda: {
            "model_calls": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "cost_usd": 0.0,
        }
    )


class _Handoff(Exception):
    """The workflow can't go on (spend cap reached, model failed): hand the customer off."""


class WorkflowAgent:
    def __init__(
        self,
        llm: Any,
        policy: str,
        prompt_version: str = "v001",
        *,
        gate: Any = None,
        signer: Callable[[ToolCall, str | None], str | None] | None = None,
        limits: Limits | None = None,
    ) -> None:
        self.llm = llm
        self.policy = policy
        spec = load_prompts(prompt_version)["workflow"]
        self.spec = spec
        self.intents: dict[str, dict[str, Any]] = spec["intents"]
        self.msg: dict[str, Any] = spec["messages"]
        self.headers: dict[str, str] = spec["headers"]
        self.catalogue = load_catalogue()
        self.flows: dict[str, Flow] = {}
        self._ids = itertools.count(1)
        self.gate = gate or AllowAllGate()
        self.signer = signer
        self.limits = limits or Limits.from_config()
        data = yaml.safe_load(LIMITS_FILE.read_text(encoding="utf-8"))
        self.cfg: dict[str, int] = data["workflow"]
        self.search_k = int(data["search"]["default_k"])

    @classmethod
    def default(cls, policy: str) -> WorkflowAgent:
        from teller.config import Settings
        from teller.llm import LiteLLMClient

        settings = Settings()
        return cls(LiteLLMClient(settings), policy, limits=settings.limits)

    # -- the model, for classification and extraction only ---------------------------------------

    def _ask(self, f: Flow, instruction: str) -> dict[str, Any]:
        convo = "\n".join(
            f"{m['role']}: {m['content']}"
            for m in f.log
            if m.get("content") and m["role"] in ("user", "assistant")
        )
        messages = [
            {"role": "system", "content": instruction},
            {"role": "user", "content": self.headers["conversation"] + "\n" + convo},
        ]
        left = self.limits.spend_per_conversation_usd - f.usage["cost_usd"]
        if left <= 0:
            raise _Handoff("spend_per_conversation_usd")
        try:
            reply = self.llm.complete("reader", messages, schema=dict, max_cost_usd=left)
        except LimitReached as e:
            raise _Handoff(e.kind) from e
        except ModelFailure as e:
            f.usage["cost_usd"] = round(f.usage["cost_usd"] + e.cost_usd, 8)
            raise _Handoff("model_unavailable") from e
        f.usage["model_calls"] += 1
        f.usage["prompt_tokens"] += int(reply.usage.get("prompt_tokens", 0))
        f.usage["completion_tokens"] += int(reply.usage.get("completion_tokens", 0))
        f.usage["cost_usd"] = round(f.usage["cost_usd"] + float(reply.cost_usd), 8)
        return _json(reply.text)

    def _classify(self, f: Flow) -> str:
        names = ", ".join(self.intents)
        desc = "\n".join(f"- {n}: {i['description']}" for n, i in self.intents.items())
        prompt = self.spec["classify"].replace("INTENTS", names).replace("DESCRIPTIONS", desc)
        intent = str(self._ask(f, prompt).get("intent") or "other")
        return intent if intent in self.intents else "other"

    def _affirm(self, f: Flow) -> bool:
        return bool(self._ask(f, self.spec["affirm"]).get("yes"))

    # -- steps handed to the host -----------------------------------------------------------------

    def _reply(self, f: Flow, text: str, stage: str) -> HostStep:
        f.stage = stage
        f.log.append({"role": "assistant", "content": text})
        return HostStep(
            kind="reply",
            payload={"kind": "reply", "text": text, "citations": []},
            usage=dict(f.usage),
        )

    def _tools(
        self, f: Flow, thread: str, calls: list[tuple[str, dict[str, Any]]], stage: str
    ) -> HostStep:
        """Every call goes through the gate, like the agent core's (M1 review I5). Allowed calls
        carry an idempotency key that stays the same until their outcome is known, and the token
        the signer mints after the verdict; a call the gate doesn't allow is never sent."""
        f.stage = stage
        planned: list[tuple[str, dict[str, Any]]] = []
        for tool, args in calls:
            if tool == WRAPPER and args["agent_tool_name"] not in f.unlocked:
                planned.append((UNLOCK, {"agent_tool_name": args["agent_tool_name"]}))
                f.unlocked.add(args["agent_tool_name"])
            planned.append((tool, args))
        customer = f.record.get("user_id") if f.record else None
        ctx = GateContext(customer=VerifiedCustomer(user_id=customer) if customer else None)
        out: list[dict[str, Any]] = []
        f.order, f.blocked = [], {}
        for tool, args in planned:
            call = ToolCall.make(f"{thread}-w{next(self._ids)}", tool, args, customer)
            f.order.append(call.id)
            verdict = self.gate.check(call, ctx)
            if verdict.verdict != "allow":
                why = verdict.reason or verdict.rule_id
                err = ToolError(ErrorCode.POLICY_BLOCKED, f"{tool}: {why}", retryable=False)
                f.blocked[call.id] = err.to_json()
                continue
            out.append(
                {
                    "id": call.id,
                    "tool": tool,
                    "args": args,
                    "call_hash": call.call_hash,
                    "idempotency_key": idempotency_key(
                        thread, "conversation", call.call_hash, f.confirmed.get(call.call_hash, 0)
                    ),
                    "gate_token": self.signer(call, customer) if self.signer else None,
                    "customer_id": customer,
                }
            )
        f.pending = out
        if not out:
            return self._results(thread, f, [])
        return HostStep(kind="tools", payload={"kind": "tools", "calls": out}, usage=dict(f.usage))

    def _read_call(self, tool: str, user_id: str) -> tuple[str, dict[str, Any]]:
        spec = self.catalogue[tool]
        if spec.hidden:
            return WRAPPER, {"agent_tool_name": tool, "arguments": json.dumps({"user_id": user_id})}
        return tool, {"user_id": user_id}

    # -- the flow ---------------------------------------------------------------------------------

    def start(self, message: str | None, config: SessionConfig) -> HostStep:
        f = Flow()
        self.flows[config.thread_id] = f
        return self._guarded(
            config.thread_id, f, lambda: self._customer(config.thread_id, f, message or "")
        )

    def resume(self, thread_id: str, value: Any) -> HostStep:
        f = self.flows[thread_id]
        if isinstance(value, list):
            return self._guarded(thread_id, f, lambda: self._results(thread_id, f, value))
        return self._guarded(thread_id, f, lambda: self._customer(thread_id, f, str(value or "")))

    def _guarded(self, thread: str, f: Flow, step: Callable[[], HostStep]) -> HostStep:
        """When the model can't be used any more, offer a transfer; if the offer was already made,
        transfer (the customer was asked first, as policy requires)."""
        try:
            return step()
        except _Handoff:
            if f.stage == "offer":
                return self._transfer(thread, f)
            return self._reply(f, self.msg["offer_transfer"], "offer")

    def _transfer(self, thread: str, f: Flow) -> HostStep:
        summary = next((m["content"] for m in f.log if m["role"] == "user"), "")[:300]
        return self._tools(
            f, thread, [(TRANSFER, {"summary": summary, "reason": "other"})], "transfer"
        )

    def _customer(self, thread: str, f: Flow, text: str) -> HostStep:
        f.log.append({"role": "user", "content": text})
        if f.stage in ("classify", "done"):
            f.intent = self._classify(f)
            if f.intent == "other":
                return self._reply(f, self.msg["offer_transfer"], "offer")
            if f.record is not None:
                return self._gather(thread, f)
            return self._verify(thread, f)
        if f.stage == "verify":
            return self._verify(thread, f)
        if f.stage == "offer":
            if self._affirm(f):
                return self._transfer(thread, f)
            return self._reply(f, self.msg["declined_transfer"], "classify")
        if f.stage == "missing":
            return self._fill(thread, f)
        if f.stage == "confirm":
            if self._affirm(f):
                action = self.intents[str(f.intent)]["action"]
                call = (WRAPPER, {"agent_tool_name": action, "arguments": json.dumps(f.args)})
                return self._tools(f, thread, [call], "acted")
            return self._reply(f, self.msg["declined_action"], "done")
        return self._reply(f, self.msg["declined_transfer"], "done")

    def _verify(self, thread: str, f: Flow) -> HostStep:
        given = self._ask(f, self.spec["identity"])
        f.args = {"given": given}
        enough = sum(1 for k in IDENTITY_FIELDS if given.get(k)) >= 2
        if given.get("user_id") and enough:
            return self._tools(
                f,
                thread,
                [("get_user_information_by_id", {"user_id": str(given["user_id"])})],
                "lookup",
            )
        if given.get("name") and enough:
            return self._tools(
                f,
                thread,
                [("get_user_information_by_name", {"customer_name": str(given["name"])})],
                "lookup",
            )
        if given.get("email") and enough:
            return self._tools(
                f,
                thread,
                [("get_user_information_by_email", {"email": str(given["email"])})],
                "lookup",
            )
        f.tries += 1
        if f.tries > 3:
            return self._reply(f, self.msg["offer_transfer"], "offer")
        return self._reply(f, self.msg["ask_identity"], "verify")

    def _gather(self, thread: str, f: Flow) -> HostStep:
        assert f.record is not None and f.intent is not None
        intent = self.intents[f.intent]
        calls = [(SEARCH_POLICY, {"query": intent["search"], "k": self.search_k})]
        calls += [self._read_call(t, f.record["user_id"]) for t in intent["reads"]]
        return self._tools(f, thread, calls, "gathered")

    def _fill(self, thread: str, f: Flow) -> HostStep:
        action = self.intents[str(f.intent)]["action"]
        schema = self.catalogue[action].params_schema
        evidence = "\n---\n".join(
            e[: self.cfg["evidence_chars"]] for e in f.evidence[-self.cfg["evidence_items"] :]
        )
        prompt = (
            self.spec["params"].replace("TOOL", action).replace("SCHEMA", json.dumps(schema))
            + "\n\n"
            + self.headers["policy"]
            + "\n"
            + self.policy
            + "\n\n"
            + self.headers["evidence"]
            + "\n"
            + evidence
        )
        out = self._ask(f, prompt)
        raw = out.get("arguments")
        args: dict[str, Any] = dict(raw) if isinstance(raw, dict) else {}
        missing = [m for m in out.get("missing") or [] if isinstance(m, str)]
        missing += [r for r in schema.get("required", []) if r not in args and r not in missing]
        if missing:
            f.tries += 1
            if f.tries > 6:
                return self._reply(f, self.msg["offer_transfer"], "offer")
            return self._reply(
                f, self.msg["ask_missing"].format(missing=", ".join(missing)), "missing"
            )
        wrapped = {"agent_tool_name": action, "arguments": json.dumps(args)}
        try:
            validate_args(WRAPPER, wrapped)
        except ToolError as e:
            return self._reply(f, self.msg["ask_missing"].format(missing=e.message), "missing")
        f.args = args
        details = ", ".join(f"{k}: {v}" for k, v in args.items())
        text = self.msg["confirm"].format(action=self.msg["actions"][action], details=details)
        return self._reply(f, text, "confirm")

    def _results(self, thread: str, f: Flow, results: list[dict[str, Any]]) -> HostStep:
        got = {r.get("call_id"): r for r in results}
        hashes = {c["id"]: c["call_hash"] for c in f.pending}
        for cid, r in got.items():
            if cid in hashes and not r.get("unavailable"):
                f.confirmed[hashes[cid]] = f.confirmed.get(hashes[cid], 0) + 1
        merged = [
            got[cid]
            if cid in got
            else {"call_id": cid, "content": f.blocked.get(cid, ""), "error": True}
            for cid in f.order
        ] or results
        contents = [str(r.get("content", "")) for r in merged]
        stage = f.stage
        if stage == "lookup":
            record = parse_record(contents[-1]) if contents else None
            given = f.args.get("given", {})
            if record and len(matched_fields(given, record)) >= 2:
                f.record = record
                f.tries = 0
                return self._tools(f, thread, [("get_current_time", {})], "time")
            f.tries += 1
            if f.tries > 3:
                return self._reply(f, self.msg["offer_transfer"], "offer")
            return self._reply(f, self.msg["not_verified"], "verify")
        if stage == "time":
            m = TIME_RE.search(contents[-1] if contents else "")
            f.time = m.group(0) if m else f.time
            r = f.record or {}
            args = {
                "name": r.get("name", ""),
                "user_id": r.get("user_id", ""),
                "address": r.get("address", ""),
                "email": r.get("email", ""),
                "phone_number": r.get("phone_number", ""),
                "date_of_birth": r.get("date_of_birth", ""),
                "time_verified": f.time,
            }
            return self._tools(f, thread, [("log_verification", args)], "logged")
        if stage == "logged":
            return self._gather(thread, f)
        if stage == "gathered":
            f.evidence.extend(contents)
            f.tries = 0
            return self._fill(thread, f)
        if stage == "acted":
            last = contents[-1] if contents else ""
            err = parse_envelope(last) or map_bank_error(last)
            if err is not None:
                return self._reply(f, self.msg["failed"].format(result=err.message), "done")
            first_line = (
                last.strip().splitlines()[0] if last.strip() else "The request went through."
            )
            return self._reply(f, self.msg["done"].format(result=first_line), "done")
        if stage == "transfer":
            return self._reply(f, self.msg["transferred"], "done")
        return self._reply(f, self.msg["declined_transfer"], "done")

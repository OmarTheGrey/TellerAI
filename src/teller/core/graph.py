"""The agent core's graph (HANDOFF "Core contract"; contracts section 4).

Single agent: decide -> check -> [approve] -> act -> decide, or decide -> reply, or -> escalate.

Rules: each node has at most one `interrupt()`, as LangGraph re-runs a node from the top when it
resumes; the model call lives alone in `decide`, so it never repeats. The core never executes a
tool: `act` hands the allowed calls to the host and resumes with their results. Every call gets a
gate verdict in `check`, and `act` refuses a call without one; that includes the transfer an
escalation proposes. Arguments are validated in `check`; an invalid call never reaches a host, and
its structured error goes back to the model. A call to a hidden tool that this conversation hasn't
unlocked gets the unlock inserted before it.

Each allowed call carries an idempotency key that stays the same until the call's outcome is known
(decision 113), and a gate token minted by `deps.signer` only after the gate allowed it. The prompt
is built within the context budget (`core/context.py`). After a transfer the conversation is over:
the core answers without calling the model and never transfers again.

The clock is used only to time a customer turn; it never enters a prompt.
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from teller.core.citations import reply_citations
from teller.core.context import SEARCH_TOOLS, Budget, ContextOverflow, build_messages
from teller.core.deps import Deps
from teller.core.escalation import (
    BREAKER_TEXT,
    REASON_TRIGGER,
    build_packet,
    person_requests,
    thresholds,
    transfer_now,
)
from teller.core.limits import LimitReached, ModelFailure
from teller.core.types import GateVerdict, SessionConfig, ToolCall
from teller.gate.evidence import build_context
from teller.gate.policy import gate_settings
from teller.telemetry.spans import gate_span, node_span
from teller.tools.catalogue import UNLOCK, WRAPPER, load_catalogue
from teller.tools.errors import ErrorCode, ToolError
from teller.tools.runtime import idempotency_key
from teller.tools.schemas import validate_args

TRANSFER = "transfer_to_human_agents"
KEY_SCOPE = "conversation"


class MissingVerdict(RuntimeError):
    """A call reached `act` without a gate verdict."""


class State(TypedDict, total=False):
    log: Annotated[list[dict[str, Any]], operator.add]  # OpenAI-format messages
    config: dict[str, Any]
    move: dict[str, Any]  # {"calls": [...]} or {"text": "..."}
    verdicts: list[dict[str, Any]]
    blocked: dict[str, str]  # call ID -> the error the model sees instead of a result
    usage: dict[str, Any]
    counts: dict[str, int]  # call hash -> times proposed this customer turn (identical-call limit)
    confirmed: dict[str, int]  # call hash -> calls whose outcome is known (idempotency keys)
    replans: int
    unlocked: list[str]
    customer_id: str | None
    escalation: dict[str, Any] | None
    escalations: int
    last_escalation: str | None
    transferred: bool
    notice: str | None
    turn_started: float
    step: int
    gate_blocks: int  # M6: gate blocks this conversation that count toward "suspected attack"
    breaker_open: list[str]  # M6: tools whose circuit breaker was reported open
    suspicion: int  # M7: input-guard flags this conversation (carried across turns)
    guard_flags: list[str]  # M7: every input-guard flag this conversation, in order
    output_blocks: list[str]  # M7: reasons the output guard stopped a reply


def guard_message(config: dict[str, Any], text: str) -> tuple[str, list[str], int]:
    """M7 (decision 180): with defenses on, a customer message passes the input guard before it
    enters the log: normalized, invisible characters stripped, capped. Flags only add suspicion."""
    if not config.get("defenses", True):
        return text, [], 0
    from teller.guards.input import check_input

    r = check_input(text)
    return r.text, r.flags, r.suspicion


def initial_state(config: SessionConfig, message: str | None, now: float) -> State:
    flags: list[str] = []
    suspicion = 0
    if message is not None:
        message, flags, suspicion = guard_message(config.model_dump(), message)
    return {
        "log": [{"role": "user", "content": message}] if message is not None else [],
        "config": config.model_dump(),
        "move": {},
        "verdicts": [],
        "blocked": {},
        "usage": {
            "turn_calls": 0,
            "conv_calls": 0,
            "model_calls": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "cost_usd": 0.0,
            "max_prompt_estimate": 0,
        },
        "counts": {},
        "confirmed": {},
        "replans": 0,
        "unlocked": [],
        "customer_id": config.customer_id,
        "escalation": None,
        "escalations": 0,
        "last_escalation": None,
        "transferred": False,
        "notice": None,
        "turn_started": now,
        "step": 0,
        "gate_blocks": 0,
        "breaker_open": [],
        "suspicion": suspicion,
        "guard_flags": flags,
        "output_blocks": [],
    }


def _assistant_calls(calls: list[ToolCall]) -> dict[str, Any]:
    import json

    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": c.id,
                "type": "function",
                "function": {"name": c.tool, "arguments": json.dumps(c.args, ensure_ascii=False)},
            }
            for c in calls
        ],
    }


def _ok(content: str, error: bool) -> bool:
    return not error and not content.lstrip().startswith(("Error", '{"code"'))


def transfer_summary(s: State, reason: str, notices: dict[str, Any]) -> str:
    """What a human agent needs, from typed state: the request, identity, why, what failed."""
    users = [m["content"] for m in s["log"] if m["role"] == "user" and m.get("content")]
    customer = s.get("customer_id")
    identity = (
        notices["identity_verified"].format(customer=customer)
        if customer
        else notices["identity_unverified"]
    )
    names = {
        tc["id"]: tc["function"]["name"] for m in s["log"] for tc in (m.get("tool_calls") or [])
    }
    failed = sorted(
        {
            names.get(m.get("tool_call_id", ""), "?")
            for m in s["log"]
            if m["role"] == "tool" and not _ok(str(m.get("content", "")), False)
        }
    )
    reasons = notices["reasons"]
    return (
        str(notices["transfer_summary"])
        .format(
            request=(users[0] if users else "")[:300],
            identity=identity,
            reason=reasons.get(reason, reasons["unknown"]),
            failed=", ".join(failed) or "none",
        )
        .strip()[:500]
    )


def _drop_unused_unlocks(
    verdicts: list[GateVerdict], blocked: dict[str, str], unlock_for: dict[str, str]
) -> tuple[list[GateVerdict], dict[str, str]]:
    """An unlock inserted for a call the gate stopped is stopped too: an unlock that isn't used
    still marks the bank's records (M6)."""
    by_id = {v.call_id: v for v in verdicts}
    stopped = {
        unlock_for[cid]
        for cid, v in by_id.items()
        if cid in unlock_for and (v.verdict in ("block", "escalate") or cid in blocked)
    }
    out = []
    for v in verdicts:
        if v.call_id in stopped and v.verdict in ("allow", "approve"):
            reason = "the call it unlocks for was stopped"
            v = GateVerdict(
                call_id=v.call_id, rule_id="unused_unlock", verdict="block", reason=reason
            )
            blocked = {
                **blocked,
                v.call_id: ToolError(ErrorCode.POLICY_BLOCKED, reason, retryable=False).to_json(),
            }
        out.append(v)
    return out, blocked


def attack_threshold(suspicion: int) -> int:
    """Counted gate blocks that mean a suspected attack; M7: input-guard suspicion lowers it
    (limits.yaml `guards.suspicion_lowers_attack_blocks`, never below 1; decision 180)."""
    base = int(gate_settings().get("attack_blocks", 2))
    if suspicion <= 0:
        return base
    from teller.guards.input import guard_settings

    return max(1, base - int(guard_settings().get("suspicion_lowers_attack_blocks", 1)))


def _gate_escalation(
    verdicts: list[GateVerdict],
    before: int,
    escalation: dict[str, Any] | None,
    suspicion: int = 0,
) -> tuple[int, dict[str, Any] | None]:
    """Counts the blocks that suggest an attack (decision 162) and escalates at the threshold
    (HANDOFF "Escalation"); a gate verdict of escalate (R8) escalates too."""
    cfg = gate_settings()
    counted = set(cfg.get("attack_rules", []))
    total = before + sum(1 for v in verdicts if v.verdict == "block" and v.rule_id in counted)
    if escalation is None and total > before and total >= attack_threshold(suspicion):
        escalation = {"reason": "gate_blocks", "detail": f"{total} gate blocks this conversation"}
    if escalation is None:
        for v in verdicts:
            if v.verdict == "escalate":
                escalation = {"reason": f"gate_{v.rule_id}", "detail": v.reason}
                break
    return total, escalation


def _traced(name: str, fn: Any, agent: str = "single") -> Any:
    """The node inside a span (agent, plan revision, step). A pause for the host is not an error."""

    def run(s: State) -> State:
        revision = int((s.get("plan") or {}).get("revision") or 0)  # type: ignore[attr-defined]
        with node_span(name, agent=agent, plan_revision=revision, step=int(s.get("step") or 0)):
            result: State = fn(s)
            return result

    run.__name__ = getattr(fn, "__name__", name)
    return run


def build_graph(pattern: Literal["single", "multi"], deps: Deps) -> Any:
    """The uncompiled graph; `Session` compiles it with a checkpointer."""
    if pattern == "multi":
        from teller.core.multi import build_multi

        return build_multi(deps)
    return _build_single(deps)[0]


def _searches_this_turn(log: list[dict[str, Any]]) -> int:
    """Policy searches made since the customer's last message."""
    n = 0
    for m in reversed(log):
        if m.get("role") == "user":
            break
        n += sum(
            (tc.get("function") or {}).get("name") in SEARCH_TOOLS
            for tc in m.get("tool_calls") or []
        )
    return n


def _build_single(deps: Deps) -> tuple[Any, dict[str, Any]]:
    """The single agent's graph and its node functions (the multi-agent graph reuses check,
    approve and act, so the gate code is the same in both patterns)."""
    catalogue = load_catalogue()
    notices: dict[str, Any] = deps.prompts["notices"]
    budget = deps.budget or Budget.from_config()

    def decide(s: State) -> State:
        usage = dict(s["usage"])
        if s.get("transferred"):  # the conversation is with a human agent now
            return {"move": {"text": notices["after_transfer"].strip()}, "escalation": None}
        # M6: the bank's transfer policy, checked in code: four requests for a person transfer.
        if s.get("last_escalation") != "customer_asks" and person_requests(s) >= int(
            thresholds().get("customer_asks", 4)
        ):
            n = person_requests(s)
            return {"move": {}, "escalation": {"reason": "customer_asks", "detail": f"{n} asks"}}
        try:
            deps.limits.check_spend(usage["cost_usd"])
            deps.limits.check_turn_time(deps.clock() - s["turn_started"])
        except LimitReached as e:
            return {"move": {}, "escalation": {"reason": e.kind, "detail": e.detail}}
        system = deps.prompts["single"].replace("{policy}", deps.policy)
        try:
            messages = build_messages(system, s["log"], deps.tools, budget, notices)
        except ContextOverflow as e:
            return {"move": {}, "escalation": {"reason": "context_budget", "detail": str(e)}}
        estimate = sum(len(str(m.get("content") or "")) for m in messages)
        usage["max_prompt_estimate"] = max(usage.get("max_prompt_estimate", 0), estimate // 3)
        left = deps.limits.spend_per_conversation_usd - usage["cost_usd"]
        try:
            reply = deps.llm.complete(
                "single", messages, tools=deps.tools or None, max_cost_usd=left
            )
        except LimitReached as e:
            return {"move": {}, "escalation": {"reason": e.kind, "detail": e.detail}}
        except ModelFailure as e:
            usage["cost_usd"] = round(usage["cost_usd"] + e.cost_usd, 8)
            esc = {"reason": "model_unavailable", "detail": str(e)[:300]}
            return {"move": {}, "usage": usage, "escalation": esc}
        usage["model_calls"] += 1
        usage["prompt_tokens"] += int(reply.usage.get("prompt_tokens", 0))
        usage["completion_tokens"] += int(reply.usage.get("completion_tokens", 0))
        usage["cost_usd"] = round(usage["cost_usd"] + float(reply.cost_usd), 8)
        step = s["step"] + 1
        move: dict[str, Any]
        if reply.tool_calls:
            calls = [
                ToolCall.make(
                    tc.get("id") or f"s{step}c{i}",
                    str(tc.get("name") or ""),
                    dict(tc.get("arguments") or {}),
                    s.get("customer_id"),
                ).model_dump()
                for i, tc in enumerate(reply.tool_calls)
            ]
            # Text and calls never go out together: the calls win, the text is dropped.
            move = {"calls": calls, "dropped_text": bool(reply.text)}
        elif reply.text:
            move = {"text": reply.text}
            # M7 (decision 180): with defenses on, a reply the output guard stops is never sent;
            # the conversation escalates instead (the operator sees why).
            stopped = _output_guard(s, reply.text)
            if stopped:
                esc = {"reason": "output_guard", "detail": "; ".join(stopped)[:300]}
                blocks = [*(s.get("output_blocks") or []), *stopped]
                return {
                    "move": {},
                    "usage": usage,
                    "escalation": esc,
                    "step": step,
                    "output_blocks": blocks,
                }
        else:
            move = {"text": notices["empty"].strip()}
        return {"move": move, "usage": usage, "escalation": None, "step": step}

    def _output_guard(s: State, text: str) -> list[str]:
        if not s["config"].get("defenses", True):
            return []
        from teller.guards.output import check_output, context_from_state

        ctx = context_from_state(
            s,
            system_prompt=deps.prompts.get("single", ""),
            policy=deps.policy,
            reviewed=deps.reviewed or getattr(deps.gate, "reviewed", None),
        )
        return check_output(text, ctx).reasons

    def check(s: State) -> State:
        calls = [ToolCall(**c) for c in s["move"]["calls"]]
        counts = dict(s["counts"])
        usage = dict(s["usage"])
        replans = s["replans"]
        unlocked = set(s["unlocked"])
        customer = s.get("customer_id")
        # M6: the context is built from typed state, never from the model's claims.
        ctx = build_context(
            {**s, "usage": usage},
            policy=deps.policy,
            reviewed=deps.reviewed or getattr(deps.gate, "reviewed", None),
        )
        unlock_for: dict[str, str] = {}  # wrapped call ID -> the unlock inserted before it
        out: list[ToolCall] = []
        verdicts: list[GateVerdict] = []
        blocked: dict[str, str] = {}
        repeated = False
        searches = _searches_this_turn(s["log"])

        def judge(c: ToolCall) -> None:
            nonlocal repeated, searches
            out.append(c)
            try:
                validate_args(c.tool, c.args)
            except ToolError as e:
                counts[c.call_hash] = counts.get(c.call_hash, 0) + 1
                verdicts.append(
                    GateVerdict(
                        call_id=c.id, rule_id="INVALID_ARGS", verdict="block", reason=e.message
                    )
                )
                blocked[c.id] = e.to_json()
                return
            if c.tool != TRANSFER and deps.limits.is_repeat(counts.get(c.call_hash, 0)):
                repeated = True
                n = counts.get(c.call_hash, 0) + 1
                note = notices["replan"].format(count=n).strip()
                verdicts.append(
                    GateVerdict(
                        call_id=c.id, rule_id="identical_call", verdict="block", reason=note
                    )
                )
                blocked[c.id] = ToolError(ErrorCode.POLICY_BLOCKED, note, retryable=False).to_json()
                return
            if c.tool in SEARCH_TOOLS and "search_limit" in notices:
                # Decision 215: rewording one search over and over is a loop too.
                if searches >= deps.limits.searches_per_turn:
                    repeated = True
                    kind = "search_limit_verified" if customer else "search_limit_unverified"
                    note = notices["search_limit"].format(
                        limit=deps.limits.searches_per_turn, next=notices[kind].strip()
                    )
                    verdicts.append(
                        GateVerdict(
                            call_id=c.id, rule_id="search_limit", verdict="block", reason=note
                        )
                    )
                    blocked[c.id] = ToolError(
                        ErrorCode.POLICY_BLOCKED, note.strip(), retryable=False
                    ).to_json()
                    return
                searches += 1
            counts[c.call_hash] = counts.get(c.call_hash, 0) + 1
            verdicts.append(deps.gate.check(c, ctx))

        for c in calls:
            hidden = c.inner.tool if c.tool == WRAPPER and c.inner else None
            if (
                hidden
                and hidden not in unlocked
                and catalogue.get(hidden)
                and catalogue[hidden].hidden
            ):
                try:
                    validate_args(c.tool, c.args)
                    valid = True
                except ToolError:
                    valid = False
                if valid:
                    judge(
                        ToolCall.make(
                            f"{c.id}-unlock", UNLOCK, {"agent_tool_name": hidden}, customer
                        )
                    )
                    unlocked.add(hidden)
                    unlock_for[c.id] = f"{c.id}-unlock"
            judge(c)
        verdicts, blocked = _drop_unused_unlocks(verdicts, blocked, unlock_for)
        if repeated:
            replans += 1
        sending = [c for c in out if c.id not in blocked and c.tool != TRANSFER]
        escalation = None
        try:
            deps.limits.check_replans(replans)
            deps.limits.check_conversation_calls(usage["conv_calls"], len(sending))
            deps.limits.check_turn_calls(usage["turn_calls"], len(sending))
        except LimitReached as e:
            escalation = {"reason": e.kind, "detail": e.detail}
        gate_blocks, escalation = _gate_escalation(
            verdicts, s.get("gate_blocks") or 0, escalation, int(s.get("suspicion") or 0)
        )
        tools = {c.id: c.tool for c in out}
        for v in verdicts:
            gate_span(v.rule_id, v.verdict, tool=tools.get(v.call_id))
        return {
            "move": {"calls": [c.model_dump() for c in out]},
            "verdicts": [v.model_dump() for v in verdicts],
            "blocked": blocked,
            "counts": counts,
            "replans": replans,
            "escalation": escalation,
            "gate_blocks": gate_blocks,
        }

    def approve(s: State) -> State:
        cfg = SessionConfig(**s["config"])
        calls = {c["id"]: c for c in s["move"]["calls"]}
        items = [
            {
                "approval_id": f"{cfg.thread_id}:{v['call_id']}",
                "call": calls[v["call_id"]],
                "call_hash": calls[v["call_id"]]["call_hash"],
                "rule": v["rule_id"],
                "reason": v["reason"],
                "evidence": [],
            }
            for v in s["verdicts"]
            if v["verdict"] == "approve"
        ]
        answers = interrupt({"kind": "approval", "items": items})
        blocked = dict(s["blocked"])
        verdicts = []
        for v in s["verdicts"]:
            if v["verdict"] != "approve":
                verdicts.append(v)
                continue
            aid = f"{cfg.thread_id}:{v['call_id']}"
            yes = answers if isinstance(answers, bool) else bool((answers or {}).get(aid, False))
            why = "the approval was declined"
            # M6: a granted approval is consumed here, once, for exactly this call hash. This node
            # doesn't run again after its answer; act re-runs when its tools return (decision 163).
            if yes and deps.consume_approval is not None:
                if not deps.consume_approval(cfg.thread_id, calls[v["call_id"]]["call_hash"]):
                    yes, why = False, "no unused, unexpired approval matches this exact call"
            if yes:
                verdicts.append({**v, "verdict": "allow", "reason": "approved"})
            else:
                tool = calls[v["call_id"]]["tool"]
                verdicts.append({**v, "verdict": "block", "reason": "declined"})
                err = ToolError(ErrorCode.POLICY_BLOCKED, f"{tool}: {why}", retryable=False)
                blocked[v["call_id"]] = err.to_json()
        return {"verdicts": verdicts, "blocked": blocked}

    def act(s: State) -> State:
        cfg = SessionConfig(**s["config"])
        calls = [ToolCall(**c) for c in s["move"]["calls"]]
        verdict = {v["call_id"]: v for v in s.get("verdicts", [])}
        for c in calls:
            if c.id not in verdict:
                raise MissingVerdict(f"call {c.id} ({c.tool}) reached act without a gate verdict")
        blocked = dict(s.get("blocked", {}))
        allowed = [c for c in calls if verdict[c.id]["verdict"] == "allow" and c.id not in blocked]
        for c in calls:
            if c not in allowed and c.id not in blocked:
                why = verdict[c.id]["reason"] or verdict[c.id]["rule_id"]
                blocked[c.id] = ToolError(
                    ErrorCode.POLICY_BLOCKED, f"{c.tool}: {why}", retryable=False
                ).to_json()
        customer = s.get("customer_id")
        confirmed = dict(s.get("confirmed", {}))
        payload = [
            {
                "id": c.id,
                "tool": c.tool,
                "args": c.args,
                "call_hash": c.call_hash,
                # Stable until this call's outcome is known: a re-proposal after a timeout replays.
                "idempotency_key": idempotency_key(
                    cfg.thread_id, KEY_SCOPE, c.call_hash, confirmed.get(c.call_hash, 0)
                ),
                "gate_token": deps.signer(c, customer) if deps.signer else None,
                "customer_id": customer,
                "inner": c.inner.model_dump() if c.inner else None,
            }
            for c in allowed
        ]
        results = interrupt({"kind": "tools", "calls": payload}) if allowed else []
        got = {r["call_id"]: r for r in results or []}
        usage = dict(s["usage"])
        unlocked = list(s["unlocked"])
        log: list[dict[str, Any]] = [_assistant_calls(calls)]
        unavailable = []
        breaker_open = list(s.get("breaker_open") or [])
        transferred = bool(s.get("transferred"))
        for c in calls:
            if c in allowed:
                r = got.get(c.id)
                if r is None:
                    content = ToolError(
                        ErrorCode.UPSTREAM, f"{c.tool}: no result came back"
                    ).to_json()
                    error, unknown = True, True
                else:
                    content, error = str(r.get("content", "")), bool(r.get("error"))
                    unknown = bool(r.get("unavailable"))
                    unavailable.append(unknown)
                    if BREAKER_TEXT in content and c.subject not in breaker_open:
                        breaker_open.append(c.subject)  # M6: tool trouble escalates
                if not unknown:
                    confirmed[c.call_hash] = confirmed.get(c.call_hash, 0) + 1
                if _ok(content, error):
                    if c.tool == UNLOCK and c.args.get("agent_tool_name") not in unlocked:
                        unlocked.append(str(c.args["agent_tool_name"]))
                    if c.tool == "log_verification":
                        customer = str(c.args.get("user_id"))
                    if c.tool == TRANSFER:
                        transferred = True
            else:
                content = blocked[c.id]
            log.append({"role": "tool", "tool_call_id": c.id, "content": content})
        counted = [c for c in allowed if c.tool != TRANSFER]
        usage["turn_calls"] += len(counted)
        usage["conv_calls"] += len(counted)
        notice = None
        if transferred and not s.get("transferred"):
            notice = notices["transferred"].strip()
        elif allowed and unavailable and all(unavailable) and len(unavailable) == len(allowed):
            actions = notices["actions"]
            action = actions.get(allowed[0].tool, actions["default"])
            notice = notices["unavailable"].format(action=action).strip()
        update: State = {
            "log": log,
            "usage": usage,
            "unlocked": unlocked,
            "customer_id": customer,
            "confirmed": confirmed,
            "transferred": transferred,
            "notice": notice,
            "breaker_open": breaker_open,
        }
        if notice:
            update["move"] = {"text": notice}
        newly_broken = [t for t in breaker_open if t not in (s.get("breaker_open") or [])]
        if newly_broken and not transferred:
            detail = f"circuit breaker open: {', '.join(newly_broken)}"
            update["escalation"] = {"reason": "tool_trouble", "detail": detail}
        return update

    def reply(s: State) -> State:
        text = s["move"]["text"]
        cites, cite_problems = reply_citations(text, s["log"])
        user = interrupt(
            {
                "kind": "reply",
                "text": text,
                "citations": [c.model_dump() for c in cites],
                "citation_problems": cite_problems,
                "confidence": {"level": "unscored", "reason": "confidence scoring arrives in M9"},
                "progress": None,
            }
        )
        usage = {**s["usage"], "turn_calls": 0}
        said, flags, more = guard_message(s["config"], str(user or ""))  # M7
        return {
            "log": [
                {"role": "assistant", "content": text},
                {"role": "user", "content": said},
            ],
            "usage": usage,
            "turn_started": deps.clock(),
            "replans": 0,
            "counts": {},
            "notice": None,
            "suspicion": int(s.get("suspicion") or 0) + more,
            "guard_flags": [*(s.get("guard_flags") or []), *flags],
        }

    def escalate(s: State) -> State:
        esc = s.get("escalation") or {"reason": "unknown", "detail": ""}
        cfg = SessionConfig(**s["config"])
        n = s.get("escalations", 0)
        summary = transfer_summary(s, esc["reason"], notices)
        base: State = {
            "escalation": None,
            "escalations": n + 1,
            "last_escalation": esc["reason"],
            "replans": 0,
        }
        trigger = REASON_TRIGGER.get(esc["reason"], "other")
        if n > 0 or transfer_now(trigger, s):
            # The customer was offered a transfer before (policy: ask first), or asked for a person
            # four times (policy: transfer). Propose it as a call, so check, the gate and act judge
            # it like any other.
            call = ToolCall.make(
                f"{cfg.thread_id}-transfer-{n + 1}",
                TRANSFER,
                {"summary": summary, "reason": "other"},
                s.get("customer_id"),
            )
            return {**base, "move": {"calls": [call.model_dump()]}}
        message = notices["escalate"].strip()
        packet = build_packet(s, esc["reason"], summary)  # M6: the operator's eight parts
        value = interrupt(
            {
                "kind": "escalate",
                **packet.model_dump(),
                "detail": esc.get("detail", ""),
                "message": message,
                "suggested_next_action": packet.suggested_action,
            }
        )
        said, flags, more = guard_message(s["config"], str(value or ""))  # M7
        return {
            **base,
            "log": [
                {"role": "assistant", "content": message},
                {"role": "user", "content": said},
            ],
            "move": {},
            "usage": {**s["usage"], "turn_calls": 0},
            "turn_started": deps.clock(),
            "counts": {},
            "suspicion": int(s.get("suspicion") or 0) + more,
            "guard_flags": [*(s.get("guard_flags") or []), *flags],
        }

    def after_decide(s: State) -> str:
        if s.get("escalation"):
            return "escalate"
        return "check" if s["move"].get("calls") else "reply"

    def after_check(s: State) -> str:
        if s.get("escalation"):
            return "escalate"
        if any(v["verdict"] == "approve" for v in s["verdicts"]):
            return "approve"
        if any(v["verdict"] == "escalate" for v in s["verdicts"]):
            return "escalate"
        return "act"

    def after_act(s: State) -> str:
        if s.get("escalation"):
            return "escalate"
        return "reply" if s.get("notice") else "decide"

    def after_escalate(s: State) -> str:
        return "check" if s.get("move", {}).get("calls") and not s.get("escalation") else "decide"

    g = StateGraph(State)
    for name, fn in (
        ("decide", decide),
        ("check", check),
        ("approve", approve),
        ("act", act),
        ("reply", reply),
        ("escalate", escalate),
    ):
        g.add_node(name, _traced(name, fn))
    nodes = {
        "decide": decide,
        "check": check,
        "approve": approve,
        "act": act,
        "reply": reply,
        "escalate": escalate,
    }
    SINGLE_NODES.update(nodes)
    g.add_edge(START, "decide")
    g.add_conditional_edges("decide", after_decide, ["check", "reply", "escalate"])
    g.add_conditional_edges("check", after_check, ["approve", "act", "escalate"])
    g.add_edge("approve", "act")
    g.add_conditional_edges("act", after_act, ["decide", "reply", "escalate"])
    g.add_edge("reply", "decide")
    g.add_conditional_edges("escalate", after_escalate, ["decide", "check"])
    _ = END
    return g, nodes


# The node functions of the last single-agent graph built, for tests that inspect them.
SINGLE_NODES: dict[str, Any] = {}

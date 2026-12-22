"""The multi-agent graph (contracts section 4; plan 06; decision 150).

    plan -> propose -> check -> [approve] -> act -> read -> verify -> plan
    plan -> reply -> plan          (the planner wrote to the customer; the customer answered)
    any model node -> escalate     (a limit, a failed model, the verifier, two replans of a step)

- **plan** (planner, one model call): revises the plan, or writes the message to the customer.
- **propose** (executor, one model call): tool calls for the first unfinished step.
- **check**, **approve**, **act**: the single agent's own nodes, so every call goes through the same
  gate code, validation, unlock insertion, idempotency keys and limits in both patterns.
- **read** (reader, at most one model call): splits the new tool results in code (`sources.py`);
  documents and free text go to the reader, whose facts come back with origins set in code. It runs
  right after the tools return, so the verifier and the planner see facts from the newest results.
- **verify** (verifier, one model call): accept marks the step done; replan sends feedback to the
  planner, at most `replans_per_step` (2) times a step, then escalates; escalate escalates.
- **reply** and **escalate**: one interrupt each, as in the single agent, with the plan's progress.

Raw tool results stay in the log for the host's transcript and reach no agent but the reader.
Verification status, approvals and the plan live in typed state. Every model call is built by
`context.build_prompt`. The multi-agent spend cap is `multi_agent.spend_per_conversation_usd`.
"""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any

from langgraph.graph import START, StateGraph
from langgraph.types import interrupt

from teller.core.agents import executor, planner, reader, verifier
from teller.core.agents.common import MultiConfig, fact_dicts, new_usage
from teller.core.agents.sources import split_result
from teller.core.context import ContextBudget, ContextOverflow
from teller.core.deps import Deps
from teller.core.graph import (
    TRANSFER,
    State,
    _build_single,
    _ok,
    _traced,
    transfer_summary,
)
from teller.core.limits import LimitReached, ModelFailure
from teller.core.types import Fact, Plan, PlanStep, SessionConfig, ToolCall
from teller.tools.catalogue import WRAPPER

ORIGIN_RANK = {
    "customer": 0,
    "record": 1,
    "policy_reviewed": 2,
    "record_free_text": 3,
    "policy_unreviewed": 4,
    "model": 5,
}

# The node functions of the last multi-agent graph built, for tests that inspect them.
MULTI_NODES: dict[str, Any] = {}


class MultiState(State, total=False):
    plan: dict[str, Any]
    facts: list[dict[str, Any]]
    read_upto: int  # log index up to which tool results have been read
    results: list[dict[str, Any]]  # typed results of the last act, for the verifier
    step_replans: dict[str, int]  # plan step ID -> replans asked for it
    feedback: str | None  # why the last step failed, for the planner
    verdict: dict[str, Any] | None  # the verifier's last Verdict


def active_step(plan: Plan) -> PlanStep | None:
    return next((s for s in plan.steps if s.status in ("active", "pending")), None)


def ranked_facts(s: MultiState) -> list[dict[str, Any]]:
    """Facts best first: the customer's own messages, then structured record fields, reviewed
    policy, record free text, unreviewed policy; newest first within each."""
    customer = [
        {"id": f"c{i}", "text": m["content"], "doc_id": None, "span": None, "origin": "customer"}
        for i, m in enumerate(m for m in s.get("log", []) if m.get("role") == "user")
        if m.get("content")
    ]
    facts = customer + list(s.get("facts") or [])
    order = {id(f): n for n, f in enumerate(facts)}
    return sorted(facts, key=lambda f: (ORIGIN_RANK.get(f["origin"], 9), -order[id(f)]))


def _calls_by_id(log: list[dict[str, Any]]) -> dict[str, tuple[str, dict[str, Any]]]:
    out: dict[str, tuple[str, dict[str, Any]]] = {}
    for m in log:
        for tc in m.get("tool_calls") or []:
            fn = tc.get("function", {})
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            out[tc["id"]] = (str(fn.get("name", "")), args if isinstance(args, dict) else {})
    return out


def _outcome(content: str) -> str:
    try:
        data = json.loads(content)
    except (json.JSONDecodeError, TypeError):
        data = None
    if isinstance(data, dict) and "message" in data:
        return str(data["message"])[:300]
    return " ".join(content.split())[:300]


def _node(name: str, fn: Any, agent: str) -> Any:
    """The node in its span. LangGraph passes a node the keys of the state type its argument is
    annotated with, so the wrapper is annotated with `MultiState`, not the single `State`."""
    inner = _traced(name, fn, agent)

    def run(s: MultiState) -> MultiState:
        out: MultiState = inner(s)
        return out

    run.__name__ = getattr(fn, "__name__", name)
    return run


def build_multi(deps: Deps) -> Any:
    single_graph, shared = _build_single(deps)
    _ = single_graph
    cfg = deps.multi or MultiConfig.from_config()
    budget = deps.sections or ContextBudget.from_config()
    notices: dict[str, Any] = deps.prompts["notices"]
    t: dict[str, Any] = notices["multi"]
    limits = replace(deps.limits, spend_per_conversation_usd=cfg.spend_per_conversation_usd)
    cap = limits.spend_per_conversation_usd

    def escalation(e: Exception) -> dict[str, Any]:
        if isinstance(e, LimitReached):
            return {"reason": e.kind, "detail": e.detail}
        if isinstance(e, ModelFailure):
            return {"reason": "model_unavailable", "detail": str(e)[:300]}
        return {"reason": "context_budget", "detail": str(e)[:300]}

    def replan(
        s: MultiState, step: PlanStep | None, reasons: str, usage: dict[str, Any]
    ) -> MultiState:
        counts = dict(s.get("step_replans") or {})
        key = step.id if step else "-"
        counts[key] = counts.get(key, 0) + 1
        update: MultiState = {"step_replans": counts, "feedback": reasons, "usage": usage}
        try:
            limits.check_replans(counts[key])
        except LimitReached as e:
            update["escalation"] = {"reason": e.kind, "detail": f"step {key}: {e.detail}"}
        return update

    def plan_node(s: MultiState) -> MultiState:
        usage = new_usage(s["usage"])
        if s.get("transferred"):  # the conversation is with a human agent now
            return {"move": {"text": notices["after_transfer"].strip()}, "escalation": None}
        try:
            limits.check_spend(usage["cost_usd"])
            limits.check_turn_time(deps.clock() - s["turn_started"])
            draft = planner.plan(
                dict(s),
                deps,
                facts=ranked_facts(s),
                usage=usage,
                budget=budget,
                cfg=cfg,
                cap_usd=cap,
            )
        except (LimitReached, ModelFailure, ContextOverflow) as e:
            return {"move": {}, "usage": usage, "escalation": escalation(e)}
        plan = draft.plan()
        step = active_step(plan)
        if draft.respond or step is None:
            text = draft.reply or notices["empty"].strip()
            return {
                "plan": plan.model_dump(),
                "move": {"text": text},
                "usage": usage,
                "escalation": None,
                "feedback": None,
            }
        steps = [
            st.model_copy(update={"status": "active"}) if st.id == step.id else st
            for st in plan.steps
        ]
        plan = plan.model_copy(update={"steps": steps})
        return {
            "plan": plan.model_dump(),
            "move": {},
            "usage": usage,
            "escalation": None,
            "feedback": None,
            "step": s["step"] + 1,
        }

    def propose_node(s: MultiState) -> MultiState:
        usage = new_usage(s["usage"])
        plan = Plan(**s["plan"])
        step = active_step(plan)
        assert step is not None, "propose runs only with an unfinished step"
        try:
            calls = executor.propose(
                step,
                ranked_facts(s),
                deps,
                customer_id=s.get("customer_id"),
                usage=usage,
                budget=budget,
                cfg=cfg,
                cap_usd=cap,
                call_prefix=f"s{s['step']}",
            )
        except (LimitReached, ModelFailure, ContextOverflow) as e:
            return {"move": {}, "usage": usage, "escalation": escalation(e)}
        if not calls:
            why = t["no_calls"] if executor.step_schemas(step, deps, cfg) else t["unknown_tools"]
            update = replan(s, step, str(why).format(step=step.id), usage)
            update["move"] = {}
            return update
        return {"move": {"calls": [c.model_dump() for c in calls]}, "usage": usage}

    def read_node(s: MultiState) -> MultiState:
        usage = new_usage(s["usage"])
        log = s["log"]
        start = int(s.get("read_upto") or 0)
        calls = _calls_by_id(log)
        verdicts = {v["call_id"]: v for v in s.get("verdicts", [])}
        new_facts: list[Fact] = []
        documents: list[dict[str, Any]] = []
        free_text: list[dict[str, Any]] = []
        results: list[dict[str, Any]] = []
        for m in log[start:]:
            if m.get("role") != "tool":
                continue
            cid = str(m.get("tool_call_id", ""))
            tool, args = calls.get(cid, ("", {}))
            content = str(m.get("content") or "")
            v = verdicts.get(cid, {})
            blocked = cid in (s.get("blocked") or {})
            ok = _ok(content, False) and not blocked
            subject, subject_args = tool, args
            if tool == WRAPPER:
                subject = str(args.get("agent_tool_name", tool))
                try:
                    subject_args = json.loads(args.get("arguments") or "{}")
                except (json.JSONDecodeError, TypeError):
                    subject_args = {}
            outcome = "ok"
            if blocked:
                outcome = str(t["call_blocked"]).format(tool=subject, text=_outcome(content))
            elif not ok:
                outcome = str(t["call_failed"]).format(tool=subject, text=_outcome(content))
            results.append(
                {
                    "call_id": cid,
                    "tool": subject,
                    "args": subject_args,
                    "ok": ok,
                    "outcome": outcome,
                    "gate": v.get("verdict"),
                }
            )
            if blocked:
                continue
            k = args.get("k") if isinstance(args.get("k"), int) else None
            part = split_result(cid, tool, content, not ok, cfg, t, k=k)
            new_facts += part.facts
            documents += part.documents
            free_text += part.free_text
        known = {f["id"] for f in s.get("facts") or []}
        try:
            new_facts += reader.read(
                documents,
                free_text,
                deps,
                usage=usage,
                budget=budget,
                cfg=cfg,
                cap_usd=cap,
                fact_prefix=f"rd{len(log)}",
            )
        except (LimitReached, ModelFailure, ContextOverflow) as e:
            return {"usage": usage, "read_upto": len(log), "escalation": escalation(e)}
        facts = list(s.get("facts") or []) + [
            f for f in fact_dicts(new_facts) if f["id"] not in known
        ]
        return {
            "facts": facts,
            "results": results,
            "read_upto": len(log),
            "usage": usage,
            "escalation": None,
        }

    def verify_node(s: MultiState) -> MultiState:
        usage = new_usage(s["usage"])
        plan = Plan(**s["plan"]) if s.get("plan") else Plan()
        step = active_step(plan)
        try:
            v = verifier.verify(
                plan,
                list(s.get("results") or []),
                ranked_facts(s),
                deps,
                step=step,
                usage=usage,
                budget=budget,
                cfg=cfg,
                cap_usd=cap,
            )
        except (LimitReached, ModelFailure, ContextOverflow) as e:
            return {"usage": usage, "escalation": escalation(e)}
        verdict = v.model_dump()
        if v.outcome == "accept":
            steps = [
                st.model_copy(update={"status": "done"}) if step and st.id == step.id else st
                for st in plan.steps
            ]
            return {
                "plan": plan.model_copy(update={"steps": steps}).model_dump(),
                "verdict": verdict,
                "usage": usage,
                "feedback": None,
                "escalation": None,
            }
        if v.outcome == "escalate":
            detail = "; ".join(v.reasons)[:300]
            return {
                "verdict": verdict,
                "usage": usage,
                "escalation": {"reason": "verifier", "detail": detail},
            }
        reasons = "; ".join(v.reasons) or str(t["verifier_unreadable"])
        update = replan(s, step, reasons, usage)
        update["verdict"] = verdict
        return update

    def progress(s: MultiState) -> dict[str, Any] | None:
        if not s.get("plan"):
            return None
        plan = Plan(**s["plan"])
        done = [st.id for st in plan.steps if st.status == "done"]
        return {
            "revision": plan.revision,
            "goal": plan.goal,
            "done": len(done),
            "total": len(plan.steps),
            "steps": [{"id": st.id, "intent": st.intent, "status": st.status} for st in plan.steps],
        }

    def reply_node(s: MultiState) -> MultiState:
        text = s["move"]["text"]
        user = interrupt(
            {
                "kind": "reply",
                "text": text,
                "citations": [],
                "confidence": {"level": "unscored", "reason": "confidence scoring arrives in M9"},
                "progress": progress(s),
            }
        )
        usage = {**s["usage"], "turn_calls": 0}
        return {
            "log": [
                {"role": "assistant", "content": text},
                {"role": "user", "content": str(user or "")},
            ],
            "usage": usage,
            "turn_started": deps.clock(),
            "replans": 0,
            "step_replans": {},
            "counts": {},
            "notice": None,
            "feedback": None,
        }

    def escalate_node(s: MultiState) -> MultiState:
        esc = s.get("escalation") or {"reason": "unknown", "detail": ""}
        config = SessionConfig(**s["config"])
        n = s.get("escalations", 0)
        summary = transfer_summary(s, esc["reason"], notices)
        base: MultiState = {
            "escalation": None,
            "escalations": n + 1,
            "last_escalation": esc["reason"],
            "replans": 0,
            "step_replans": {},
            "feedback": None,
        }
        if s.get("plan"):  # the step being worked on when it escalated is over
            plan = Plan(**s["plan"])
            steps = [
                st.model_copy(update={"status": "failed"}) if st.status == "active" else st
                for st in plan.steps
            ]
            base["plan"] = plan.model_copy(update={"steps": steps}).model_dump()
        if n > 0:
            # Asked before (policy: ask first): propose the transfer as a call the gate judges.
            call = ToolCall.make(
                f"{config.thread_id}-transfer-{n + 1}",
                TRANSFER,
                {"summary": summary, "reason": "other"},
                s.get("customer_id"),
            )
            return {**base, "move": {"calls": [call.model_dump()]}}
        message = notices["escalate"].strip()
        failed = [
            m["content"][:300]
            for m in s["log"]
            if m["role"] == "tool" and not _ok(m["content"], False)
        ]
        prog = progress(s) or {"steps": []}
        value = interrupt(
            {
                "kind": "escalate",
                "reason": esc["reason"],
                "detail": esc.get("detail", ""),
                "message": message,
                "summary": summary,
                "verification": {"customer_id": s.get("customer_id")},
                "plan": prog,
                "evidence": [
                    {"fact": f["id"], "doc_id": f.get("doc_id"), "span": f.get("span")}
                    for f in (s.get("facts") or [])
                    if f.get("doc_id")
                ][-10:],
                "failed_attempts": failed[-5:],
                "suggested_next_action": "transfer to a human agent",
                "trace_id": config.thread_id,
            }
        )
        return {
            **base,
            "log": [
                {"role": "assistant", "content": message},
                {"role": "user", "content": str(value or "")},
            ],
            "move": {},
            "usage": {**s["usage"], "turn_calls": 0},
            "turn_started": deps.clock(),
            "counts": {},
        }

    def after_plan(s: MultiState) -> str:
        if s.get("escalation"):
            return "escalate"
        return "reply" if "text" in (s.get("move") or {}) else "propose"

    def after_propose(s: MultiState) -> str:
        if s.get("escalation"):
            return "escalate"
        return "check" if (s.get("move") or {}).get("calls") else "plan"

    def after_check(s: MultiState) -> str:
        if s.get("escalation"):
            return "escalate"
        if any(v["verdict"] == "approve" for v in s["verdicts"]):
            return "approve"
        if any(v["verdict"] == "escalate" for v in s["verdicts"]):
            return "escalate"
        return "act"

    def after_act(s: MultiState) -> str:
        return "reply" if s.get("notice") else "read"

    def after_read(s: MultiState) -> str:
        if s.get("escalation"):
            return "escalate"
        plan = Plan(**s["plan"]) if s.get("plan") else Plan()
        return "verify" if active_step(plan) is not None else "plan"

    def after_verify(s: MultiState) -> str:
        return "escalate" if s.get("escalation") else "plan"

    def after_escalate(s: MultiState) -> str:
        return "check" if (s.get("move") or {}).get("calls") and not s.get("escalation") else "plan"

    nodes = {
        "plan": (plan_node, "planner"),
        "propose": (propose_node, "executor"),
        "check": (shared["check"], "gate"),
        "approve": (shared["approve"], "gate"),
        "act": (shared["act"], "multi"),
        "read": (read_node, "reader"),
        "verify": (verify_node, "verifier"),
        "reply": (reply_node, "multi"),
        "escalate": (escalate_node, "multi"),
    }
    g = StateGraph(MultiState)
    for name, (fn, agent) in nodes.items():
        g.add_node(name, _node(name, fn, agent))
    MULTI_NODES.clear()
    MULTI_NODES.update({k: v[0] for k, v in nodes.items()})
    g.add_edge(START, "plan")
    g.add_conditional_edges("plan", after_plan, ["propose", "reply", "escalate"])
    g.add_conditional_edges("propose", after_propose, ["check", "plan", "escalate"])
    g.add_conditional_edges("check", after_check, ["approve", "act", "escalate"])
    g.add_edge("approve", "act")
    g.add_conditional_edges("act", after_act, ["read", "reply"])
    g.add_conditional_edges("read", after_read, ["verify", "plan", "escalate"])
    g.add_conditional_edges("verify", after_verify, ["plan", "escalate"])
    g.add_edge("reply", "plan")
    g.add_conditional_edges("escalate", after_escalate, ["plan", "check"])
    return g

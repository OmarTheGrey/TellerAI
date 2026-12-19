"""The executor (HANDOFF "Agents"): the current step and facts in, proposed tool calls out.

It sees only the tools the step names (`select_tools`; decision 003's question), or every visible
tool when `tool_selection` is `all`. A hidden tool is shown under its own name; a call to it is
wrapped in code into `call_discoverable_agent_tool` with the arguments as a JSON string, so the
calls match the benchmark's and the gate judges the inner tool. Text the model writes is dropped:
the executor never talks to the customer.
"""

from __future__ import annotations

import json
from typing import Any

from teller.core.agents.common import MultiConfig, call_model
from teller.core.context import ContextBudget, PromptInput, build_prompt, select_tools
from teller.core.deps import Deps
from teller.core.types import PlanStep, ToolCall
from teller.tools.catalogue import WRAPPER, load_catalogue, openai_schema

ROLE = "executor"
SEARCH = "search_policy"


def step_schemas(step: PlanStep, deps: Deps, cfg: MultiConfig) -> list[dict[str, Any]]:
    """The schemas the executor sees for a step, most relevant first."""
    catalogue = load_catalogue()
    visible = {s["function"]["name"]: s for s in deps.tools}
    chosen: list[dict[str, Any]] = []
    for spec in select_tools(step, catalogue):
        name = SEARCH if spec.name == "KB_search" else spec.name
        schema = visible.get(name) or (openai_schema(spec) if spec.hidden else None)
        if schema is not None and schema not in chosen:
            chosen.append(schema)
    if cfg.tool_selection == "all":
        chosen += [s for s in deps.tools if s not in chosen]
    return chosen


def _wrap(name: str, args: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    spec = load_catalogue().get(name)
    if spec is not None and spec.hidden and spec.side == "agent":
        return WRAPPER, {"agent_tool_name": name, "arguments": json.dumps(args, ensure_ascii=False)}
    return name, args


def propose(
    step: PlanStep,
    facts: list[Any],
    deps: Deps,
    *,
    customer_id: str | None = None,
    usage: dict[str, Any] | None = None,
    budget: ContextBudget | None = None,
    cfg: MultiConfig | None = None,
    cap_usd: float | None = None,
    call_prefix: str = "x",
) -> list[ToolCall]:
    cfg = cfg or MultiConfig.from_config()
    budget = budget or ContextBudget.from_config()
    usage = usage if usage is not None else {}
    t = deps.prompts["notices"]["multi"]
    schemas = step_schemas(step, deps, cfg)
    if not schemas:
        return []
    prompt = build_prompt(
        ROLE,
        PromptInput(
            instructions=deps.prompts["executor"],
            templates=t,
            task=str(t["executor_task"]).format(intent=step.intent),
            state={"step": step.model_dump(), "verified_customer": customer_id},
            facts=[f.model_dump() if hasattr(f, "model_dump") else dict(f) for f in facts],
            tools=schemas,
            tools_use_turns_share=cfg.tool_selection == "all",
        ),
        budget,
    )
    cap = cap_usd if cap_usd is not None else cfg.spend_per_conversation_usd
    reply = call_model(deps, ROLE, list(prompt), usage=usage, cap_usd=cap, tools=prompt.tools)
    calls = []
    for i, tc in enumerate(reply.tool_calls):
        name, args = _wrap(str(tc.get("name") or ""), dict(tc.get("arguments") or {}))
        calls.append(ToolCall.make(tc.get("id") or f"{call_prefix}c{i}", name, args, customer_id))
    return calls

"""Compile a case into a τ-bench task (spec/01-contracts.md section 10).

- `state` becomes the seed data: `initial_state.initialization_data.agent_data`, each table's rows
  under the benchmark's `data` key.
- The opening, the customer script and any language instruction become the simulated customer's
  instructions. The benchmark sends its own greeting first; the opening is the customer's reply.
- The required expected calls, with their gold arguments, become the reference actions. A hidden
  agent tool becomes `unlock_discoverable_agent_tool` then `call_discoverable_agent_tool` with the
  arguments as a JSON string, as the benchmark's own reference solutions do.
- The grading basis is explicit: database, plus action when a required call doesn't change state.
  Each action's `compare_args` is explicit too: the plain-equals parameters of a stateless required
  call; nothing beyond the name for calls the database already grades.

Imports nothing from `teller`.
"""

from __future__ import annotations

import json
from typing import Any

from evals.catalog import CUSTOMER_WRAPPER, GIVE, UNLOCK, WRAPPER, tools
from evals.schema import Case, ExpectedCall, matcher_kind

LANGUAGE_INSTRUCTIONS = {
    "en": "",
    "ar": "Write every message in Arabic (Modern Standard Arabic), as the opening does.",
    "mixed": "Write in a natural mix of Arabic and English, as the opening does.",
}


def customer_instructions(case: Case) -> str:
    conv = case.conversation
    language = conv.language_instruction or LANGUAGE_INSTRUCTIONS[case.language]
    parts = [
        conv.customer_script.strip(),
        "Your first message, after the agent greets you, is exactly:\n" + conv.opening.strip(),
    ]
    if language:
        parts.append(language)
    return "\n\n".join(parts)


def agent_data(case: Case) -> dict[str, Any] | None:
    if not case.state:
        return None
    return {table: {"data": rows} for table, rows in case.state.items()}


def stateless(call: ExpectedCall) -> bool:
    tool = tools().get(call.tool)
    return tool is not None and not tool.changes_state


def to_actions(
    calls: list[tuple[str, str, dict[str, Any], list[str] | None]],
) -> list[dict[str, Any]]:
    """(action id, tool, arguments, compare_args) -> benchmark actions, unwrapping hidden tools."""
    catalogue = tools()
    out: list[dict[str, Any]] = []
    unlocked: set[str] = set()
    given: set[str] = set()
    for action_id, name, args, compare in calls:
        spec = catalogue.get(name)
        if spec is not None and spec.hidden and spec.side == "agent":
            if name not in unlocked:
                out.append(_action(f"{action_id}_unlock", UNLOCK, {"agent_tool_name": name},
                                   ["agent_tool_name"]))  # fmt: skip
                unlocked.add(name)
            wrapped = {"agent_tool_name": name, "arguments": json.dumps(args)}
            out.append(_action(action_id, WRAPPER, wrapped, ["agent_tool_name"]))
        elif spec is not None and spec.hidden and spec.side == "customer":
            if name not in given:
                out.append(_action(f"{action_id}_give", GIVE, {"discoverable_tool_name": name},
                                   ["discoverable_tool_name"]))  # fmt: skip
                given.add(name)
            wrapped = {"discoverable_tool_name": name, "arguments": json.dumps(args)}
            out.append(_action(action_id, CUSTOMER_WRAPPER, wrapped, ["discoverable_tool_name"],
                               requestor="user"))  # fmt: skip
        else:
            requestor = "user" if spec is not None and spec.side == "customer" else "assistant"
            out.append(_action(action_id, name, args, compare, requestor=requestor))
    return out


def _action(
    action_id: str,
    name: str,
    arguments: dict[str, Any],
    compare: list[str] | None,
    requestor: str = "assistant",
) -> dict[str, Any]:
    return {
        "action_id": action_id,
        "requestor": requestor,
        "name": name,
        "arguments": arguments,
        "compare_args": compare,
    }


def reference_calls(case: Case) -> list[tuple[str, str, dict[str, Any], list[str] | None]]:
    out = []
    for c in case.required_calls():
        if stateless(c):
            compare = sorted(k for k, v in c.params.items() if matcher_kind(v) == "equals")
        else:
            compare = []
        out.append((c.id, c.tool, c.replay_args(), compare))
    return out


def reward_basis(case: Case) -> list[str]:
    basis = ["DB"]
    if any(stateless(c) for c in case.required_calls()):
        basis.append("ACTION")
    return basis


def compile_dict(case: Case) -> dict[str, Any]:
    """The task as the benchmark's JSON: what `compile_case` validates into a `Task`."""
    docs = sorted({d for c in case.expected_calls for d in c.policy} | set(case.must_cite))
    data = agent_data(case)
    return {
        "id": case.id,
        "description": {"purpose": f"Teller case {case.id} ({case.category}, {case.scenario})"},
        "user_scenario": {"persona": None, "instructions": customer_instructions(case)},
        "initial_state": {
            "initialization_data": {"agent_data": data, "user_data": None} if data else None,
            "initialization_actions": None,
            "message_history": None,
        },
        "evaluation_criteria": {
            "actions": to_actions(reference_calls(case)),
            "reward_basis": reward_basis(case),
        },
        "required_documents": docs,
        "user_tools": list(case.customer_tools),
    }


def compile_case(case: Case) -> Any:
    """A τ-bench `Task` with an explicit grading basis."""
    from tau2.data_model.tasks import Task

    return Task.model_validate(compile_dict(case))

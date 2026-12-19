"""Tool selection evidence without a model (plan 06 task 9; WP 5.9; decision record 003's question).

For every dev case, the tool schemas an executor call would carry with every visible tool shown
(`all`), against only the tools of the step (`selected`, `context.select_tools`). No model is
called and nothing is paid. `make tool-tokens` writes `results/orchestration/tokens.json`.

The steps of a case are made from its expected calls, the way the planner is told to plan them:
- one `search_policy` step first
- one step per expected call
- a `log_verification` step that also names the lookups and the clock it needs
  (`get_user_information_by_id`, `get_user_information_by_name`, `get_current_time`)

Tokens use the context budget's estimator (one per three characters of JSON, deliberately high),
so they compare with the 1,500-token tool share.
"""

from __future__ import annotations

import json
from pathlib import Path
from statistics import mean
from typing import Any

from evals.schema import Case
from teller.core.agents.common import MultiConfig
from teller.core.agents.executor import step_schemas
from teller.core.context import ContextBudget, estimate_tokens
from teller.core.deps import Deps
from teller.core.limits import Limits
from teller.core.types import PlanStep
from teller.gate.policy import AllowAllGate
from teller.prompts import load_prompts
from teller.tools.schemas import model_tool_schemas

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "orchestration" / "tokens.json"
VERIFY_NEEDS = ["get_user_information_by_id", "get_user_information_by_name", "get_current_time"]


def case_steps(case: Case) -> list[PlanStep]:
    steps = [PlanStep(id="s0", intent="search the policy", tools=["search_policy"])]
    for i, call in enumerate(case.expected_calls, start=1):
        tools = [*VERIFY_NEEDS, call.tool] if call.tool == "log_verification" else [call.tool]
        steps.append(
            PlanStep(id=f"s{i}", intent=call.id, tools=tools, justified_by=list(call.policy))
        )
    return steps


def _deps() -> Deps:
    return Deps(
        llm=None,  # type: ignore[arg-type]
        gate=AllowAllGate(),
        limits=Limits.from_config(),
        prompts=load_prompts("v003"),
        tools=model_tool_schemas(),
    )


def compute(cases: list[Case]) -> dict[str, Any]:
    deps = _deps()
    step_cfg = MultiConfig.from_config(tool_selection="step")
    all_tokens = estimate_tokens(deps.tools)
    share = ContextBudget.from_config().tool_schemas
    rows = []
    for case in cases:
        steps = case_steps(case)
        selected = [estimate_tokens(step_schemas(s, deps, step_cfg)) for s in steps]
        hidden_shown = sorted(
            {
                sch["function"]["name"]
                for s in steps
                for sch in step_schemas(s, deps, step_cfg)
                if sch not in deps.tools
            }
        )
        rows.append(
            {
                "case_id": case.id,
                "steps": len(steps),
                "all_tokens_per_call": all_tokens,
                "selected_tokens_per_call": round(mean(selected), 1),
                "selected_tokens_max": max(selected),
                "all_tokens_total": all_tokens * len(steps),
                "selected_tokens_total": sum(selected),
                "hidden_tools_shown_directly": hidden_shown,
            }
        )
    total_all = sum(r["all_tokens_total"] for r in rows)
    total_sel = sum(r["selected_tokens_total"] for r in rows)
    return {
        "method": (
            "Estimated tokens (one per three characters of JSON) of the tool schemas on each "
            "executor call: every visible tool versus the step's tools (evals/tool_tokens.py)."
        ),
        "model_called": False,
        "tool_share": share,
        "visible_tools": len(deps.tools),
        "all_tokens_per_call": all_tokens,
        "all_over_share": all_tokens > share,
        "cases": rows,
        "summary": {
            "cases": len(rows),
            "executor_calls": sum(r["steps"] for r in rows),
            "all_tokens_total": total_all,
            "selected_tokens_total": total_sel,
            "selected_fraction": round(total_sel / total_all, 4) if total_all else None,
            "selected_tokens_per_call_mean": round(
                mean(r["selected_tokens_per_call"] for r in rows), 1
            )
            if rows
            else None,
            "selected_tokens_max": max((r["selected_tokens_max"] for r in rows), default=0),
        },
    }


def main() -> int:
    from evals.runner import dev_cases

    data = compute(dev_cases())
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
    )
    s = data["summary"]
    sel = s["selected_tokens_per_call_mean"]
    print(
        f"tool-tokens: {s['cases']} cases, {s['executor_calls']} executor calls; all tools "
        f"{data['all_tokens_per_call']} tokens a call, selected {sel} on average "
        f"({s['selected_fraction']:.1%} of all); {OUT.relative_to(ROOT)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

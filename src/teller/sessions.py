"""A `Session` for either pattern, wired with the real model client (hosts, runner, simulator).

- `single`: exactly `baselines.single.single_agent_session` (prompt v001), so its requests stay
  byte-identical and the M3 traffic recording keeps replaying.
- `multi`: the four agents with the prompt version in `limits.yaml` `multi_agent.prompt_version`.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from teller.config import Settings
from teller.core.agents.common import MultiConfig
from teller.core.context import ContextBudget
from teller.core.deps import Deps
from teller.core.session import Session
from teller.gate.policy import AllowAllGate
from teller.prompts import load_prompts
from teller.tools.schemas import model_tool_schemas


def multi_agent_session(
    policy: str,
    *,
    settings: Settings | None = None,
    llm: Any = None,
    gate: Any = None,
    signer: Any = None,
    multi: MultiConfig | None = None,
    checkpointer: Any = None,
    lessons: Any = None,
) -> Session:
    """`lessons` (M8): the planner's lessons and exemplars for a request (`MemoryProvider`)."""
    settings = settings or Settings()
    # The mode's window (decision 215): the text sizes, whatever version or arm the caller chose.
    sizes: dict[str, Any] = dict(settings.multi_sizes())
    multi = replace(multi or MultiConfig.from_config(), **sizes)
    if llm is None:
        from teller.llm import LiteLLMClient

        llm = LiteLLMClient(settings)
    deps = Deps(
        llm=llm,
        gate=gate or AllowAllGate(),
        limits=settings.limits,
        prompts=load_prompts(multi.prompt_version),
        tools=model_tool_schemas(),
        policy=policy,
        signer=signer,
        multi=multi,
        sections=ContextBudget.from_config(changes=settings.context_window()),
        lessons=lessons,
    )
    return Session(deps, checkpointer=checkpointer, pattern="multi")


def agent_session(pattern: str, policy: str, **kw: Any) -> Session:
    if pattern == "multi":
        return multi_agent_session(policy, **kw)
    from teller.baselines.single import single_agent_session

    kw.pop("multi", None)
    checkpointer = kw.pop("checkpointer", None)
    session = single_agent_session(policy, **kw)
    if checkpointer is not None:
        session = Session(session.deps, checkpointer=checkpointer)
    return session

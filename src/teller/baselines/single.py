"""The single-agent baseline (HANDOFF "Baselines"): one model, all tools, no planner or verifier.

It is the agent core's single pattern with the allow-all gate (defenses off, as the M1 baseline may
run) and the released prompt `prompts/v000/single.md`.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from teller.config import Settings
from teller.core.context import Budget
from teller.core.deps import Deps
from teller.core.session import Session
from teller.gate.policy import AllowAllGate
from teller.prompts import load_prompts
from teller.tools.schemas import model_tool_schemas

PROMPT_VERSION = "v001"  # the recorded runs' version; live runs take limits.yaml single_agent


def single_agent_session(
    policy: str,
    *,
    settings: Settings | None = None,
    llm: Any = None,
    gate: Any = None,
    signer: Any = None,
) -> Session:
    settings = settings or Settings()
    if llm is None:
        from teller.llm import LiteLLMClient

        llm = LiteLLMClient(settings)
    cfg = settings.single_agent()  # decision 212: by model mode
    deps = Deps(
        llm=llm,
        gate=gate or AllowAllGate(),
        limits=settings.limits,
        prompts=load_prompts(cfg["prompt_version"]),
        tools=model_tool_schemas(),
        policy=policy,
        signer=signer,
    )
    if cfg["evidence"] != "titles":
        deps.budget = replace(Budget.from_config(), evidence=cfg["evidence"])
    if settings.model_mode == "recorded":
        # A replay reproduces a live run's decisions: the turn-time limit must not trip on a slow
        # machine where the live run didn't (decision 139). The clock only times turns.
        deps.clock = _still_clock
    return Session(deps)


def _still_clock() -> float:
    return 0.0

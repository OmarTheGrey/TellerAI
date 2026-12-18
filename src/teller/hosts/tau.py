"""The benchmark host (contracts section 5): Teller as a τ-bench `HalfDuplexAgent`.

- `tools`: the calls go back to the benchmark as one reply; the benchmark runs them and its results
  resume the core, passed through untouched. `search_policy` becomes the benchmark's `KB_search`.
- `approval`: answered at once from the run's setting, all granted or all declined.
- `reply`: the text goes back as the reply. A reply never carries text and tool calls together.
- `escalate`: the first time, say plainly what can't be done and offer a transfer (policy: ask the
  customer first); when it happens again, call `transfer_to_human_agents`.
- Every reply carries its `cost` (the model spend since the previous reply), or the benchmark would
  record the agent's cost as empty.

`register()` adds the factories `teller` (single agent) and `teller_workflow` (fixed workflow) to
the benchmark's registry, once per process; registering twice raises in τ-bench, so it checks first.
"""

from __future__ import annotations

import itertools
import threading
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, Field
from tau2.agent.base_agent import HalfDuplexAgent
from tau2.data_model.message import (
    AssistantMessage,
    MultiToolMessage,
    ToolMessage,
    UserMessage,
)
from tau2.data_model.message import ToolCall as TauToolCall

from teller.core.types import HostStep, SessionConfig
from teller.hosts.loop import Steps, auto_approval
from teller.tools.schemas import SEARCH_POLICY

AGENT_NAME = "teller"
WORKFLOW_NAME = "teller_workflow"
TRANSFER = "transfer_to_human_agents"
_threads = itertools.count(1)
_lock = threading.Lock()


class TauState(BaseModel):
    thread_id: str
    started: bool = False
    awaiting: str = ""  # "", "escalate" (a customer answer to an offer) or "transfer"
    cost_reported: float = 0.0
    tokens_reported: dict[str, int] = Field(default_factory=dict)
    transfer_call: dict[str, Any] | None = None


def _to_benchmark_call(call: dict[str, Any]) -> TauToolCall:
    if call["tool"] == SEARCH_POLICY:
        return TauToolCall(
            id=call["id"], name="KB_search", arguments={"query": call["args"]["query"]}
        )
    return TauToolCall(id=call["id"], name=call["tool"], arguments=call["args"])


class TellerTauAgent(HalfDuplexAgent[TauState]):  # type: ignore[misc]
    """Drives a `Steps` object (the core's Session or the fixed workflow) inside τ-bench."""

    def __init__(
        self,
        tools: list[Any],
        domain_policy: str,
        *,
        steps: Steps,
        approvals: str = "grant_all",
        defenses: bool = False,
        prompt_version: str = "v000",
        thread_prefix: str = "tau",
        **_: Any,
    ) -> None:
        super().__init__(tools=tools, domain_policy=domain_policy)
        self.steps = steps
        self.approvals = approvals
        self.defenses = defenses
        self.prompt_version = prompt_version
        self.thread_prefix = thread_prefix

    def get_init_state(self, message_history: list[Any] | None = None) -> TauState:
        with _lock:
            n = next(_threads)
        return TauState(thread_id=f"{self.thread_prefix}-{n}")

    def _config(self, state: TauState) -> SessionConfig:
        return SessionConfig(
            thread_id=state.thread_id,
            approvals=self.approvals,  # type: ignore[arg-type]
            defenses=self.defenses,
            prompt_version=self.prompt_version,
        )

    def _advance(self, message: Any, state: TauState) -> HostStep:
        if message is None or isinstance(message, UserMessage):
            text = None if message is None else (message.content or "")
            if not state.started:
                state.started = True
                return self.steps.start(text, self._config(state))
            state.awaiting = ""
            return self.steps.resume(state.thread_id, text or "")
        tool_messages = (
            message.tool_messages if isinstance(message, MultiToolMessage) else [message]
        )
        if state.awaiting == "transfer":
            state.awaiting = ""
            tm: ToolMessage = tool_messages[0]
            call = state.transfer_call or {}
            return self.steps.resume(
                state.thread_id, {"transfer": {**call, "content": tm.content or ""}}
            )
        results = [
            {
                "call_id": tm.id,
                "content": tm.content if tm.content is not None else "",
                "error": bool(tm.error),
            }
            for tm in tool_messages
        ]
        return self.steps.resume(state.thread_id, results)

    def generate_next_message(
        self, message: Any, state: TauState
    ) -> tuple[AssistantMessage, TauState]:
        step = self._advance(message, state)
        while step.kind == "approval":
            step = self.steps.resume(state.thread_id, auto_approval(step, self.approvals))
        if step.kind == "tools":
            reply = AssistantMessage(
                role="assistant", tool_calls=[_to_benchmark_call(c) for c in step.payload["calls"]]
            )
        elif step.kind == "reply":
            reply = AssistantMessage(role="assistant", content=step.payload["text"])
        else:  # escalate
            if not step.payload.get("asked_before"):
                state.awaiting = "escalate"
                reply = AssistantMessage(role="assistant", content=step.payload["message"])
            else:
                state.awaiting = "transfer"
                args = {
                    "summary": (step.payload.get("summary") or step.payload["reason"])[:500],
                    "reason": "other",
                }
                call_id = f"{state.thread_id}-transfer-{step.usage.get('model_calls', 0)}"
                state.transfer_call = {"id": call_id, "args": args}
                reply = AssistantMessage(
                    role="assistant",
                    tool_calls=[TauToolCall(id=call_id, name=TRANSFER, arguments=args)],
                )
        self._set_cost(reply, step, state)
        return reply, state

    @staticmethod
    def _set_cost(reply: AssistantMessage, step: HostStep, state: TauState) -> None:
        total = float(step.usage.get("cost_usd", 0.0))
        reply.cost = round(max(total - state.cost_reported, 0.0), 10)
        state.cost_reported = total
        usage = {}
        for k in ("prompt_tokens", "completion_tokens"):
            now = int(step.usage.get(k, 0))
            usage[k] = now - state.tokens_reported.get(k, 0)
            state.tokens_reported[k] = now
        reply.usage = usage


# ---------------------------------------------------------------------------------------------
# Factories and registration
# ---------------------------------------------------------------------------------------------

StepsFactory = Callable[[str], Steps]
_steps_factories: dict[str, StepsFactory] = {}


def set_steps_factory(name: str, factory: StepsFactory) -> None:
    """Tests and the pilot choose what drives each registered agent (e.g. a scripted model)."""
    _steps_factories[name] = factory


def _default_single(policy: str) -> Steps:
    from teller.baselines.single import single_agent_session

    return single_agent_session(policy)


def _default_workflow(policy: str) -> Steps:
    from teller.baselines.workflow import WorkflowAgent

    return WorkflowAgent.default(policy)


def create_teller_agent(tools: list[Any], domain_policy: str, **kwargs: Any) -> TellerTauAgent:
    """Factory for "teller"; τ-bench passes extra keyword arguments (llm, task, ...): accepted."""
    steps = _steps_factories.get(AGENT_NAME, _default_single)(domain_policy)
    return TellerTauAgent(tools, domain_policy, steps=steps, thread_prefix="tau-single")


def create_workflow_agent(tools: list[Any], domain_policy: str, **kwargs: Any) -> TellerTauAgent:
    steps = _steps_factories.get(WORKFLOW_NAME, _default_workflow)(domain_policy)
    return TellerTauAgent(tools, domain_policy, steps=steps, thread_prefix="tau-workflow")


def register() -> None:
    """Idempotent, and needed again in every worker process."""
    from tau2.registry import registry

    with _lock:
        if registry.get_agent_factory(AGENT_NAME) is None:
            registry.register_agent_factory(create_teller_agent, AGENT_NAME)
        if registry.get_agent_factory(WORKFLOW_NAME) is None:
            registry.register_agent_factory(create_workflow_agent, WORKFLOW_NAME)

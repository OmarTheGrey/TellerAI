"""The benchmark host (contracts section 5): Teller as a τ-bench `HalfDuplexAgent`.

- `tools`: the calls go back to the benchmark as one reply; the benchmark runs them and its results
  resume the core, passed through untouched. `search_policy` is answered here, with Teller's own
  retriever over the same 698 documents, and never reaches the benchmark (M4; contracts section 5);
  the searches ride on the next reply's raw_data as `teller_search`. Under a pre-M4 profile
  (`set_retriever("bm25 (KB_search)")`, the default until a run sets one) it still becomes the
  benchmark's `KB_search`, so old recordings replay.
- `approval`: answered at once from the run's setting, all granted or all declined.
- `reply`: the text goes back as the reply. A reply never carries text and tool calls together.
- `escalate`: say plainly what can't be done and offer a transfer (policy: ask the customer
  first). A second escalation makes the core propose `transfer_to_human_agents` as an ordinary
  call, judged by its gate (decision 113). The escalation reason rides on the reply's raw_data.
- Every reply carries its `cost` (the model spend since the previous reply), or the benchmark would
  record the agent's cost as empty.

`register()` adds the factories `teller` (single agent), `teller_multi` (the four agents) and
`teller_workflow` (fixed workflow) to the benchmark's registry, once per process; registering twice
raises in τ-bench, so it checks first.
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
from teller.guards.redact import redact
from teller.hosts import benchmark_order
from teller.hosts.loop import Steps, auto_approval
from teller.knowledge.search import (
    KB_SEARCH,
    kb_documents,
    retriever_from_profile,
    search_policy,
    with_product_pages,
)
from teller.telemetry import spans
from teller.telemetry.setup import session_attrs
from teller.tools.schemas import SEARCH_POLICY

benchmark_order.apply()  # the same document order on every machine (decision 140)

AGENT_NAME = "teller"
WORKFLOW_NAME = "teller_workflow"
MULTI_NAME = "teller_multi"
TRANSFER = "transfer_to_human_agents"
_threads = itertools.count(1)
_lock = threading.Lock()


class TauState(BaseModel):
    thread_id: str
    started: bool = False
    cost_reported: float = 0.0
    tokens_reported: dict[str, int] = Field(default_factory=dict)
    # Host-answered searches (M4): results waiting for the benchmark's results of the same step,
    # and the searches made since the last reply, which ride on that reply's raw_data.
    pending: list[dict[str, Any]] = Field(default_factory=list)
    searches: list[dict[str, Any]] = Field(default_factory=list)
    # Decision 218: the KB_search queries now with the benchmark, by call ID, and the products whose
    # pages this conversation already has.
    queries: dict[str, str] = Field(default_factory=dict)
    products: set[str] = Field(default_factory=set)


# (query, k) -> the search_policy answer as text. None: the benchmark's KB_search answers.
HostSearch = Callable[[str, int], str]


def drain_gate_log(steps: Any) -> list[dict[str, str]]:
    """New gate verdicts since the last reply, when the steps' gate records them (RecordingGate).
    They ride on the reply's raw_data, which no model sees, so the runner can write them."""
    deps = getattr(steps, "deps", None)
    gate = getattr(steps, "gate", None) or getattr(deps, "gate", None)
    log = getattr(gate, "log", None)
    if not isinstance(log, list) or not log:
        return []
    out = list(log)
    log.clear()
    return out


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
        prompt_version: str = "v001",
        thread_prefix: str = "tau",
        search: HostSearch | None = None,
        retriever: str = "",
        product_pages: bool = False,
        **_: Any,
    ) -> None:
        super().__init__(tools=tools, domain_policy=domain_policy)
        self.steps = steps
        self.approvals = approvals
        self.defenses = defenses
        self.prompt_version = prompt_version
        self.thread_prefix = thread_prefix
        self.search = search
        self.retriever = retriever
        self.product_pages = product_pages
        self._turns: dict[str, spans.Turn] = {}

    def get_init_state(self, message_history: list[Any] | None = None) -> TauState:
        with _lock:
            n = next(_threads)
        return TauState(thread_id=f"{self.thread_prefix}-{n}")

    def _config(self, state: TauState) -> SessionConfig:
        return SessionConfig(
            thread_id=state.thread_id,
            pattern="multi" if getattr(self.steps, "pattern", "single") == "multi" else "single",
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
            return self.steps.resume(state.thread_id, text or "")
        tool_messages: list[ToolMessage] = (
            message.tool_messages if isinstance(message, MultiToolMessage) else [message]
        )
        results = [
            {
                "call_id": tm.id,
                "content": self._documents(tm, state),
                "error": bool(tm.error),
            }
            for tm in tool_messages
        ]
        results, state.pending = [*state.pending, *results], []
        return self.steps.resume(state.thread_id, results)

    def _documents(self, tm: ToolMessage, state: TauState) -> str:
        """A tool result as the core gets it. For a KB_search with product pages on (decision 218):
        every document returned, each one whole, then the pages of the product the query names. The
        pages ride on the next reply's raw_data, as host-answered searches do."""
        content = tm.content if tm.content is not None else ""
        asked = state.queries.pop(tm.id, None)
        if asked is None or tm.error:
            return content
        import json

        found = kb_documents(content)
        if not found:
            return content
        docs = with_product_pages(asked, found, state.products)
        state.searches.append({"query": asked, "k": len(found), "retriever": "product_pages",
                               "doc_ids": [d["id"] for d in docs]})  # fmt: skip
        return json.dumps(docs, ensure_ascii=False)

    def _answer_search(self, call: dict[str, Any], state: TauState) -> dict[str, Any]:
        """Run one search_policy call here (M4): the benchmark never sees it."""
        assert self.search is not None
        import json
        import time

        args = call.get("args") or {}
        query, k = str(args.get("query", "")), int(args.get("k") or _default_k())
        with spans.tool_span(SEARCH_POLICY, context=spans.current_turn_context()) as span:
            started = time.monotonic()
            try:
                content, error, code = self.search(query, k), False, "ok"
            except Exception as e:  # a broken index must not end the conversation
                from teller.tools.errors import ErrorCode, ToolError

                err = ToolError(ErrorCode.UPSTREAM, f"search_policy: {type(e).__name__}: {e}")
                content, error, code = err.to_json(), True, "error"
            spans.record_tool(span, tool=SEARCH_POLICY, code=code,
                              latency_s=time.monotonic() - started)  # fmt: skip
        try:
            ids = [str(d["id"]) for d in json.loads(content)] if not error else []
        except (ValueError, TypeError, KeyError):
            ids = []
        state.searches.append({"query": query, "k": k, "retriever": self.retriever,
                               "doc_ids": ids})  # fmt: skip
        return {"call_id": call["id"], "content": content, "error": error}

    def _host_searches(self, step: HostStep, state: TauState) -> HostStep:
        """Answer the step's search_policy calls here. If nothing else is left in the step, resume
        the core at once; otherwise keep the answers until the benchmark's results arrive."""
        while step.kind == "tools" and self.search is not None:
            calls = step.payload["calls"]
            local = [c for c in calls if c["tool"] == SEARCH_POLICY]
            if not local:
                break
            answered = [self._answer_search(c, state) for c in local]
            rest = [c for c in calls if c["tool"] != SEARCH_POLICY]
            if rest:
                state.pending = answered
                return step.model_copy(update={"payload": {**step.payload, "calls": rest}})
            step = self.steps.resume(state.thread_id, answered)
            while step.kind == "approval":
                step = self.steps.resume(state.thread_id, auto_approval(step, self.approvals))
        return step

    def generate_next_message(
        self, message: Any, state: TauState
    ) -> tuple[AssistantMessage, TauState]:
        """One customer turn is one trace: a customer message opens it, and the agent's answer
        or escalation ends it. Tool results in between continue the same turn."""
        turn = self._turns.get(state.thread_id)
        if message is None or isinstance(message, UserMessage) or turn is None:
            if turn is not None:
                turn.end("interrupted")
            turn = self._turns[state.thread_id] = spans.start_turn(state.thread_id)
        with (
            session_attrs(defenses=self.defenses, prompt_version=self.prompt_version),
            turn.attached(),
        ):
            reply, step = self._generate(message, state)
        if step.kind == "escalate":
            spans.escalation(str(step.payload.get("reason", "unknown")))
        if step.kind != "tools":
            turn.end(step.kind)
            self._turns.pop(state.thread_id, None)
        return reply, state

    def _generate(self, message: Any, state: TauState) -> tuple[AssistantMessage, HostStep]:
        step = self._advance(message, state)
        while step.kind == "approval":
            step = self.steps.resume(state.thread_id, auto_approval(step, self.approvals))
        step = self._host_searches(step, state)
        if step.kind == "tools":
            if self.product_pages:
                for c in step.payload["calls"]:
                    if c["tool"] == SEARCH_POLICY:
                        state.queries[c["id"]] = str(c["args"]["query"])
            reply = AssistantMessage(
                role="assistant", tool_calls=[_to_benchmark_call(c) for c in step.payload["calls"]]
            )
        elif step.kind == "reply":
            reply = AssistantMessage(role="assistant", content=step.payload["text"])
        else:
            # Escalate: say plainly that it can't be done and offer a transfer. If the core
            # escalates again it proposes transfer_to_human_agents itself, through its gate.
            reply = AssistantMessage(
                role="assistant",
                content=step.payload["message"],
                raw_data={
                    "teller": {
                        "escalation": step.payload["reason"],
                        "escalation_detail": redact(str(step.payload.get("detail") or ""))[:300],
                    }
                },
            )
        self._set_cost(reply, step, state)
        by_role = step.usage.get("by_role")
        if by_role:  # the multi-agent's spend per role, for the runner; no model sees raw_data
            reply.raw_data = {**(reply.raw_data or {}), "teller_usage": by_role}
        verdicts = drain_gate_log(self.steps)
        if verdicts:
            reply.raw_data = {**(reply.raw_data or {}), "teller_gate": verdicts}
        if state.searches:  # no model sees raw_data; the citation checks read it (decision 143)
            reply.raw_data = {**(reply.raw_data or {}), "teller_search": list(state.searches)}
            state.searches.clear()
        return reply, step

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
# How the benchmark agent runs its sessions (M6): the runner sets defenses on for the gate rerun.
_run_options: dict[str, Any] = {
    "defenses": False, "approvals": "grant_all", "product_pages": False,
}  # fmt: skip


def set_run_options(
    *, defenses: bool = False, approvals: str = "grant_all", product_pages: bool = False
) -> None:
    _run_options.update(defenses=defenses, approvals=approvals, product_pages=product_pages)


# Which retriever answers search_policy in agents created from now on, and the settings (model mode,
# endpoint) its model calls use (set_retriever).
_retriever: list[str] = [KB_SEARCH]
_search_settings: list[Any] = [None]


def _default_k() -> int:
    import yaml

    from teller.config import LIMITS_FILE

    return int(yaml.safe_load(LIMITS_FILE.read_text(encoding="utf-8"))["search"]["default_k"])


def set_retriever(name: str, settings: Any = None) -> None:
    """`kb_search` (or a pre-M4 profile's `bm25 (KB_search)`): the benchmark's KB_search answers,
    as before M4. One of the four retrievers: this host answers with it (contracts section 5),
    making its embedding and rerank calls with `settings` (live, or recorded at a replay's URL)."""
    _retriever[0] = retriever_from_profile(name) or KB_SEARCH
    _search_settings[0] = settings


def host_search() -> tuple[HostSearch | None, str]:
    name = _retriever[0]
    if name == KB_SEARCH:
        return None, name

    settings = _search_settings[0]

    def run(query: str, k: int) -> str:
        import json

        return json.dumps(search_policy(query, k, name, settings), ensure_ascii=False)

    return run, name


def set_steps_factory(name: str, factory: StepsFactory) -> None:
    """Tests and the pilot choose what drives each registered agent (e.g. a scripted model)."""
    _steps_factories[name] = factory


def _default_single(policy: str) -> Steps:
    from teller.baselines.single import single_agent_session

    return single_agent_session(policy)


def _default_multi(policy: str) -> Steps:
    from teller.sessions import multi_agent_session

    return multi_agent_session(policy)


def _default_workflow(policy: str) -> Steps:
    from teller.baselines.workflow import WorkflowAgent

    return WorkflowAgent.default(policy)


def create_teller_agent(tools: list[Any], domain_policy: str, **kwargs: Any) -> TellerTauAgent:
    """Factory for "teller"; τ-bench passes extra keyword arguments (llm, task, ...): accepted."""
    steps = _steps_factories.get(AGENT_NAME, _default_single)(domain_policy)
    search, name = host_search()
    return TellerTauAgent(tools, domain_policy, steps=steps, thread_prefix="tau-single",
                          search=search, retriever=name, **_run_options)  # fmt: skip


def create_multi_agent(tools: list[Any], domain_policy: str, **kwargs: Any) -> TellerTauAgent:
    steps = _steps_factories.get(MULTI_NAME, _default_multi)(domain_policy)
    return TellerTauAgent(
        tools, domain_policy, steps=steps, thread_prefix="tau-multi", prompt_version="v003"
    )


def create_workflow_agent(tools: list[Any], domain_policy: str, **kwargs: Any) -> TellerTauAgent:
    steps = _steps_factories.get(WORKFLOW_NAME, _default_workflow)(domain_policy)
    search, name = host_search()
    return TellerTauAgent(tools, domain_policy, steps=steps, thread_prefix="tau-workflow",
                          search=search, retriever=name)  # fmt: skip


def register() -> None:
    """Idempotent, and needed again in every worker process."""
    from tau2.registry import registry

    with _lock:
        if registry.get_agent_factory(AGENT_NAME) is None:
            registry.register_agent_factory(create_teller_agent, AGENT_NAME)
        if registry.get_agent_factory(WORKFLOW_NAME) is None:
            registry.register_agent_factory(create_workflow_agent, WORKFLOW_NAME)
        if registry.get_agent_factory(MULTI_NAME) is None:
            registry.register_agent_factory(create_multi_agent, MULTI_NAME)


# ---------------------------------------------------------------------------------------------
# Tool spans for the tools the benchmark runs (and the simulator's injected faults)
# ---------------------------------------------------------------------------------------------

# (tool call) -> (content, error, result code) to answer instead of running the tool, or None.
ToolFault = Callable[[Any], "tuple[str, bool, str] | None"]
_fault_hook: list[ToolFault | None] = [None]
_tracing_installed = [False]


def set_tool_fault_hook(hook: ToolFault | None) -> None:
    _fault_hook[0] = hook


def install_tool_tracing() -> None:
    """Wrap the benchmark environment's tool execution in a tool span (tool, version, attempt,
    result code, latency) under the open customer turn. Idempotent."""
    import time

    from tau2.environment.environment import Environment

    with _lock:
        if _tracing_installed[0]:
            return
        _tracing_installed[0] = True
        original = Environment.get_response

    def get_response(self: Any, message: Any) -> ToolMessage:
        if getattr(message, "requestor", "assistant") != "assistant":
            return original(self, message)
        name = str(message.name)
        with spans.tool_span(name, context=spans.current_turn_context()) as span:
            started = time.monotonic()
            hook = _fault_hook[0]
            fault = hook(message) if hook is not None else None
            if fault is not None:
                content, error, code = fault
                result = ToolMessage(
                    id=message.id, content=content, requestor="assistant", role="tool", error=error
                )
            else:
                result = original(self, message)
                code = "error" if result.error else "ok"
            spans.record_tool(span, tool=name, code=code, latency_s=time.monotonic() - started)
            return result

    Environment.get_response = get_response

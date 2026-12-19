"""The two calls a host makes (contracts section 4): `start(message, config)` and
`resume(thread_id, value)`, each returning the `HostStep` the core paused at.

A session starts with `graph.invoke(...)` and continues with `Command(resume=value)` on the same
thread. Use an in-memory checkpointer in evals and `PostgresSaver` in the app.
"""

from __future__ import annotations

from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from teller.core.deps import Deps
from teller.core.graph import build_graph, initial_state
from teller.core.types import HostStep, SessionConfig


class Session:
    def __init__(self, deps: Deps, checkpointer: Any = None, pattern: str = "single") -> None:
        self.deps = deps
        self.pattern = pattern
        saver = checkpointer if checkpointer is not None else InMemorySaver()
        self.graph: Any = build_graph(pattern, deps).compile(checkpointer=saver)  # type: ignore[arg-type]

    @staticmethod
    def _cfg(thread_id: str) -> Any:
        return {"configurable": {"thread_id": thread_id}, "recursion_limit": 1000}

    def _step(self, thread_id: str, out: dict[str, Any]) -> HostStep:
        pending = out.get("__interrupt__") or []
        if not pending:
            raise RuntimeError(f"thread {thread_id} ended without pausing for its host")
        payload = dict(pending[0].value)
        usage = dict(self.graph.get_state(self._cfg(thread_id)).values.get("usage", {}))
        return HostStep(kind=payload["kind"], payload=payload, usage=usage)

    def start(self, message: str | None, config: SessionConfig) -> HostStep:
        state = initial_state(config, message, self.deps.clock())
        out = self.graph.invoke(state, self._cfg(config.thread_id))
        return self._step(config.thread_id, out)

    def resume(self, thread_id: str, value: Any) -> HostStep:
        out = self.graph.invoke(Command(resume=value), self._cfg(thread_id))
        return self._step(thread_id, out)

    def state(self, thread_id: str) -> dict[str, Any]:
        return dict(self.graph.get_state(self._cfg(thread_id)).values)

    def has_thread(self, thread_id: str) -> bool:
        """True when the checkpointer holds state for the thread (it survives a restart)."""
        return bool(self.graph.get_state(self._cfg(thread_id)).values)

    def pending(self, thread_id: str) -> HostStep | None:
        """The step the thread is paused at, read back from the checkpointer: after a restart the
        host can answer it again (a `tools` step re-runs with the same idempotency keys)."""
        snap = self.graph.get_state(self._cfg(thread_id))
        if not snap.values or not snap.interrupts:
            return None
        payload = dict(snap.interrupts[0].value)
        usage = dict(snap.values.get("usage", {}))
        return HostStep(kind=payload["kind"], payload=payload, usage=usage)

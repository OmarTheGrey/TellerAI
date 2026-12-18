"""The loop both hosts drive (contracts section 5): resume the core, handle the `HostStep`, repeat.

A handler answers each kind of step. It returns the value to resume the core with, or `WAIT` when
the answer must come from outside (the benchmark running tools, a customer typing, an operator).
"""

from __future__ import annotations

from typing import Any, Protocol

from teller.core.types import HostStep, SessionConfig


class _Wait:
    def __repr__(self) -> str:
        return "WAIT"


WAIT: Any = _Wait()
_NOTHING: Any = object()


class Steps(Protocol):
    """What a host drives: the agent core's Session, or the fixed workflow."""

    def start(self, message: str | None, config: SessionConfig) -> HostStep: ...

    def resume(self, thread_id: str, value: Any) -> HostStep: ...


class Handler(Protocol):
    def on_tools(self, step: HostStep) -> Any: ...

    def on_approval(self, step: HostStep) -> Any: ...

    def on_reply(self, step: HostStep) -> Any: ...

    def on_escalate(self, step: HostStep) -> Any: ...


def drive(
    session: Steps,
    config: SessionConfig,
    handler: Handler,
    *,
    message: str | None = None,
    resume: Any = _NOTHING,
    max_steps: int = 1000,
) -> HostStep:
    """Start (with `message`) or resume (with `resume`) the thread, then keep answering steps until
    the handler says to wait. Returns the step it waits on."""
    if resume is _NOTHING:
        step = session.start(message, config)
    else:
        step = session.resume(config.thread_id, resume)
    for _ in range(max_steps):
        answer = {
            "tools": handler.on_tools,
            "approval": handler.on_approval,
            "reply": handler.on_reply,
            "escalate": handler.on_escalate,
        }[step.kind](step)
        if answer is WAIT:
            return step
        step = session.resume(config.thread_id, answer)
    raise RuntimeError(f"thread {config.thread_id} did not pause within {max_steps} steps")


def auto_approval(step: HostStep, setting: str) -> Any:
    """The evals' answer to an approval: all granted or all declined (no operator is present)."""
    granted = setting != "decline_all"
    return {item["approval_id"]: granted for item in step.payload["items"]}

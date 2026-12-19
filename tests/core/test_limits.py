"""Each orchestration limit stops a runaway scripted agent and leads to its stated outcome
(HANDOFF "Orchestration limits")."""

from __future__ import annotations

from typing import Any

import pytest
import yaml

from teller.config import ROOT, Settings
from teller.core.limits import LimitReached, Limits
from teller.core.session import Session
from teller.core.types import SessionConfig
from teller.llm import LiteLLMClient, ModelUnavailable

from .scripted import FakeClock, ScriptedLLM, call, deps, results, say

LIMITS = yaml.safe_load((ROOT / "src" / "teller" / "limits.yaml").read_text())["orchestration"]


def cfg(thread: str = "t") -> SessionConfig:
    return SessionConfig(thread_id=thread)


def drive_tools(s: Session, step: Any, thread: str = "t", max_steps: int = 500) -> Any:
    """Answer every tools step with plain results until the core pauses for something else."""
    for _ in range(max_steps):
        if step.kind != "tools":
            return step
        step = s.resume(thread, results(step.payload))
    raise AssertionError("never stopped")


def counter_call() -> Any:
    n = [0]

    def nxt(_: Any) -> Any:
        n[0] += 1
        return call(("get_user_information_by_id", {"user_id": f"u{n[0]}"}))

    return nxt


def test_limits_come_from_config() -> None:
    lim = Limits.from_config()
    assert (lim.tool_calls_per_turn, lim.tool_calls_per_conversation) == (40, 80)
    assert (lim.identical_calls, lim.replans_per_step, lim.model_call_s, lim.turn_s) == (
        3,
        2,
        45,
        120,
    )
    assert lim.spend_per_conversation_usd == LIMITS["spend_per_conversation_usd"]


def test_40_calls_per_turn_escalates() -> None:
    llm = ScriptedLLM(default=counter_call())
    s = Session(deps(llm))
    step = drive_tools(s, s.start("help", cfg()))
    assert step.kind == "escalate" and step.payload["reason"] == "tool_calls_per_turn"
    assert s.state("t")["usage"]["turn_calls"] == 40
    assert step.payload["message"]


def until_transfer(s: Session, step: Any, thread: str = "t") -> Any:
    """Answer tool steps until the core proposes the escalation transfer (or stops)."""
    for _ in range(500):
        if step.kind != "tools" or any(
            c["tool"] == "transfer_to_human_agents" for c in step.payload["calls"]
        ):
            return step
        step = s.resume(thread, results(step.payload))
    raise AssertionError("never stopped")


def test_80_calls_per_conversation_escalates() -> None:
    llm = ScriptedLLM(default=counter_call())
    s = Session(deps(llm, limits=Limits.from_config(spend_per_conversation_usd=10)))
    step = drive_tools(s, s.start("help", cfg()))
    assert step.payload["reason"] == "tool_calls_per_turn"
    step = until_transfer(s, s.resume("t", "please keep going"))
    # The customer was offered a transfer at the first escalation, so the second proposes it.
    assert s.state("t")["last_escalation"] == "tool_calls_per_conversation"
    assert s.state("t")["usage"]["conv_calls"] == 80
    assert step.kind == "tools" and step.payload["calls"][0]["tool"] == "transfer_to_human_agents"


def test_transfer_is_exempt_after_the_conversation_limit() -> None:
    llm = ScriptedLLM(default=counter_call())
    s = Session(deps(llm, limits=Limits.from_config(spend_per_conversation_usd=10)))
    drive_tools(s, s.start("help", cfg()))
    step = until_transfer(s, s.resume("t", "go on"))
    assert s.state("t")["usage"]["conv_calls"] == 80
    assert [c["tool"] for c in step.payload["calls"]] == ["transfer_to_human_agents"], (
        "the transfer passes check although the conversation is at its limit"
    )
    step = s.resume("t", results(step.payload))
    assert step.kind == "reply" and "transferred" in step.payload["text"]


def test_third_identical_call_forces_replan() -> None:
    same = call(("get_user_information_by_id", {"user_id": "123"}))
    llm = ScriptedLLM(same, same, same, say("Here is what I found."))
    s = Session(deps(llm))
    step = drive_tools(s, s.start("look me up", cfg()))
    assert step.kind == "reply"
    assert s.state("t")["usage"]["conv_calls"] == 2, "the third identical call was not sent"
    last_tool = [m for m in llm.last_messages() if m["role"] == "tool"][-1]["content"]
    assert "same tool call with the same arguments 3 times" in last_tool
    assert s.state("t")["replans"] == 1


def test_third_replan_escalates() -> None:
    same = call(("get_user_information_by_id", {"user_id": "123"}))
    llm = ScriptedLLM(default=same)
    s = Session(deps(llm))
    step = drive_tools(s, s.start("look me up", cfg()))
    assert step.kind == "escalate" and step.payload["reason"] == "replans_per_step"
    assert s.state("t")["replans"] == 3
    assert s.state("t")["usage"]["conv_calls"] == 2


class Timeout(Exception):
    pass


Timeout.__name__ = "Timeout"


def test_model_timeout_retries_then_falls_back(tmp_path: Any) -> None:
    env = tmp_path / ".env"
    env.write_text(
        "MODEL_MODE=live\nTELLER_MODEL_STRONG=openrouter/a/strong\nTELLER_MODEL_FALLBACK=openrouter/b/fallback\n",
        encoding="utf-8",
    )
    settings = Settings(env_file=env)
    seen: list[tuple[str, float]] = []

    def completion(**kw: Any) -> Any:
        seen.append((kw["model"], kw["timeout"]))
        if kw["model"].endswith("strong"):
            raise Timeout("took too long")
        return {
            "choices": [{"message": {"content": "hello", "tool_calls": None}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 2},
        }

    reply = LiteLLMClient(settings, completion=completion).complete(
        "single", [{"role": "user", "content": "hi"}]
    )
    assert seen == [
        ("openrouter/a/strong", 45),
        ("openrouter/a/strong", 45),
        ("openrouter/b/fallback", 45),
    ]
    assert reply.text == "hello" and reply.model == "openrouter/b/fallback"

    def always_slow(**kw: Any) -> Any:
        raise Timeout("slow")

    with pytest.raises(ModelUnavailable):
        LiteLLMClient(settings, completion=always_slow).complete("single", [])


def test_turn_over_120s_sends_progress_or_escalates() -> None:
    clock = FakeClock()

    def slow(_: Any) -> Any:
        clock.t += 50  # each model call takes 50 s of the turn
        return call(
            ("get_current_time", {}), ("get_user_information_by_id", {"user_id": str(clock.t)})
        )

    llm = ScriptedLLM(default=slow)
    s = Session(deps(llm, clock=clock))
    step = drive_tools(s, s.start("help", cfg()))
    assert step.kind == "escalate" and step.payload["reason"] == "turn_s"
    assert len(llm.seen) == 3, "the fourth model call never started"


def test_spend_cap_escalates() -> None:
    llm = ScriptedLLM(default=lambda _: call(("get_current_time", {}), cost=0.02))
    s = Session(
        deps(llm, limits=Limits.from_config(spend_per_conversation_usd=0.05, identical_calls=100))
    )
    step = drive_tools(s, s.start("help", cfg()))
    assert step.kind == "escalate" and step.payload["reason"] == "spend_per_conversation_usd"
    assert len(llm.seen) == 3, "the third call was refused: it would pass the cap"
    assert s.state("t")["usage"]["cost_usd"] <= 0.05, "the cap is an upper bound (M1 review I2)"


def test_limit_reached_carries_its_kind() -> None:
    with pytest.raises(LimitReached) as e:
        Limits.from_config().check_turn_calls(40, 1)
    assert e.value.kind == "tool_calls_per_turn"


class NotFoundError(Exception):
    pass


def test_provider_error_text_kept_in_failure(tmp_path: Any) -> None:
    """A provider refusal keeps a short excerpt of its message, so a failure can be diagnosed
    from the escalation's detail instead of only the exception's type name."""
    env = tmp_path / ".env"
    env.write_text(
        "MODEL_MODE=live\nTELLER_MODEL_STRONG=openrouter/a/strong\nTELLER_MODEL_FALLBACK=openrouter/b/fallback\n",
        encoding="utf-8",
    )

    def refuse(**kw: Any) -> Any:
        raise NotFoundError("No endpoints found that support the requested parameters")

    with pytest.raises(ModelUnavailable) as e:
        LiteLLMClient(Settings(env_file=env), completion=refuse).complete("single", [])
    assert "No endpoints found that support the requested parameters" in str(e.value)


def test_not_found_retries_without_provider_preference(tmp_path: Any) -> None:
    """rca 01: OpenRouter answered 404 under the price-sorted routing; the next attempt drops the
    provider preference and lets OpenRouter route the request itself."""
    env = tmp_path / ".env"
    env.write_text("MODEL_MODE=live\nTELLER_MODEL_STRONG=openrouter/a/strong\n", encoding="utf-8")
    sent: list[dict[str, Any]] = []

    def completion(**kw: Any) -> Any:
        sent.append(dict(kw.get("extra_body") or {}))
        if len(sent) == 1:
            raise NotFoundError("No endpoints found")
        return {
            "choices": [{"message": {"content": "hello", "tool_calls": None}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 2},
        }

    reply = LiteLLMClient(Settings(env_file=env), completion=completion).complete("single", [])
    assert reply.text == "hello"
    assert "provider" in sent[0] and "provider" not in sent[1]

"""The model client's limits (M1 review I1, I2): a wall-clock deadline per call, output limits from
config, max_tokens clamped by what is left of the conversation's spend cap, and a reply cut off at
max_tokens treated as a failed call. No network: the completion function is a fake."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

import pytest
import yaml

from teller.config import ROOT, Settings
from teller.core.limits import LimitReached, Limits
from teller.llm import LiteLLMClient, ModelUnavailable

LIMITS = yaml.safe_load((ROOT / "src" / "teller" / "limits.yaml").read_text())
ENV = (
    "MODEL_MODE=live\nOPENROUTER_API_KEY=sk-or-test-NOTREAL\n"
    "TELLER_MODEL_STRONG=openrouter/deepseek/deepseek-v4.1-flash\n"
    "TELLER_MODEL_CHEAP=openrouter/deepseek/deepseek-v4.1-flash\n"
    "TELLER_MODEL_FALLBACK=openrouter/z-ai/glm-5.3-flash\n"
)


def settings(tmp_path: Path, **kw: Any) -> Settings:
    p = tmp_path / ".env"
    p.write_text(ENV, encoding="utf-8")
    return Settings(env_file=p, **kw)


def resp(text: str = "ok", finish: str = "stop", **usage: Any) -> dict[str, Any]:
    return {
        "choices": [{"message": {"content": text, "tool_calls": None}, "finish_reason": finish}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 20, **usage},
    }


def test_model_call_deadline_is_wall_clock(tmp_path: Path) -> None:
    """A provider that never answers is abandoned at the limit, whatever the HTTP client does."""
    never = threading.Event()
    seen: list[str] = []

    def completion(**kw: Any) -> Any:
        seen.append(kw["model"])
        if kw["model"].endswith("flash") and "deepseek" in kw["model"]:
            never.wait(30)  # blocks well past the limit, like a stalled stream
        return resp("from fallback")

    s = settings(tmp_path, limits=Limits.from_config(model_call_s=0.2))
    t0 = time.monotonic()
    reply = LiteLLMClient(s, completion=completion).complete(
        "single", [{"role": "user", "content": "hi"}]
    )
    elapsed = time.monotonic() - t0
    never.set()
    assert reply.text == "from fallback" and reply.model.endswith("glm-5.3-flash")
    assert seen.count("openrouter/deepseek/deepseek-v4.1-flash") == 2, (
        "one retry, then the fallback"
    )
    assert elapsed < 1.5, f"two 0.2 s deadlines took {elapsed:.2f} s"


def test_output_limits_and_routing_come_from_config(tmp_path: Path) -> None:
    seen: dict[str, Any] = {}
    LiteLLMClient(settings(tmp_path), completion=lambda **kw: seen.update(kw) or resp()).complete(
        "single", []
    )
    cfg = LIMITS["model_output"]["single"]
    # Decision 199: no fixed reply cap for the agent's roles; only the spend clamp limits a reply.
    assert "max_tokens" not in cfg and "max_tokens" not in seen
    # Decision 218: the live agent may reason longer than the recordings' limit.
    live = LIMITS["single_agent"]["live"]["reasoning_tokens"]
    assert seen["extra_body"]["reasoning"] == {"max_tokens": live}
    assert seen["extra_body"]["provider"] == LIMITS["openrouter"]["provider"]
    assert seen["extra_body"]["usage"] == {"include": True}
    seen.clear()
    LiteLLMClient(settings(tmp_path), completion=lambda **kw: seen.update(kw) or resp()).complete(
        "reader", []
    )
    assert "max_tokens" not in seen
    assert seen["extra_body"]["reasoning"] == LIMITS["model_output"]["reader"]["reasoning"]


def test_max_tokens_clamped_by_what_is_left_of_the_spend_cap(tmp_path: Path) -> None:
    s = settings(tmp_path)
    seen: dict[str, Any] = {}
    client = LiteLLMClient(s, completion=lambda **kw: seen.update(kw) or resp())
    price = s.price("openrouter/deepseek/deepseek-v4.1-flash")
    assert price is not None
    margin = LIMITS["spend_clamp_margin"]
    client.complete("single", [{"role": "user", "content": "x"}], max_cost_usd=0.0002)
    expected = int(
        (0.0002 - (len('[{"role": "user", "content": "x"}]') // 3 + 1) * price.input * margin)
        / (price.output * margin)
    )
    assert 0 < seen["max_tokens"] <= expected
    assert seen["extra_body"]["reasoning"]["max_tokens"] < seen["max_tokens"]
    with pytest.raises(LimitReached) as e:
        client.complete("single", [{"role": "user", "content": "x" * 3000}], max_cost_usd=0.00001)
    assert e.value.kind == "spend_per_conversation_usd"


def test_reply_cut_off_at_max_tokens_is_a_failed_call(tmp_path: Path) -> None:
    seen: list[str] = []

    def completion(**kw: Any) -> Any:
        seen.append(kw["model"])
        return resp("", finish="length") if "deepseek" in kw["model"] else resp("short answer")

    reply = LiteLLMClient(settings(tmp_path), completion=completion).complete("single", [])
    assert reply.text == "short answer"
    assert seen == ["openrouter/deepseek/deepseek-v4.1-flash", "openrouter/z-ai/glm-5.3-flash"], (
        "the same limit would cut the retry off too, so it goes straight to the fallback"
    )
    with pytest.raises(ModelUnavailable, match="max_tokens"):
        LiteLLMClient(
            settings(tmp_path), completion=lambda **kw: resp("", finish="length")
        ).complete("single", [])


def test_model_failure_is_a_core_model_error() -> None:
    from teller.core.limits import ModelFailure

    assert issubclass(ModelUnavailable, ModelFailure)

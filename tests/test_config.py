"""Settings (contracts section 2; decision 105) and the model client, with no network."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from teller.config import EnvFileProblem, Settings
from teller.llm import LiteLLMClient, ModelUnavailable

GOOD = (
    "MODEL_MODE=live\n"
    "OPENROUTER_API_KEY=sk-or-test-NOTREAL\n"
    "TELLER_MODEL_STRONG=openrouter/deepseek/deepseek-v4.1-flash\n"
    "TELLER_MODEL_CHEAP=openrouter/deepseek/deepseek-v4.1-flash\n"
    "TELLER_MODEL_FALLBACK=openrouter/z-ai/glm-5.3-flash\n"
    "TELLER_MODEL_USER_SIM=openrouter/z-ai/glm-5.3-flash\n"
    "TELLER_MODEL_LABELERS=openrouter/a/x,openrouter/b/y\n"
    "TELLER_BUDGET_USD=20\n"
)


def _env(tmp_path: Path, text: str) -> Path:
    p = tmp_path / ".env"
    p.write_text(text, encoding="utf-8")
    return p


def test_settings_load_with_no_env_file(tmp_path: Path) -> None:
    s = Settings(env_file=tmp_path / "missing")
    assert s.model_mode == "recorded" and s.limits.tool_calls_per_turn == 40
    assert s.runtime["read_timeout_s"] == 5 and s.context_budget["total_input"] == 16000


def test_roles_map_to_models(tmp_path: Path) -> None:
    s = Settings(env_file=_env(tmp_path, GOOD))
    assert (
        s.model_for("single") == s.model_for("planner") == "openrouter/deepseek/deepseek-v4.1-flash"
    )
    assert s.model_for("user_sim") == "openrouter/z-ai/glm-5.3-flash"
    assert s.model_for("labeler") == "openrouter/a/x" and s.labeler_models == [
        "openrouter/a/x",
        "openrouter/b/y",
    ]
    assert s.budget_usd == 20 and s.openrouter_api_key is not None
    assert "NOTREAL" not in repr(s), "the key never appears in a repr"
    with pytest.raises(KeyError):
        s.model_for("wizard")


@pytest.mark.parametrize(
    "bad",
    [
        "TELLER_MODEL_STRONG=a\nTELLER_MODEL_STRONG=b\n",
        "export TELLER_MODEL_JUDGE=other\n",
        " TELLER_MODEL_STRONG=other\n",
        "TELLER_MODEL_STRONG = spaced\n",
        "TELLER_BUDGET_USD=1\nTELLER_BUDGET_USD=2\n",
    ],
)
def test_settings_refuse_an_ambiguous_env_file(tmp_path: Path, bad: str) -> None:
    with pytest.raises(EnvFileProblem) as e:
        Settings(env_file=_env(tmp_path, GOOD + bad))
    assert "NOTREAL" not in str(e.value)


def _resp(**usage: Any) -> dict[str, Any]:
    return {
        "choices": [
            {
                "message": {
                    "content": None,
                    "tool_calls": [
                        {"id": "c1", "function": {"name": "get_current_time", "arguments": "{}"}},
                        {"id": "c2", "function": {"name": "x", "arguments": "{broken"}},
                    ],
                }
            }
        ],
        "usage": {"prompt_tokens": 1000, "completion_tokens": 100, **usage},
    }


def test_cost_from_usage_and_prices(tmp_path: Path) -> None:
    s = Settings(env_file=_env(tmp_path, GOOD))
    reply = LiteLLMClient(s, completion=lambda **kw: _resp()).complete(
        "single", [], tools=[{"type": "function"}]
    )
    price = s.price("openrouter/deepseek/deepseek-v4.1-flash")
    assert price is not None
    assert reply.cost_usd == pytest.approx(1000 * price.input + 100 * price.output)
    assert reply.tool_calls[0] == {"id": "c1", "name": "get_current_time", "arguments": {}}
    assert reply.tool_calls[1]["arguments"] == {"_unparsed": "{broken"}
    reported = LiteLLMClient(s, completion=lambda **kw: _resp(cost=0.123)).complete("single", [])
    assert reported.cost_usd == 0.123, "OpenRouter's own cost wins when present"


def test_openrouter_unreachable_is_named(tmp_path: Path) -> None:
    class APIConnectionError(Exception):
        pass

    def down(**kw: Any) -> Any:
        raise APIConnectionError("connection refused")

    s = Settings(env_file=_env(tmp_path, GOOD))
    with pytest.raises(ModelUnavailable, match="OpenRouter is unreachable"):
        LiteLLMClient(s, completion=down).complete("single", [])


def test_recorded_mode_goes_to_the_replay_endpoint(tmp_path: Path) -> None:
    s = Settings(env_file=_env(tmp_path, GOOD.replace("MODEL_MODE=live", "MODEL_MODE=recorded")))
    seen: dict[str, Any] = {}

    def capture(**kw: Any) -> Any:
        seen.update(kw)
        return _resp()

    LiteLLMClient(s, completion=capture).complete("single", [{"role": "user", "content": "hi"}])
    assert seen["api_base"] == "http://api:8000/recorded/v1" and seen["model"].startswith("openai/")
    assert seen["api_key"] == "recorded"
    assert set(seen["extra_body"]) == {"reasoning"}, "no usage accounting or routing to the replay"


def test_recorded_mode_fills_missing_models_from_the_recordings(tmp_path: Path) -> None:
    """With no model names in .env (a keyless checkout), recorded mode uses the models the committed
    recordings were made with (limits.yaml recorded_models); live mode never does."""
    s = Settings(env_file=_env(tmp_path, "MODEL_MODE=recorded\n"))
    assert s.model_for("cheap") == "openrouter/deepseek/deepseek-v4.1-flash"
    assert s.model_for("user_sim") == "openrouter/z-ai/glm-5.3-flash"
    assert s.fallback_model == "openrouter/z-ai/glm-5.3-flash"
    live = Settings(env_file=_env(tmp_path, "MODEL_MODE=live\n"))
    assert live.model_for("cheap") == "" and not live.fallback_model

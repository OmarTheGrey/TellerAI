"""The one model client (contracts section 2).

`complete(role, messages, tools=None, schema=None) -> Reply`. The role maps to a model through
config. Each call has the 45-second limit; on a timeout or a provider error it is retried once, then
sent to the fallback model. All live calls go through OpenRouter (SPEC A22); when OpenRouter itself
is unreachable the error says so by name, because the fallback goes through it too. In recorded
mode the same requests go to the recorded-reply endpoint instead.

The client is passed into the graph, never imported by it, so tests run the graph with a scripted
model.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any, Protocol

from pydantic import BaseModel, Field

from teller.config import Settings


class Reply(BaseModel):
    text: str | None = None
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)  # {id, name, arguments: dict}
    usage: dict[str, int] = Field(default_factory=dict)
    cost_usd: float = 0.0
    model: str = ""
    latency_s: float = 0.0
    parsed: Any = None


class LLM(Protocol):
    def complete(
        self,
        role: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        schema: type | None = None,
    ) -> Reply: ...


class ModelUnavailable(RuntimeError):
    pass


def _is_timeout(e: Exception) -> bool:
    name = type(e).__name__.lower()
    return "timeout" in name or isinstance(e, TimeoutError)


def _is_unreachable(e: Exception) -> bool:
    name = type(e).__name__
    return name in ("APIConnectionError", "ConnectError", "ConnectionError") or isinstance(
        e, ConnectionError
    )


def _get(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


class LiteLLMClient:
    def __init__(
        self,
        settings: Settings,
        completion: Callable[..., Any] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.settings = settings
        if completion is None:
            import litellm

            completion = litellm.completion
        self._completion = completion
        self.clock = clock

    def _route(self, model: str) -> dict[str, Any]:
        if self.settings.model_mode == "recorded":
            return {
                "model": "openai/" + model,
                "api_base": self.settings.recorded_url.rstrip("/") + "/v1",
                "api_key": "recorded",
            }
        key = self.settings.openrouter_api_key
        return {"model": model, "api_key": key.get_secret_value() if key else None}

    def _cost(self, model: str, usage: dict[str, int], reported: Any) -> float:
        if isinstance(reported, (int, float)) and reported >= 0:
            return float(reported)
        price = self.settings.price(model)
        if price is None:
            return 0.0
        return (
            usage.get("prompt_tokens", 0) * price.input
            + usage.get("completion_tokens", 0) * price.output
        )

    def _parse(self, model: str, resp: Any, started: float, schema: type | None) -> Reply:
        msg = _get(_get(resp, "choices")[0], "message")
        calls = []
        for tc in _get(msg, "tool_calls") or []:
            fn = _get(tc, "function")
            raw = _get(fn, "arguments") or "{}"
            try:
                args = json.loads(raw) if isinstance(raw, str) else dict(raw)
            except json.JSONDecodeError:
                args = {"_unparsed": raw}
            if not isinstance(args, dict):
                args = {"_unparsed": raw}
            calls.append({"id": _get(tc, "id") or "", "name": _get(fn, "name"), "arguments": args})
        u = _get(resp, "usage") or {}
        usage = {
            "prompt_tokens": int(_get(u, "prompt_tokens", 0) or 0),
            "completion_tokens": int(_get(u, "completion_tokens", 0) or 0),
        }
        text = _get(msg, "content")
        parsed = None
        if schema is not None and text:
            try:
                parsed = schema.model_validate_json(text)  # type: ignore[attr-defined]
            except Exception:
                parsed = None
        return Reply(
            text=text if text and text.strip() else None,
            tool_calls=calls,
            usage=usage,
            cost_usd=self._cost(model, usage, _get(u, "cost")),
            model=model,
            latency_s=self.clock() - started,
            parsed=parsed,
        )

    def complete(
        self,
        role: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        schema: type | None = None,
    ) -> Reply:
        primary = self.settings.model_for(role)
        if not primary:
            raise ModelUnavailable(
                f"no model configured for role {role!r} (set its TELLER_MODEL_*)"
            )
        limits = self.settings.limits
        chain = [primary] * (1 + limits.model_retries)
        if self.settings.fallback_model:
            chain.append(self.settings.fallback_model)
        errors: list[str] = []
        for model in chain:
            kwargs: dict[str, Any] = {
                **self._route(model),
                "messages": messages,
                "timeout": limits.model_call_s,
                "temperature": 0,
                "num_retries": 0,
            }
            if self.settings.model_mode == "live":
                kwargs["extra_body"] = {"usage": {"include": True}}
            if tools:
                kwargs["tools"] = tools
                kwargs["tool_choice"] = "auto"
            if schema is not None:
                kwargs["response_format"] = {"type": "json_object"}
            started = self.clock()
            try:
                resp = self._completion(**kwargs)
            except Exception as e:  # noqa: BLE001 - each provider error is classified below
                if _is_unreachable(e):
                    where = (
                        f"the recorded-reply endpoint {self.settings.recorded_url}"
                        if self.settings.model_mode == "recorded"
                        else "OpenRouter"
                    )
                    raise ModelUnavailable(
                        f"{where} is unreachable ({type(e).__name__}); every model, the fallback "
                        "included, goes through it"
                    ) from e
                kind = "timed out" if _is_timeout(e) else f"failed ({type(e).__name__})"
                errors.append(f"{model} {kind}")
                continue
            return self._parse(model, resp, started, schema)
        raise ModelUnavailable("; ".join(errors))

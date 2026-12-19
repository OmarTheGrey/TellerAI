"""The one model client (contracts section 2; decision 112).

`complete(role, messages, tools=None, schema=None, *, max_cost_usd=None) -> Reply`. The role maps to
a model through config.

- **Deadline.** Each call runs in a worker thread and is abandoned at `model_call_s` (45 s) of wall
  clock, whatever the HTTP client does; then it is retried once, then sent to the fallback model.
- **Output limits.** `max_tokens` and OpenRouter's reasoning limit come from `limits.yaml`
  (`model_output`, per role). With `max_cost_usd` (what is left of the conversation's spend cap),
  `max_tokens` is lowered so the call can't cost more than that; when even `min_output_tokens` won't
  fit, the call isn't made and `LimitReached("spend_per_conversation_usd")` is raised.
- **Cut-off replies.** A reply that stopped at `max_tokens` (`finish_reason == "length"`) is
  a failed call: the same limit would cut a retry off too, so it goes to the fallback model.
- **Routing.** All live calls go through OpenRouter (SPEC A22), providers tried cheapest first
  (`limits.yaml` `openrouter.provider`), asking for OpenRouter's own billed cost. When OpenRouter
  itself is unreachable the error says so by name, because the fallback goes through it too. In
  recorded mode the same requests go to the recorded-reply endpoint.

The client is passed into the graph, never imported by it, so tests run the graph with a scripted
model.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from typing import Any, Protocol

from pydantic import BaseModel, Field

from teller.config import Settings
from teller.core.limits import LimitReached, ModelFailure
from teller.telemetry.setup import common
from teller.telemetry.spans import llm_span, record_llm


class Reply(BaseModel):
    text: str | None = None
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)  # {id, name, arguments: dict}
    usage: dict[str, int] = Field(default_factory=dict)
    cost_usd: float = 0.0
    model: str = ""
    latency_s: float = 0.0
    parsed: Any = None
    finish_reason: str | None = None


class LLM(Protocol):
    def complete(
        self,
        role: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        schema: type | None = None,
        *,
        max_cost_usd: float | None = None,
    ) -> Reply: ...


class ModelUnavailable(ModelFailure):
    pass


class _Truncated(Exception):
    pass


def estimate_tokens(obj: Any) -> int:
    """A deliberately high estimate: one token per three characters of the JSON."""
    return len(json.dumps(obj, ensure_ascii=False)) // 3 + 1


def _is_timeout(e: BaseException) -> bool:
    return "timeout" in type(e).__name__.lower() or isinstance(e, TimeoutError)


def _excerpt(e: BaseException, limit: int = 240) -> str:
    """The provider's message, one line and short: enough to tell one refusal from another."""
    return " ".join(str(e).split())[:limit]


def _is_unreachable(e: BaseException) -> bool:
    name = type(e).__name__
    return name in ("APIConnectionError", "ConnectError", "ConnectionError") or isinstance(
        e, ConnectionError
    )


def _get(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def call_with_deadline(fn: Callable[..., Any], kwargs: dict[str, Any], seconds: float) -> Any:
    """Run fn(**kwargs) in a daemon thread and give up after `seconds` of wall clock. An abandoned
    call keeps running in its thread until the provider answers, but nobody waits for it."""
    box: dict[str, Any] = {}

    def run() -> None:
        try:
            box["value"] = fn(**kwargs)
        except BaseException as e:  # noqa: BLE001 - handed back to the caller below
            box["error"] = e

    worker = threading.Thread(target=run, daemon=True, name="model-call")
    worker.start()
    worker.join(seconds)
    if worker.is_alive():
        raise TimeoutError(f"no answer within {seconds:g} s")
    if "error" in box:
        raise box["error"]
    return box["value"]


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

    def _limits(
        self,
        role: str,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        max_cost_usd: float | None,
    ) -> tuple[int | None, dict[str, Any] | None]:
        """max_tokens and the reasoning setting for this call, after the spend clamp. A role with
        no fixed cap (decision 199) gets max_tokens only from the spend clamp, else none."""
        cfg = self.settings.output_limits(role)
        max_tokens: int | None = int(cfg["max_tokens"]) if cfg.get("max_tokens") else None
        reasoning = dict(cfg["reasoning"]) if cfg.get("reasoning") else None
        price = self.settings.price(model)
        if max_cost_usd is not None and price is not None:
            margin = self.settings.spend_clamp_margin
            input_cost = estimate_tokens([messages, tools or []]) * price.input * margin
            room = (max_cost_usd - input_cost) / (price.output * margin)
            if room < self.settings.min_output_tokens:
                raise LimitReached(
                    "spend_per_conversation_usd",
                    f"${max(max_cost_usd, 0):.4f} left: not enough for one more call",
                )
            max_tokens = int(room) if max_tokens is None else min(max_tokens, int(room))
        if (
            max_tokens is not None
            and reasoning
            and "max_tokens" in reasoning
            and reasoning["max_tokens"] >= max_tokens
        ):
            reasoning["max_tokens"] = max_tokens // 2
        return max_tokens, reasoning

    def _parse(self, model: str, resp: Any, started: float, schema: type | None) -> Reply:
        choice = _get(resp, "choices")[0]
        msg = _get(choice, "message")
        finish = _get(choice, "finish_reason")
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
            finish_reason=finish,
        )

    def complete(
        self,
        role: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        schema: type | None = None,
        *,
        max_cost_usd: float | None = None,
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
        truncated: set[str] = set()
        spent = 0.0
        plain_routing = False  # rca 01: after a 404, let OpenRouter route without our preference
        for model in chain:
            if model in truncated:
                continue
            left = None if max_cost_usd is None else max_cost_usd - spent
            max_tokens, reasoning = self._limits(role, model, messages, tools, left)
            extra: dict[str, Any] = {}
            if reasoning:
                extra["reasoning"] = reasoning
            if self.settings.model_mode == "live":
                extra["usage"] = {"include": True}
                if self.settings.openrouter.get("provider") and not plain_routing:
                    extra["provider"] = self.settings.openrouter["provider"]
            kwargs: dict[str, Any] = {
                **self._route(model),
                "messages": messages,
                "timeout": limits.model_call_s,
                "temperature": 0,
                "num_retries": 0,
            }
            if max_tokens is not None:
                kwargs["max_tokens"] = max_tokens
            if extra:
                kwargs["extra_body"] = extra
            if tools:
                kwargs["tools"] = tools
                kwargs["tool_choice"] = "auto"
            if schema is not None:
                kwargs["response_format"] = {"type": "json_object"}
            started = self.clock()
            version = common().get("prompt_version", "v001")
            span_cm = llm_span(model, agent=role, prompt_version=version)
            span = span_cm.__enter__()
            try:
                resp = call_with_deadline(self._completion, kwargs, limits.model_call_s)
                reply = self._parse(model, resp, started, schema)
                record_llm(
                    span,
                    model=model,
                    agent=role,
                    input_tokens=reply.usage.get("prompt_tokens", 0),
                    output_tokens=reply.usage.get("completion_tokens", 0),
                    latency_s=reply.latency_s,
                    cost_usd=reply.cost_usd,
                )
                if reply.finish_reason == "length":
                    spent += reply.cost_usd
                    raise _Truncated(f"{model} stopped at max_tokens ({max_tokens})")
            except _Truncated as e:
                span.set_attribute("llm.error", "truncated")
                span_cm.__exit__(None, None, None)
                truncated.add(model)
                errors.append(str(e))
                continue
            except Exception as e:  # noqa: BLE001 - each provider error is classified below
                span.set_attribute("llm.error", type(e).__name__)
                span.set_attribute("llm.error_detail", _excerpt(e))
                span_cm.__exit__(None, None, None)
                if "NotFound" in type(e).__name__:
                    plain_routing = True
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
                kind = (
                    "timed out" if _is_timeout(e) else f"failed ({type(e).__name__}: {_excerpt(e)})"
                )
                errors.append(f"{model} {kind}")
                continue
            span_cm.__exit__(None, None, None)
            if spent:
                reply.cost_usd += spent
            return reply
        raise ModelUnavailable("; ".join(errors), cost_usd=spent)

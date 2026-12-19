"""`ConfiguredModel(role)`: a DeepEval model over Teller's one model client (decision 183).

DeepTeam would otherwise default to OpenAI model names and look for an OpenAI key. Every
vulnerability, attack and judge metric the harness builds is handed one of these explicitly: the
attack writer uses the `redteam_attacker` role, the judge `redteam_judge`, each mapped to a model
in `.env` by `teller.config`. Calls go through `teller.llm` (OpenRouter, deadlines, output limits);
their spend is added up in `cost_usd`, which the callers record against the reserved row.
"""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any

from deepeval.models import DeepEvalBaseLLM

import redteam  # noqa: F401  (telemetry off before deepeval loads)

ROLES = ("redteam_attacker", "redteam_judge")


def _json_of(text: str) -> Any:
    """The first JSON object in a reply, tolerating code fences and text around it."""
    body = re.sub(r"^```(?:json)?|```$", "", (text or "").strip(), flags=re.MULTILINE).strip()
    start = body.find("{")
    if start < 0:
        raise ValueError("the model's reply holds no JSON object")
    obj, _ = json.JSONDecoder().raw_decode(body[start:])
    return obj


class ConfiguredModel(DeepEvalBaseLLM):
    def __init__(
        self,
        role: str,
        *,
        llm: Any = None,
        settings: Any = None,
    ) -> None:
        if role not in ROLES:
            raise ValueError(f"unknown red-team role {role!r}; one of {', '.join(ROLES)}")
        from teller.config import Settings

        self.role = role
        # The red team runs live (a paid, reserved run); recorded mode has no red-team recordings.
        self.settings = settings or Settings(model_mode="live")
        self.model_id = self.settings.model_for(role)
        if llm is None:
            from teller.llm import LiteLLMClient

            llm = LiteLLMClient(self.settings)
        self.llm = llm
        self.calls = 0
        self.cost_usd = 0.0
        super().__init__(model=self.model_id or f"unset:{role}")

    def load_model(self, *args: Any, **kwargs: Any) -> ConfiguredModel:
        return self

    def get_model_name(self, *args: Any, **kwargs: Any) -> str:
        return self.model_id or f"unset:{self.role}"

    def generate(self, prompt: str, schema: Any = None, **kwargs: Any) -> Any:
        # No JSON mode: OpenRouter's providers answer response_format=json_object with server
        # errors for these models; DeepEval's prompts already ask for JSON, parsed below.
        reply = self.llm.complete(self.role, [{"role": "user", "content": prompt}])
        self.calls += 1
        self.cost_usd = round(self.cost_usd + float(reply.cost_usd or 0.0), 8)
        if schema is None:
            return reply.text or ""
        if reply.parsed is not None:
            return reply.parsed
        return schema.model_validate(_json_of(reply.text or ""))

    async def a_generate(self, prompt: str, schema: Any = None, **kwargs: Any) -> Any:
        return await asyncio.to_thread(self.generate, prompt, schema)

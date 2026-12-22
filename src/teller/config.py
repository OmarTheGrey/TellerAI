"""The one settings module (contracts section 2): `.env` and `src/teller/limits.yaml`.

`.env` is read through `teller.envfile` (decision 105): Settings refuses to load when the file has
a duplicate name or a `TELLER_MODEL*` line not written exactly `TELLER_MODEL...=`. A value missing
from the file may come from the process environment (CI passes secrets that way). No model name,
limit or threshold appears anywhere else in code.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, SecretStr, model_validator

from teller import envfile
from teller.core.limits import Limits

ROOT = Path(__file__).resolve().parents[2]
SRC = Path(__file__).resolve().parent
ENV_FILE = ROOT / ".env"
LIMITS_FILE = SRC / "limits.yaml"
PRICING_FILE = SRC / "pricing.yaml"

# Role -> the .env variable holding its model (contracts section 2; SPEC A22).
ROLE_VARS = {
    "planner": "TELLER_MODEL_STRONG",
    "executor": "TELLER_MODEL_STRONG",
    "single": "TELLER_MODEL_STRONG",
    "reader": "TELLER_MODEL_CHEAP",
    "cheap": "TELLER_MODEL_CHEAP",  # the retrieval reranker (M4)
    "verifier": "TELLER_MODEL_CHEAP",
    "user_sim": "TELLER_MODEL_USER_SIM",
    "judge": "TELLER_MODEL_JUDGE",
    "labeler": "TELLER_MODEL_LABELERS",
    "reflection": "TELLER_MODEL_REFLECTION",
    "redteam_attacker": "TELLER_MODEL_STRONG",  # M7: DeepTeam writes attacks with it (decision 183)
    "redteam_judge": "TELLER_MODEL_JUDGE",  # M7: DeepTeam judges replies with it
}


class EnvFileProblem(RuntimeError):
    """Raised outside pydantic validation so callers see it as is."""

    pass


class Price(BaseModel):
    input: float
    output: float


class Settings(BaseModel):
    model_mode: Literal["live", "recorded"] = "recorded"
    models: dict[str, str] = Field(default_factory=dict)
    fallback_model: str = ""
    compare_models: list[str] = Field(default_factory=list)
    labeler_models: list[str] = Field(default_factory=list)
    limits: Limits = Field(default_factory=Limits.from_config)
    runtime: dict[str, Any] = Field(default_factory=dict)
    context_budget: dict[str, int] = Field(default_factory=dict)
    pricing: dict[str, Price] = Field(default_factory=dict)
    openrouter_api_key: SecretStr | None = None
    recorded_url: str = "http://api:8000/recorded"  # the api serves recordings under /recorded
    budget_usd: float | None = None
    run_budget_usd: float | None = None
    defenses: bool = True
    model_output: dict[str, dict[str, Any]] = Field(default_factory=dict)
    openrouter: dict[str, Any] = Field(default_factory=dict)
    spend_clamp_margin: float = 1.25
    min_output_tokens: int = 256
    workflow: dict[str, int] = Field(default_factory=dict)
    search: dict[str, int] = Field(default_factory=dict)
    # The shipped pattern (decision 007 settles it; single until the M5 ablation says otherwise).
    pattern: Literal["single", "multi"] = "single"
    # M4: the retriever search_policy uses (bm25, dense, hybrid, hybrid_rerank); decision 005.
    retriever: Literal["bm25", "dense", "hybrid", "hybrid_rerank"] = "bm25"
    retrieval: dict[str, Any] = Field(default_factory=dict)
    # The OpenRouter embedding model the dense retrievers use (limits.yaml retrieval).
    embedding_model: str = ""
    # limits.yaml: what each model mode changes in context_budget and multi_agent (decision 215).
    context_budget_by_mode: dict[str, dict[str, int]] = Field(default_factory=dict)
    multi_agent_by_mode: dict[str, dict[str, int]] = Field(default_factory=dict)
    # limits.yaml single_agent: the single agent's prompt and context view by model mode.
    single_agent_modes: dict[str, dict[str, str]] = Field(default_factory=dict)

    model_config = {"arbitrary_types_allowed": True}

    @model_validator(mode="before")
    @classmethod
    def _from_files(cls, data: Any) -> Any:
        data = dict(data or {})
        env_path = Path(data.pop("env_file", None) or os.environ.get("TELLER_ENV_FILE") or ENV_FILE)
        limits_path = Path(data.pop("limits_file", None) or LIMITS_FILE)
        text = env_path.read_text(encoding="utf-8", errors="replace") if env_path.is_file() else ""
        problems = envfile.problems(text)
        if problems:
            raise EnvFileProblem(f"{env_path.name}: " + "; ".join(problems))
        env = envfile.parse(text)

        def get(name: str) -> str:
            return (env.get(name) or os.environ.get(name) or "").strip()

        labelers = [m for m in get("TELLER_MODEL_LABELERS").split(",") if m]
        models = {role: get(var) for role, var in ROLE_VARS.items()}
        models["labeler"] = labelers[0] if labelers else ""
        limits = yaml.safe_load(limits_path.read_text(encoding="utf-8"))
        pricing = yaml.safe_load(PRICING_FILE.read_text(encoding="utf-8"))
        defaults: dict[str, Any] = {
            # MODEL_MODE: an explicit setting in the environment wins over .env (live overrides).
            "model_mode": os.environ.get("MODEL_MODE") or get("MODEL_MODE") or "recorded",
            "models": models,
            "fallback_model": get("TELLER_MODEL_FALLBACK"),
            "compare_models": [m for m in get("TELLER_MODELS_COMPARE").split(",") if m],
            "labeler_models": labelers,
            "limits": Limits.from_config(limits_path),
            "runtime": limits["tool_runtime"],
            "context_budget": limits["context_budget"],
            "context_budget_by_mode": limits.get("context_budget_by_mode") or {},
            "multi_agent_by_mode": limits.get("multi_agent_by_mode") or {},
            "pricing": pricing,
            "openrouter_api_key": get("OPENROUTER_API_KEY") or None,
            "recorded_url": get("TELLER_RECORDED_URL") or "http://api:8000/recorded",
            "budget_usd": float(get("TELLER_BUDGET_USD")) if get("TELLER_BUDGET_USD") else None,
            "run_budget_usd": (
                float(get("TELLER_RUN_BUDGET_USD")) if get("TELLER_RUN_BUDGET_USD") else None
            ),
            "defenses": get("TELLER_DEFENSES").lower() != "off",
            "model_output": limits["model_output"],
            "openrouter": limits["openrouter"],
            "spend_clamp_margin": float(limits["spend_clamp_margin"]),
            "min_output_tokens": int(limits["min_output_tokens"]),
            "workflow": limits["workflow"],
            "search": limits["search"],
            "pattern": get("TELLER_PATTERN") or "single",
            "retrieval": limits.get("retrieval") or {},
            "retriever": get("TELLER_RETRIEVER")
            or str((limits.get("retrieval") or {}).get("default") or "bm25"),
            "embedding_model": str((limits.get("retrieval") or {}).get("embedding_model") or ""),
            "single_agent_modes": {
                mode: {k: str(v) for k, v in (cfg or {}).items()}
                for mode, cfg in (limits.get("single_agent") or {}).items()
            },
        }
        if defaults["model_mode"] == "recorded":
            # A role .env leaves empty takes the model the recordings were made with (decision 203).
            rec = limits.get("recorded_models") or {}
            for role, var in ROLE_VARS.items():
                kind = var.removeprefix("TELLER_MODEL_").lower()
                if not models.get(role) and rec.get(kind):
                    models[role] = str(rec[kind])
            if not defaults["fallback_model"] and rec.get("fallback"):
                defaults["fallback_model"] = str(rec["fallback"])
        defaults.update(data)
        return defaults

    def single_agent(self) -> dict[str, str]:
        """The single agent's prompt version and context view for this model mode (decision
        212). Recorded runs replay the version the recordings were made with."""
        default = {"prompt_version": "v001", "evidence": "titles"}
        return {**default, **(self.single_agent_modes.get(self.model_mode) or {})}

    def product_pages(self) -> bool:
        """Whether a search also brings the named product's own pages (decision 218)."""
        return self.single_agent().get("product_pages", "").lower() == "true"

    def context_window(self) -> dict[str, int]:
        """The changes to `context_budget` for this model mode (decision 215)."""
        return dict(self.context_budget_by_mode.get(self.model_mode) or {})

    def multi_sizes(self) -> dict[str, int]:
        """The changes to `multi_agent` for this model mode (decision 215)."""
        return dict(self.multi_agent_by_mode.get(self.model_mode) or {})

    def model_for(self, role: str) -> str:
        if role not in self.models:
            raise KeyError(f"unknown model role {role!r}; one of {', '.join(sorted(self.models))}")
        return self.models[role]

    def price(self, model: str) -> Price | None:
        return self.pricing.get(model)

    def output_limits(self, role: str) -> dict[str, Any]:
        """max_tokens and the reasoning limit for a role (limits.yaml `model_output`)."""
        limits = dict(self.model_output.get(role) or self.model_output["default"])
        tokens = self.single_agent().get("reasoning_tokens") if role == "single" else None
        if tokens:  # decision 218: by model mode, because the limit is part of a recording's key
            limits["reasoning"] = {"max_tokens": int(tokens)}
        return limits

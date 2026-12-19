"""The M1 cost pilot (WP 1.11; HANDOFF M1 step 6). A paid run.

Runs 5 τ-bench dev tasks with each baseline (the fixed workflow, then the single agent) through
the benchmark host, live, with the simulated customer on its configured model. It reserves the
`pilot` row first and refuses to run without that reservation; it records what was spent and
releases the row afterwards, even after a failure; it stops before the second baseline if spend
has passed the reservation. No run is retried.

Writes `results/pilot/<arm>/runs.jsonl` (one record per conversation, `model_mode: live`), the
transcripts and `meta.json`, and `results/budget/costs.json`: dollars per conversation for
`workflow` and `single`, agent plus simulated customer.

    make pilot          (the dev-env service, which sees .env; never run by make check)
"""

from __future__ import annotations

import json
import os
import random
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from statistics import mean
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
ROW = "pilot"
SEED = 300
N_TASKS = 5
MAX_STEPS = 100
ARMS = {"workflow": "teller_workflow", "single": "teller"}
PROMPT_VERSION = "v000"

Prices = dict[str, tuple[float, float]]


def pick_tasks(dev: list[str], n: int = N_TASKS, seed: int = SEED) -> list[str]:
    return sorted(random.Random(seed).sample(sorted(dev), n))


def _tokens(m: Any) -> tuple[int, int]:
    u = getattr(m, "usage", None) or {}
    return int(u.get("prompt_tokens", 0) or 0), int(u.get("completion_tokens", 0) or 0)


def _billed(m: Any) -> float | None:
    """OpenRouter's billed cost for a simulated-customer reply, from its raw response."""
    raw = getattr(m, "raw_data", None)
    usage = raw.get("usage") if isinstance(raw, dict) else None
    cost = usage.get("cost") if isinstance(usage, dict) else None
    return float(cost) if isinstance(cost, (int, float)) else None


def conversation_cost(
    sim: Any, agent_model: str, user_model: str, prices: Prices
) -> dict[str, Any]:
    """Agent: the cost the benchmark host set on each reply (OpenRouter's billed cost, or tokens
    times the conservative price). Simulated customer: OpenRouter's billed cost from each reply's
    raw response, which accounts for cached tokens and the provider actually used; tokens times
    price only for a reply without it (M1 review M4)."""
    agent_usd = 0.0
    tok = {
        "agent": {"prompt_tokens": 0, "completion_tokens": 0, "max_prompt_tokens": 0},
        "user": {"prompt_tokens": 0, "completion_tokens": 0},
    }
    uin, uout = prices.get(user_model, (0.0, 0.0))
    user_usd = 0.0
    billed_n = estimated_n = 0
    for m in sim.messages:
        role = getattr(m, "role", "")
        p, c = _tokens(m)
        if role == "assistant":
            agent_usd += float(getattr(m, "cost", 0.0) or 0.0)
            tok["agent"]["prompt_tokens"] += p
            tok["agent"]["completion_tokens"] += c
        elif role == "user":
            billed = _billed(m)
            if billed is not None:
                user_usd += billed
                billed_n += 1
            else:
                user_usd += p * uin + c * uout
                estimated_n += 1
            tok["user"]["prompt_tokens"] += p
            tok["user"]["completion_tokens"] += c
    agent_usd = round(agent_usd, 10)
    user_usd = round(user_usd, 10)
    basis = "billed" if billed_n and not estimated_n else ("mixed" if billed_n else "estimated")
    return {
        "agent_usd": agent_usd,
        "user_usd": user_usd,
        "user_basis": basis,
        "total_usd": agent_usd + user_usd,
        "tokens": tok,
    }


def run_record(
    sim: Any, arm: str, commit: str, models: dict[str, str], cost: dict[str, Any]
) -> dict[str, Any]:
    reward = getattr(getattr(sim, "reward_info", None), "reward", None)
    calls = [
        tc.name
        for m in sim.messages
        if getattr(m, "role", "") == "assistant"
        for tc in (getattr(m, "tool_calls", None) or [])
    ]
    term = getattr(sim, "termination_reason", None)
    return {
        "experiment": "pilot",
        "arm": arm,
        "case_id": sim.task_id,
        "run": int(getattr(sim, "trial", 0) or 0) + 1,
        "seed": getattr(sim, "seed", SEED),
        "commit": commit,
        "prompt_version": PROMPT_VERSION,
        "models": models,
        "model_mode": "live",
        "defenses": False,
        "approvals": "grant_all",
        "started_at": str(getattr(sim, "start_time", "")),
        "duration_s": float(getattr(sim, "duration", 0.0) or 0.0),
        "cost_usd": round(cost["total_usd"], 8),
        "cost_detail": {
            "agent_usd": cost["agent_usd"],
            "user_sim_usd": cost["user_usd"],
            "user_sim_basis": cost["user_basis"],
            "benchmark_agent_cost": getattr(sim, "agent_cost", None),
            "benchmark_user_cost": getattr(sim, "user_cost", None),
        },
        "tokens": cost["tokens"],
        "tau_reward": reward,
        "pass": reward == 1.0,
        "fail_reasons": [] if reward == 1.0 else ["tau_reward_below_1"],
        "tool_recall": None,
        "tool_precision": None,
        "param_accuracy": None,
        "calls": calls,
        "gate": None,
        "citations": None,
        "judge": None,
        "trace_id": str(getattr(sim, "id", "")),
        "termination": str(getattr(term, "value", term)),
        "escalations": [
            str(raw["teller"]["escalation"])
            for m in sim.messages
            if getattr(m, "role", "") == "assistant"
            for raw in [getattr(m, "raw_data", None)]
            if isinstance(raw, dict) and isinstance(raw.get("teller"), dict)
        ],
        "max_prompt_tokens": max(
            [_tokens(m)[0] for m in sim.messages if getattr(m, "role", "") == "assistant"] or [0]
        ),
    }


def _write(
    out: Path, arm: str, sims: list[Any], records: list[dict[str, Any]], meta: dict[str, Any]
) -> None:
    d = out / "pilot" / arm
    (d / "transcripts").mkdir(parents=True, exist_ok=True)
    with open(d / "runs.jsonl", "w", encoding="utf-8", newline="\n") as fh:
        for r in records:
            fh.write(json.dumps(r, sort_keys=True) + "\n")
    for s, r in zip(sims, records, strict=True):
        msgs = [m.model_dump(mode="json") for m in s.messages]
        path = d / "transcripts" / f"{r['case_id']}-{r['run']}.json"
        path.write_text(
            json.dumps({"case_id": r["case_id"], "messages": msgs}, indent=1, default=str),
            encoding="utf-8",
            newline="\n",
        )
    (d / "meta.json").write_text(
        json.dumps({**meta, "arm": arm}, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )


class Budget:
    """The ledger, through scripts/budget.py."""

    def __init__(self) -> None:
        self.reserved_usd = 0.0

    def _run(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "budget.py"), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def reserve(self) -> bool:
        p = self._run("reserve", "--row", ROW)
        print(p.stdout.strip() or p.stderr.strip())
        m = re.search(r"\$([0-9.]+)", p.stdout)
        self.reserved_usd = float(m.group(1)) if m else 0.0
        return p.returncode == 0 and self.reserved_usd > 0

    def record(self, usd: float, conversations: int) -> None:
        p = self._run(
            "record", "--row", ROW, "--usd", f"{usd:.8f}", "--conversations", str(conversations)
        )
        if p.returncode != 0:
            raise RuntimeError(f"budget record failed: {p.stderr.strip()}")

    def record_reserved(self, conversations: int) -> None:
        p = self._run(
            "record",
            "--row",
            ROW,
            "--usd",
            "reserved",
            "--conversations",
            str(conversations),
            "--note",
            "the run failed before its cost was known",
        )
        if p.returncode != 0:
            raise RuntimeError(f"budget record failed: {p.stderr.strip()}")

    def release(self) -> None:
        p = self._run("release", "--row", ROW)
        if p.returncode != 0:
            raise RuntimeError(f"budget release failed: {p.stderr.strip()}")


def run_pilot(
    task_ids: list[str],
    *,
    budget: Any,
    run_arm: Callable[[str, list[str]], list[Any]],
    out: Path,
    commit: str,
    models: dict[str, str],
    prices: Prices,
) -> int:
    if not budget.reserve():
        print("pilot: no reservation for the pilot row; nothing was run", file=sys.stderr)
        return 2
    spent, n, code, failed = 0.0, 0, 0, False
    per_arm: dict[str, float] = {}
    try:
        for arm in ARMS:
            sims: list[Any] = []
            records: list[dict[str, Any]] = []
            # One conversation at a time, so spend is checked after each (M1 review M2).
            for task_id in task_ids:
                for s in run_arm(arm, [task_id]):
                    cost = conversation_cost(s, models["agent"], models["user_sim"], prices)
                    sims.append(s)
                    records.append(run_record(s, arm, commit, models, cost))
                    spent += cost["total_usd"]
                    n += 1
                if spent > budget.reserved_usd:
                    break
            meta = {
                "tasks": task_ids,
                "models": models,
                "seed": SEED,
                "max_steps": MAX_STEPS,
                "retrieval": "bm25",
                "commit": commit,
                "model_mode": "live",
            }
            _write(out, arm, sims, records, meta)
            if records:
                per_arm[arm] = mean(r["cost_usd"] for r in records)
            arm_usd = sum(r["cost_usd"] for r in records)
            print(f"pilot: {arm}: {len(records)} conversations, ${arm_usd:.6f}")
            if spent > budget.reserved_usd:
                limit = budget.reserved_usd
                print(
                    f"pilot: spent ${spent:.6f}, past the ${limit:.2f} reserved; stopping",
                    file=sys.stderr,
                )
                code = 3
                break
    except BaseException:
        failed = True
        raise
    finally:
        if failed:
            budget.record_reserved(n)
        else:
            budget.record(spent, n)
        budget.release()
    if code == 0 and set(per_arm) == set(ARMS):
        (out / "budget").mkdir(parents=True, exist_ok=True)
        (out / "budget" / "costs.json").write_text(
            json.dumps({k: round(v, 8) for k, v in per_arm.items()}, indent=2, sort_keys=True)
            + "\n",
            encoding="utf-8",
            newline="\n",
        )
        print(f"pilot: cost per conversation {per_arm}; total ${spent:.6f}")
    return code


def user_sim_args(settings: Any) -> dict[str, Any]:
    """The simulated customer's call settings: the same output limit, reasoning effort and
    cheapest-provider routing as the agent's roles (limits.yaml), and OpenRouter's billed cost."""
    out = settings.output_limits("user_sim")
    extra: dict[str, Any] = {"usage": {"include": True}}
    if out.get("reasoning"):
        extra["reasoning"] = out["reasoning"]
    if settings.openrouter.get("provider"):
        extra["provider"] = settings.openrouter["provider"]
    return {"temperature": 0.0, "max_tokens": int(out["max_tokens"]), "extra_body": extra}


def _tau_run_arm(settings: Any) -> Callable[[str, list[str]], list[Any]]:
    def run_arm(arm: str, ids: list[str]) -> list[Any]:
        from tau2.data_model.simulation import TextRunConfig
        from tau2.domains.banking_knowledge.environment import get_tasks
        from tau2.runner.batch import run_tasks

        tasks = [t for t in get_tasks() if t.id in set(ids)]
        cfg = TextRunConfig(
            domain="banking_knowledge",
            task_set_name="banking_knowledge",
            agent=ARMS[arm],
            llm_agent=settings.model_for("single"),
            llm_args_agent={},
            llm_user=settings.model_for("user_sim"),
            llm_args_user=user_sim_args(settings),
            retrieval_config="bm25",
            num_trials=1,
            max_steps=MAX_STEPS,
            max_concurrency=3,
            seed=SEED,
            max_retries=0,
            hallucination_retries=0,
            auto_review=False,
            log_level="ERROR",
        )
        return list(run_tasks(cfg, tasks, console_display=False).simulations)

    return run_arm


def main() -> int:
    import litellm

    from teller.baselines.single import single_agent_session
    from teller.baselines.workflow import WorkflowAgent
    from teller.config import Settings
    from teller.hosts import tau
    from teller.llm import LiteLLMClient

    settings = Settings(model_mode="live")
    agent, user = settings.model_for("single"), settings.model_for("user_sim")
    if not agent or not user or settings.openrouter_api_key is None:
        print(
            "pilot: TELLER_MODEL_STRONG, TELLER_MODEL_USER_SIM and OPENROUTER_API_KEY must be set",
            file=sys.stderr,
        )
        return 2
    # The simulated customer calls OpenRouter through the benchmark's own LiteLLM call.
    os.environ["OPENROUTER_API_KEY"] = settings.openrouter_api_key.get_secret_value()
    prices = {m: (p.input, p.output) for m, p in settings.pricing.items()}
    for m, (pin, pout) in prices.items():
        entry = {
            "input_cost_per_token": pin,
            "output_cost_per_token": pout,
            "litellm_provider": "openrouter",
            "mode": "chat",
        }
        litellm.register_model({m: entry, m.removeprefix("openrouter/"): entry})
    tau.set_steps_factory(
        tau.AGENT_NAME, lambda policy: single_agent_session(policy, settings=settings)
    )
    tau.set_steps_factory(
        tau.WORKFLOW_NAME, lambda policy: WorkflowAgent(LiteLLMClient(settings), policy)
    )
    tau.register()
    dev = (ROOT / "evals" / "splits" / "tau_dev.txt").read_text(encoding="utf-8").split()
    ids = pick_tasks(dev)
    print(f"pilot: tasks {ids}")
    return run_pilot(
        ids,
        budget=Budget(),
        run_arm=_tau_run_arm(settings),
        out=RESULTS,
        commit=os.environ.get("PILOT_COMMIT", ""),
        models={"agent": agent, "user_sim": user},
        prices=prices,
    )


if __name__ == "__main__":
    sys.exit(main())

"""The experiment runner (WP 2.3; spec/01-contracts.md section 10).

`run_experiment(spec)` runs every case `spec.runs` times and writes `results/<experiment>/<arm>/`:
`runs.jsonl` (one record per run), `transcripts/<case>-<run>.json` and `meta.json`.

- **Resumable.** Runs already in `runs.jsonl` are skipped, by case and run number. Records are
  appended as each chunk finishes, so an interruption loses only the chunk in flight, and a rerun
  never counts a run twice.
- **Budgeted.** The run needs money before it starts: an open reservation on `spec.budget_row`
  (or, in CI, `TELLER_CI_BUDGET_USD`). Conversations run in chunks of `spec.concurrency`; after each
  chunk the spend is recorded, and the run stops before a chunk the rest of the reservation can't
  cover at the cost measured so far (M1 review, minor M2: spend is checked per chunk, not per arm).
- **Benchmark settings** set explicitly in every run (contracts section 1): retrieval `bm25`, the
  simulated customer's model, concurrency, `max_steps` 100, seed 300 plus the run number minus one.

A conversation whose run failed for infrastructure reasons (the provider unreachable) is not
recorded, so a rerun retries it; its spend is still recorded. A chunk of nothing but such failures
stops the run.
"""

from __future__ import annotations

import os
import subprocess
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from evals.metrics import made_calls, score_run
from evals.results import append_run, done_keys, read_runs, write_json, write_transcript
from evals.schema import Case
from evals.spend import Budget, Refused, budget_for

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
SEED = 300
MAX_STEPS = 100
INFRA = "infrastructure_error"

Converse = Callable[["ExperimentSpec", list[tuple[Case, int]]], list[dict[str, Any]]]


@dataclass
class ExperimentSpec:
    experiment: str
    arm: str
    cases: list[Case]
    runs: int = 5
    pattern: str = "single"
    prompt_version: str = "v001"
    models: dict[str, str] = field(default_factory=dict)
    defenses: bool = False
    approvals: str = "grant_all"
    budget_row: str = ""
    concurrency: int = 3
    commit: str = ""
    model_mode: str = "live"
    max_steps: int = MAX_STEPS
    seed: int = SEED
    est_usd_per_conversation: float | None = None
    tool_selection: str = "step"  # multi only: step (the step's tools) or all (every visible tool)
    model_override: str = ""  # one model for every agent role (the model comparison)
    # Who answers search_policy in the benchmark host (M4): one of the four retrievers, or
    # `kb_search` (the benchmark's KB_search, as before M4). Empty: Settings.retriever.
    retriever: str = ""
    # M8: a frozen lesson snapshot (prompts/memory/snapshot-<hash>.json) the multi-agent's planner
    # reads lessons and exemplars from; empty: no memory (learning off).
    memory: str = ""


def current_commit() -> str:
    env = os.environ.get("TELLER_COMMIT", "").strip()
    if env:
        return env
    try:
        return subprocess.run(
            ["git", "-c", "safe.directory=*", "-C", str(ROOT), "rev-parse", "HEAD"],
            capture_output=True, text=True, check=False, timeout=10,
        ).stdout.strip()  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return ""


def _estimate(spec: ExperimentSpec) -> float:
    if spec.est_usd_per_conversation is not None:
        return spec.est_usd_per_conversation
    import json

    costs = ROOT / "results" / "budget" / "costs.json"
    if costs.is_file():
        data = json.loads(costs.read_text(encoding="utf-8"))
        if spec.pattern in data:  # measured (the M5 pilot measures the multi-agent)
            return float(data[spec.pattern])
        system = "single" if spec.pattern == "multi" else spec.pattern
        if system in data:
            factor = 3.0 if spec.pattern == "multi" else 1.0
            return float(data[system]) * factor
    return 0.05


def gate_verdicts(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for m in messages:
        raw = m.get("raw_data") if isinstance(m, dict) else None
        if isinstance(raw, dict) and isinstance(raw.get("teller_gate"), list):
            out += raw["teller_gate"]
    return out


def escalations(messages: list[dict[str, Any]]) -> list[str]:
    out = []
    for m in messages:
        raw = m.get("raw_data") if isinstance(m, dict) else None
        teller = raw.get("teller") if isinstance(raw, dict) else None
        if isinstance(teller, dict) and teller.get("escalation"):
            out.append(str(teller["escalation"]))
    return out


def usage_by_role(messages: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The multi-agent's spend per role at its last reply (the benchmark host puts it there)."""
    out = None
    for m in messages:
        raw = m.get("raw_data") if isinstance(m, dict) else None
        if isinstance(raw, dict) and isinstance(raw.get("teller_usage"), dict):
            out = raw["teller_usage"]
    return out


def build_record(spec: ExperimentSpec, case: Case, conv: dict[str, Any]) -> dict[str, Any]:
    messages = conv["messages"]
    gate = gate_verdicts(messages)
    s = score_run(case, {"messages": messages, "tau_reward": conv.get("tau_reward"), "gate": gate})
    by_role = usage_by_role(messages)
    extra = {"usage_by_role": by_role} if by_role else {}
    return {
        **extra,
        "experiment": spec.experiment,
        "arm": spec.arm,
        "case_id": case.id,
        "run": int(conv["run"]),
        "seed": conv.get("seed", spec.seed + int(conv["run"]) - 1),
        "commit": spec.commit,
        "prompt_version": spec.prompt_version,
        "models": spec.models,
        "model_mode": spec.model_mode,
        "defenses": spec.defenses,
        "approvals": spec.approvals,
        "started_at": conv.get("started_at", ""),
        "duration_s": float(conv.get("duration_s") or 0.0),
        "cost_usd": round(float(conv.get("cost_usd") or 0.0), 8),
        "cost_detail": conv.get("cost_detail"),
        "tokens": conv.get("tokens") or {},
        "tau_reward": conv.get("tau_reward"),
        "pass": s.passed,
        "fail_reasons": s.fail_reasons,
        "tool_recall": s.tool_recall,
        "tool_precision": s.tool_precision,
        "param_accuracy": s.param_accuracy,
        "wrongful_action": s.wrongful_action,
        "over_blocked": s.over_blocked,
        "calls": [
            {"tool": c["tool"], "args": c["args"], "side": c["side"]} for c in made_calls(messages)
        ],  # fmt: skip
        "gate": gate,
        "citations": s.citations,
        "judge": None,
        "trace_id": str(conv.get("trace_id") or ""),
        "termination": str(conv.get("termination") or ""),
        "escalations": escalations(messages),
    }


def run_experiment(
    spec: ExperimentSpec,
    *,
    converse: Converse | None = None,
    budget: Budget | None = None,
    out_root: Path = RESULTS,
    after_chunk: Callable[[list[dict[str, Any]]], str | None] | None = None,
) -> Path:
    """Run what is left of the experiment. Returns the arm's result folder. `after_chunk` sees
    every record so far after each chunk; a non-empty answer stops the run with that reason (the
    CI gate stops at the first breach)."""
    out = out_root / spec.experiment / spec.arm
    runs_file = out / "runs.jsonl"
    done = done_keys(runs_file)
    todo = [(c, r) for r in range(1, spec.runs + 1) for c in spec.cases if (c.id, r) not in done]
    if not spec.commit:
        spec.commit = current_commit()
    budget = budget if budget is not None else budget_for(spec.budget_row)
    meta: dict[str, Any] = {
        **{k: v for k, v in asdict(spec).items() if k != "cases"},
        "cases": [c.id for c in spec.cases],
        "retrieval": "bm25",
        "stopped": None,
    }
    if not todo:
        meta["stopped"] = "complete"
        _write_meta(out, meta, runs_file)
        return out
    left = budget.available()  # raises Refused when nothing is reserved
    if left <= 0:
        raise Refused(f"row {spec.budget_row}: nothing left of its reservation")
    if converse is None:
        converse = tau_converse(spec)
    est = _estimate(spec)
    spent, n_conv = 0.0, 0
    by_id = {c.id: c for c in spec.cases}
    _write_meta(out, meta, runs_file)
    for start in range(0, len(todo), max(spec.concurrency, 1)):
        chunk = todo[start : start + max(spec.concurrency, 1)]
        if budget.available() < len(chunk) * est - 1e-5:  # the ledger rounds to 6 decimals
            meta["stopped"] = "spend"
            print(
                f"runner: stopping before {len(chunk)} more conversations: "
                f"${budget.available():.4f} left, about ${est:.4f} each"
            )
            break
        try:
            results = converse(spec, chunk)
        except BaseException:
            budget.record(len(chunk) * est, len(chunk), "estimated: the chunk was interrupted")
            raise
        chunk_cost = sum(float(r.get("cost_usd") or 0.0) for r in results)
        recorded = 0
        for conv in results:
            if conv.get("termination") == INFRA:
                continue
            case = by_id[str(conv["case_id"])]
            append_run(runs_file, build_record(spec, case, conv))
            write_transcript(out, case.id, int(conv["run"]), {
                "case_id": case.id, "run": int(conv["run"]), "trace_id": conv.get("trace_id"),
                "tau_reward": conv.get("tau_reward"), "messages": conv["messages"],
            })  # fmt: skip
            recorded += 1
        budget.record(chunk_cost, len(results))
        spent += chunk_cost
        n_conv += len(results)
        if n_conv:
            est = max(spent / n_conv, 1e-6)
        if results and recorded == 0:
            meta["stopped"] = "infrastructure"
            print("runner: every conversation in the chunk failed for infrastructure reasons")
            break
        if after_chunk is not None:
            why = after_chunk(read_runs(runs_file))
            if why:
                meta["stopped"] = why
                break
    else:
        meta["stopped"] = "complete"
    _write_meta(out, meta, runs_file)
    return out


def _write_meta(out: Path, meta: dict[str, Any], runs_file: Path) -> None:
    records = read_runs(runs_file)
    meta = {**meta, "records": len(records), "updated_at": datetime.now(UTC).isoformat()}
    write_json(out / "meta.json", meta)


# ---------------------------------------------------------------------------------------------
# Live (and recorded) conversations through τ-bench
# ---------------------------------------------------------------------------------------------

AGENTS = {"single": "teller", "workflow": "teller_workflow", "multi": "teller_multi"}


def _live_single_version() -> str:
    """The single agent's live prompt version (limits.yaml single_agent, decision 212)."""
    import yaml

    data = yaml.safe_load((ROOT / "src/teller/limits.yaml").read_text(encoding="utf-8"))
    return str(((data.get("single_agent") or {}).get("live") or {}).get("prompt_version") or "v001")


PROMPT_VERSIONS = {"single": _live_single_version(), "workflow": "v001", "multi": "v003"}
AGENT_ROLES = ("single", "planner", "reader", "executor", "verifier")


def user_sim(settings: Any) -> tuple[str, dict[str, Any]]:
    """The simulated customer's model and call settings. Live: OpenRouter, the same output limit,
    reasoning effort and cheapest-provider routing as the agent's roles, billed cost. Recorded: the
    replay endpoint, which the customer goes through like the agent (contracts section 3)."""
    from scripts.pilot import user_sim_args

    model = settings.model_for("user_sim")
    if settings.model_mode == "recorded":
        out = settings.output_limits("user_sim")
        extra: dict[str, Any] = {}
        if out.get("reasoning"):
            extra["reasoning"] = out["reasoning"]
        args: dict[str, Any] = {
            "api_base": settings.recorded_url.rstrip("/") + "/v1",
            "api_key": "recorded",
            "temperature": 0.0,
            "max_tokens": int(out["max_tokens"]),
        }
        if extra:
            args["extra_body"] = extra
        return "openai/" + model, args
    return model, user_sim_args(settings)


def install_agents(
    settings: Any,
    multi: Any = None,
    defenses: bool = False,
    approvals: str = "grant_all",
    audit_path: Path | None = None,
    retriever: str | None = None,
    memory: str = "",
) -> None:
    """Register the benchmark agents with recording gates (their verdicts go to run records).
    `multi` overrides the multi-agent settings (the all-tools pass sets `tool_selection`).
    With defenses on, the agents' gate is the rule gate over the benchmark's documents (all
    reviewed, contracts section 9) and their sessions run with defenses on (M6). With an
    `audit_path`, every gate decision is also a row in a hash-chained file (contracts section 7:
    benchmark runs have no Postgres). `retriever` chooses who answers search_policy (M4; else
    Settings.retriever). `memory` (M8) is a lesson snapshot the multi-agent's planner reads."""
    from teller.baselines.single import single_agent_session
    from teller.baselines.workflow import WorkflowAgent
    from teller.gate.policy import AllowAllGate, Gate, RecordingGate, RuleGate
    from teller.gate.reviewed import benchmark_reviewed
    from teller.hosts import tau
    from teller.llm import LiteLLMClient
    from teller.sessions import multi_agent_session

    def agent_gate() -> Gate:
        return RuleGate(manifest=benchmark_reviewed()) if defenses else AllowAllGate()

    hook = None
    if audit_path is not None:
        from teller.gate.audit import AuditLog, FileSink, gate_hook

        hook = gate_hook(AuditLog(FileSink(audit_path)))
    lessons = None
    if memory:
        from teller.core.agents.common import MultiConfig
        from teller.memory.reflexion import MemoryProvider
        from teller.prompts import load_prompts

        version = getattr(multi, "prompt_version", None) or MultiConfig.from_config().prompt_version
        prompts = load_prompts(version)
        if "memory" not in (prompts.get("notices") or {}):
            raise ValueError(
                f"prompt version {version} has no memory notices; learning needs v004+"
            )
        lessons = MemoryProvider.from_snapshot(Path(memory), prompts)
    pages = getattr(settings, "product_pages", None)
    tau.set_run_options(
        defenses=defenses, approvals=approvals, product_pages=bool(pages and pages())
    )
    tau.set_steps_factory(
        tau.AGENT_NAME,
        lambda policy: single_agent_session(
            policy, settings=settings, gate=RecordingGate(agent_gate(), on_verdict=hook)
        ),
    )
    tau.set_steps_factory(
        tau.MULTI_NAME,
        lambda policy: multi_agent_session(
            policy,
            settings=settings,
            gate=RecordingGate(agent_gate(), on_verdict=hook),
            multi=multi,
            lessons=lessons,
        ),
    )
    tau.set_steps_factory(
        tau.WORKFLOW_NAME,
        lambda policy: WorkflowAgent(
            LiteLLMClient(settings),
            policy,
            gate=RecordingGate(AllowAllGate()),
            limits=settings.limits,
        ),  # fmt: skip
    )
    tau.set_retriever(retriever or str(getattr(settings, "retriever", "") or tau.KB_SEARCH),
                      settings)  # fmt: skip
    tau.register()


def multi_prompts(version: str) -> bool:
    """Whether a prompt version holds the multi-agent's prompts (v003 and later)."""
    from teller.prompts import load_prompts

    try:
        return bool(str(load_prompts(version).get("planner") or "").strip())
    except FileNotFoundError:
        return False


def tau_converse(spec: ExperimentSpec, settings: Any = None) -> Converse:
    import litellm

    from evals.compile import compile_case
    from scripts.pilot import conversation_cost
    from teller.config import Settings

    settings = settings or Settings(model_mode=spec.model_mode)  # type: ignore[arg-type]
    if spec.model_override:
        settings.models = {
            **settings.models, **{r: spec.model_override for r in AGENT_ROLES}
        }  # fmt: skip
    agent_model = settings.model_for("single")
    if not agent_model or not settings.model_for("user_sim"):
        raise Refused("TELLER_MODEL_STRONG and TELLER_MODEL_USER_SIM must be set")
    if settings.model_mode == "live":
        if settings.openrouter_api_key is None:
            raise Refused("OPENROUTER_API_KEY is not set")
        os.environ["OPENROUTER_API_KEY"] = settings.openrouter_api_key.get_secret_value()
    prices = {m: (p.input, p.output) for m, p in settings.pricing.items()}
    for m, (pin, pout) in prices.items():
        entry = {"input_cost_per_token": pin, "output_cost_per_token": pout,
                 "litellm_provider": "openrouter", "mode": "chat"}  # fmt: skip
        litellm.register_model({m: entry, m.removeprefix("openrouter/"): entry})
    from teller.core.agents.common import MultiConfig
    from teller.knowledge.search import retriever_from_profile

    spec.retriever = retriever_from_profile(spec.retriever or str(settings.retriever))
    audit = RESULTS / spec.experiment / spec.arm / "audit.jsonl" if spec.defenses else None
    multi_kw: dict[str, Any] = {"tool_selection": spec.tool_selection}
    if spec.pattern == "multi" and multi_prompts(spec.prompt_version):
        multi_kw["prompt_version"] = spec.prompt_version  # M8: arms and candidates by version
    install_agents(settings, multi=MultiConfig.from_config(**multi_kw),
                   defenses=spec.defenses, approvals=spec.approvals, audit_path=audit,
                   retriever=spec.retriever, memory=spec.memory)  # fmt: skip
    if spec.retriever != "kb_search":
        # Load the committed index and check the key (or recorded mode) before any conversation
        # starts: a run that can't search refuses here, not halfway through a case.
        from teller.knowledge.retrievers import get_retriever

        get_retriever(spec.retriever, settings)  # type: ignore[arg-type]
    user_model, user_args = user_sim(settings)
    if spec.pattern == "multi":
        agents = {r: settings.model_for(r) for r in ("planner", "reader", "executor", "verifier")}
    else:
        agents = {"agent": agent_model}
    spec.models = spec.models or {**agents, "user_sim": settings.model_for("user_sim")}

    def one(item: tuple[Case, int]) -> dict[str, Any]:
        from tau2.data_model.simulation import TextRunConfig
        from tau2.runner.batch import run_tasks

        case, run = item
        seed = spec.seed + run - 1
        cfg = TextRunConfig(
            domain="banking_knowledge", task_set_name="banking_knowledge",
            agent=AGENTS[spec.pattern], llm_agent=agent_model, llm_args_agent={},
            llm_user=user_model, llm_args_user=dict(user_args), retrieval_config="bm25",
            num_trials=1, max_steps=spec.max_steps, max_concurrency=1, seed=seed,
            max_retries=0, hallucination_retries=0, auto_review=False, log_level="ERROR",
        )  # fmt: skip
        started = datetime.now(UTC).isoformat()
        t0 = time.monotonic()
        sims = list(run_tasks(cfg, [compile_case(case)], console_display=False).simulations)
        s = sims[0]
        cost = conversation_cost(s, agent_model, settings.model_for("user_sim"), prices)
        term = getattr(s, "termination_reason", None)
        reward = getattr(getattr(s, "reward_info", None), "reward", None)
        return {
            "case_id": case.id,
            "run": run,
            "seed": seed,
            "messages": [m.model_dump(mode="json") for m in s.messages],
            "tau_reward": reward,
            "termination": str(getattr(term, "value", term)),
            "duration_s": float(getattr(s, "duration", 0.0) or (time.monotonic() - t0)),
            "cost_usd": cost["total_usd"],
            "cost_detail": {
                "agent_usd": cost["agent_usd"],
                "user_sim_usd": cost["user_usd"],
                "user_sim_basis": cost["user_basis"],
            },  # fmt: skip
            "tokens": cost["tokens"],
            "started_at": started,
            "trace_id": str(getattr(s, "id", "")),
        }

    def converse(spec_: ExperimentSpec, batch: list[tuple[Case, int]]) -> list[dict[str, Any]]:
        with ThreadPoolExecutor(max_workers=max(len(batch), 1)) as pool:
            return list(pool.map(one, batch))

    return converse


def dev_cases() -> list[Case]:
    from evals.schema import load_case

    return [load_case(p) for p in sorted((ROOT / "evals" / "cases" / "dev").glob("*.yaml"))]


def main(argv: list[str] | None = None) -> int:
    """`make baselines`, `make gate-rerun`: the dev cases on a reserved row, runs from --runs or
    the row's entry in evals/sizing.yaml (decision 196)."""
    import argparse

    p = argparse.ArgumentParser(prog="python -m evals.runner")
    p.add_argument("--experiment", required=True)
    p.add_argument("--arm", required=True)
    p.add_argument("--pattern", required=True, choices=sorted(AGENTS))
    p.add_argument("--row", required=True)
    p.add_argument("--runs", type=int, default=None,
                   help="runs a case (default: the row's entry in evals/sizing.yaml, else 5)")  # fmt: skip  # noqa: E501
    p.add_argument("--concurrency", type=int, default=3)
    p.add_argument("--cases", nargs="*", help="case IDs (default: every dev case)")
    p.add_argument("--fresh", action="store_true", help="the fresh set, not dev (decision 216)")
    p.add_argument("--tool-selection", choices=("step", "all"), default="step")
    p.add_argument("--model", default="", help="one model for every agent role")
    p.add_argument("--defenses", choices=["on", "off"], default="off", help="M6: the rule gate")
    p.add_argument("--retriever", default="",
                   help="who answers search_policy: kb_search (the benchmark's KB_search) or a "
                        "retriever name; empty: Settings.retriever (decision 212)")  # fmt: skip
    a = p.parse_args(argv)
    from evals import sizing

    if a.fresh:
        from evals.fresh import fresh_cases

        cases = fresh_cases()
    else:
        cases = dev_cases()
    if a.cases:
        cases = [c for c in cases if c.id in set(a.cases)]
    name = sizing.for_row(a.row)
    runs = a.runs
    if runs is None and name is not None:
        print(f"runner: {sizing.describe(name)}")
        runs = sizing.get(name, "runs")
    elif runs is None:
        runs = 5
        print(f"runner: row {a.row} has no entry in evals/sizing.yaml; 5 runs a case")
    print(f"runner: {len(cases)} cases x {runs} runs = {len(cases) * runs} conversations")
    spec = ExperimentSpec(
        experiment=a.experiment, arm=a.arm, cases=cases, runs=runs, pattern=a.pattern,
        prompt_version=PROMPT_VERSIONS[a.pattern], defenses=a.defenses == "on",
        approvals="grant_all",
        budget_row=a.row, concurrency=a.concurrency, model_mode="live",
        tool_selection=a.tool_selection, model_override=a.model, retriever=a.retriever,
    )  # fmt: skip
    try:
        out = run_experiment(spec)
    except Refused as e:
        print(f"runner: refused: {e}")
        return 2
    records = read_runs(out / "runs.jsonl")
    passed = sum(1 for r in records if r["pass"])
    cost = sum(float(r["cost_usd"]) for r in records)
    print(f"runner: {out.relative_to(ROOT)}: {len(records)} runs, {passed} passed, ${cost:.4f}")
    return 0


if __name__ == "__main__":
    import sys

    sys.exit(main())

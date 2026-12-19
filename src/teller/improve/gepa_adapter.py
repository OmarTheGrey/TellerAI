"""The prompt search (HANDOFF "Automatic loop", GEPA wiring; plan 09 task 5; decision 193).

`gepa.optimize(seed_candidate, trainset, valset, adapter, reflection_lm, max_metric_calls=N)`
with `TellerAdapter`, N being `gepa.max_metric_calls` in evals/sizing.yaml (decision 196):

- **Candidate.** The multi-agent's planner, executor and verifier prompts (`COMPONENTS`). The
  reader is left out on purpose: its prompt carries the isolation rules for untrusted text, which
  a score-driven search must not be able to loosen.
- **Tasks.** `split_tasks` trains on 34 dev tasks (14 own dev cases, 20 τ-bench dev tasks) and
  validates on 20 others (10 and 10), by a seeded shuffle. A held-out ID is refused. Own IDs come
  from `evals/cases/dev/`, τ-bench IDs from the dev side of the τ-bench split.
- **Rollout.** One conversation of the multi-agent system with the candidate's prompts on one task
  (`evals.m8.LiveRollout`, paid, row `gepa`); the score is 1 when the case passes (τ-bench
  reward 1 for a
  τ-bench task), else 0. A rollout that fails for any reason scores 0 and never raises.
- **Reflective dataset.** For each component, per rollout: the task, the tool names called, and the
  grader's findings. No customer text, record, document or reply reaches the reflection model.
- **Spend.** The adapter stops rolling out once `cap_usd` is spent; `SpendStop` then ends the
  search. The reflection model is the configured `reflection` role through OpenRouter.

The best candidate becomes a draft folder `prompts/vNNN/` (`write_candidate`), the next free
number, with the base version's other files. It is not released: the promotion gate decides
(`teller.improve.promote`), then the registry releases it and the canary takes over.

The paid run is `make improve` (`python -m evals.m8 improve`, row `gepa`).
"""

from __future__ import annotations

import hashlib
import json
import random
import re
import shutil
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import yaml

from teller.improve.guard import check_writable, write_text
from teller.prompts import MANIFEST, PROMPTS_DIR, load_prompts

ROOT = PROMPTS_DIR.parent
LIMITS = ROOT / "src" / "teller" / "limits.yaml"
SIZING = ROOT / "evals" / "sizing.yaml"  # read as a file: src/teller doesn't import evals
RESULTS = ROOT / "results" / "gepa"
ROW = "gepa"
COMPONENTS = ("planner", "executor", "verifier")
_VERSION = re.compile(r"^v(\d{3})$")
Rollout = Callable[[dict[str, Any], dict[str, str]], dict[str, Any]]


@dataclass(frozen=True)
class SearchConfig:
    prompt_version: str
    max_metric_calls: int
    train: dict[str, int]
    val: dict[str, int]
    seed: int
    spend_cap_usd: float

    @classmethod
    def from_config(cls, path: Path = LIMITS, sizing: Path = SIZING) -> SearchConfig:
        d = yaml.safe_load(path.read_text(encoding="utf-8"))["improver"]
        sized = yaml.safe_load(sizing.read_text(encoding="utf-8"))["gepa"]
        return cls(
            prompt_version=str(d["prompt_version"]),
            max_metric_calls=int(sized["max_metric_calls"]),
            train={k: int(v) for k, v in d["train"].items()},
            val={k: int(v) for k, v in d["val"].items()},
            seed=int(d["seed"]),
            spend_cap_usd=float(d["spend_cap_usd"]),
        )


def split_tasks(
    own: Sequence[str], tau: Sequence[str], cfg: SearchConfig | None = None
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """(trainset, valset): 14 + 20 and 10 + 10 by default, disjoint, the same for the same seed."""
    cfg = cfg or SearchConfig.from_config()
    bad = [i for i in [*own, *tau] if i.upper().startswith("H") or "heldout" in i.lower()]
    if bad:
        raise ValueError(f"held-out IDs can't enter the prompt search: {', '.join(bad)}")
    need_own = cfg.train["own"] + cfg.val["own"]
    need_tau = cfg.train["tau"] + cfg.val["tau"]
    if len(set(own)) < need_own or len(set(tau)) < need_tau:
        raise ValueError(
            f"the search needs {need_own} own and {need_tau} τ-bench dev tasks, "
            f"not {len(set(own))} and {len(set(tau))}"
        )
    r = random.Random(cfg.seed)
    o, t = sorted(set(own)), sorted(set(tau))
    r.shuffle(o)
    r.shuffle(t)
    train = [{"kind": "own", "id": i} for i in o[: cfg.train["own"]]]
    train += [{"kind": "tau", "id": i} for i in t[: cfg.train["tau"]]]
    val = [{"kind": "own", "id": i} for i in o[cfg.train["own"] : need_own]]
    val += [{"kind": "tau", "id": i} for i in t[cfg.train["tau"] : need_tau]]
    return train, val


def default_task_ids() -> tuple[list[str], list[str]]:
    """Own dev case IDs and the τ-bench dev task IDs (read at run time)."""
    own = sorted(p.stem for p in (ROOT / "evals" / "cases" / "dev").glob("*.yaml"))
    tau = (ROOT / "evals" / "splits" / "tau_dev.txt").read_text(encoding="utf-8").split()
    return own, tau


def reflection_template(version: str) -> str:
    return str(load_prompts(version)["improve_reflection"])


def seed_candidate(version: str) -> dict[str, str]:
    p = load_prompts(version)
    return {c: str(p[c]) for c in COMPONENTS}


# ---------------------------------------------------------------------------------------------
# The adapter
# ---------------------------------------------------------------------------------------------


def _feedback(r: dict[str, Any]) -> str:
    if r.get("passed"):
        return "The case passed: the bank's state and the required calls were right."
    reasons = r.get("fail_reasons") or ["unknown"]
    return "The case failed. Grader findings: " + "; ".join(str(x) for x in reasons)


class TellerAdapter:
    """GEPA's adapter over Teller rollouts (gepa.core.adapter.GEPAAdapter)."""

    propose_new_texts = None

    def __init__(self, rollout: Rollout, *, cap_usd: float | None = None) -> None:
        self.rollout = rollout
        self.cap_usd = cap_usd
        self.spent = 0.0
        self.exhausted = False
        self.rollouts = 0

    def _one(self, task: dict[str, Any], candidate: dict[str, str]) -> dict[str, Any]:
        if self.cap_usd is not None and self.spent >= self.cap_usd:
            self.exhausted = True
            return {
                "passed": False,
                "score": 0.0,
                "fail_reasons": ["not run: spending cap"],
                "calls": [],
                "cost_usd": 0.0,
            }
        try:
            r = dict(self.rollout(task, dict(candidate)))
        except Exception as e:  # noqa: BLE001 - one failed rollout scores 0, never stops the search
            r = {
                "passed": False,
                "score": 0.0,
                "fail_reasons": [f"error: {type(e).__name__}"],
                "calls": [],
                "cost_usd": float(getattr(e, "cost_usd", 0.0) or 0.0),
            }
        self.rollouts += 1
        self.spent += float(r.get("cost_usd") or 0.0)
        if self.cap_usd is not None and self.spent >= self.cap_usd:
            self.exhausted = True
        return r

    def evaluate(
        self, batch: list[Any], candidate: dict[str, str], capture_traces: bool = False
    ) -> Any:
        from gepa.core.adapter import EvaluationBatch

        results = [self._one(task, candidate) for task in batch]
        scores = [float(r.get("score", 1.0 if r.get("passed") else 0.0)) for r in results]
        outputs = [
            {"passed": bool(r.get("passed")), "task": t["id"]}
            for r, t in zip(results, batch, strict=True)
        ]
        traces = None
        if capture_traces:
            traces = [
                {
                    "task": dict(t),
                    "passed": bool(r.get("passed")),
                    "calls": [str(c) for c in r.get("calls") or []],
                    "fail_reasons": [str(x) for x in r.get("fail_reasons") or []],
                }
                for r, t in zip(results, batch, strict=True)
            ]
        return EvaluationBatch(outputs=outputs, scores=scores, trajectories=traces)

    def make_reflective_dataset(
        self, candidate: dict[str, str], eval_batch: Any, components_to_update: list[str]
    ) -> dict[str, list[dict[str, Any]]]:
        traces = eval_batch.trajectories or []
        out: dict[str, list[dict[str, Any]]] = {}
        for comp in components_to_update:
            out[comp] = [
                {
                    "Inputs": {
                        "task": f"{t['task']['kind']} dev task {t['task']['id']}",
                        "component": comp,
                    },
                    "Generated Outputs": {"tool calls made": ", ".join(t["calls"]) or "none"},
                    "Feedback": _feedback(t),
                }
                for t in traces
            ]
        return out


@dataclass
class SpendStop:
    """A GEPA stop condition: true once the adapter has spent its cap."""

    adapter: TellerAdapter

    def __call__(self, gepa_state: Any) -> bool:
        return bool(self.adapter.exhausted)


# ---------------------------------------------------------------------------------------------
# Candidates on disk
# ---------------------------------------------------------------------------------------------


def next_version(root: Path = PROMPTS_DIR) -> str:
    nums = [int(m.group(1)) for p in root.iterdir() if p.is_dir() and (m := _VERSION.match(p.name))]
    return f"v{max(nums, default=0) + 1:03d}"


def _copy_with(candidate: dict[str, str], base: str, dest: Path, root: Path) -> None:
    unknown = sorted(set(candidate) - set(COMPONENTS))
    if unknown:
        raise ValueError(f"not a search component: {', '.join(unknown)}")
    src = root / base
    for f in sorted(src.iterdir()):
        if f.is_file() and f.name != MANIFEST:
            target = check_writable(dest / f.name, root.parent)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, target)
    for comp, text in candidate.items():
        write_text(dest / f"{comp}.md", text, root.parent)


def write_candidate(candidate: dict[str, str], base: str, *, root: Path = PROMPTS_DIR) -> str:
    """The candidate as the next draft version folder; returns its name. Not released."""
    unknown = sorted(set(candidate) - set(COMPONENTS))
    if unknown:
        raise ValueError(f"not a search component: {', '.join(unknown)}")
    version = next_version(root)
    _copy_with(candidate, base, root / version, root)
    return version


def stage_candidate(candidate: dict[str, str], base: str, *, root: Path = PROMPTS_DIR) -> str:
    """A rollout's copy of the candidate, `prompts/_search/<hash>/`; returns the name that
    `load_prompts` takes. Never a release (the registry ignores folders not named vNNN)."""
    body = json.dumps({"base": base, **candidate}, sort_keys=True, ensure_ascii=False)
    name = "_search/" + hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]
    if not (root / name / "planner.md").is_file():
        _copy_with(candidate, base, root / name, root)
    return name


def reflection_lm(llm: Any) -> Callable[[Any], str]:
    """GEPA's reflection model: the configured `reflection` role through the model client."""

    def call(prompt: Any) -> str:
        messages = (
            prompt if isinstance(prompt, list) else [{"role": "user", "content": str(prompt)}]
        )
        return str(llm.complete("reflection", messages).text or "")

    return call


def run_search(
    *,
    rollout: Rollout,
    reflection: Callable[[Any], str],
    cfg: SearchConfig | None = None,
    own: Sequence[str] | None = None,
    tau: Sequence[str] | None = None,
    cap_usd: float | None = None,
    out: Path = RESULTS,
    run_dir: Path | None = None,
) -> dict[str, Any]:
    """One search. Writes the best candidate as a draft version when it beats the seed on the
    validation set, and `results/gepa/summary.json`. Returns the summary."""
    from gepa.api import optimize

    cfg = cfg or SearchConfig.from_config()
    if own is None or tau is None:
        own, tau = default_task_ids()
    train, val = split_tasks(own, tau, cfg)
    adapter = TellerAdapter(rollout, cap_usd=cap_usd if cap_usd is not None else cfg.spend_cap_usd)
    seed = seed_candidate(cfg.prompt_version)
    result: Any = optimize(
        seed_candidate=seed,
        trainset=train,
        valset=val,
        adapter=cast(Any, adapter),
        reflection_lm=cast(Any, reflection),
        max_metric_calls=cfg.max_metric_calls,
        reflection_prompt_template=reflection_template(cfg.prompt_version),
        stop_callbacks=[SpendStop(adapter)],
        run_dir=str(run_dir) if run_dir else None,
        display_progress_bar=False,
        seed=cfg.seed,
    )
    scores = list(result.val_aggregate_scores)
    best = {str(k): str(v) for k, v in dict(result.best_candidate).items()}
    improved = scores[result.best_idx] > scores[0] and best != seed
    version = write_candidate(best, cfg.prompt_version) if improved else None
    summary = {
        "base": cfg.prompt_version,
        "draft_version": version,
        "seed_val_score": scores[0],
        "best_val_score": scores[result.best_idx],
        "candidates": len(result.candidates),
        "metric_calls": result.total_metric_calls,
        "rollouts": adapter.rollouts,
        "spent_usd": round(adapter.spent, 6),
        "stopped_by_cap": adapter.exhausted,
        "train": [t["id"] for t in train],
        "val": [t["id"] for t in val],
        "components": list(COMPONENTS),
    }
    write_text(out / "summary.json", json.dumps(summary, indent=1, ensure_ascii=False) + "\n")
    return summary

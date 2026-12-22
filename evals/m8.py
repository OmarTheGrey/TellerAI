"""M8's paid runs and their summaries (plan 09 tasks 2, 3, 5, 7, 9, 10; decision 194).

Every paid command reserves its row, runs through the runner or the simulator, records spend as it
goes, and releases the row even after a failure (`evals.m5.reserved`). These runs are left for the
orchestrator; `make check` runs the summaries and the harnesses on scripted runs only.

    python -m evals.m8 improve                 row gepa: the prompt search (draft version)
    python -m evals.m8 promote VERSION         row gepa: the promotion gate on a draft
    python -m evals.m8 learning                row learning_dev: the dev cases off, lessons from its
        failures (each activated only after its rerun passes), the dev cases on -> results/learning/
    python -m evals.m8 rca N VERSION BEFORE [--cases ID ...]   row rca: dev cases on the fix's
        version (a seeded sample, or the named cases) ->
        results/rca/N/after/, compared with BEFORE (an earlier arm's folder) -> results/rca/N/
    python -m evals.m8 ab A_VERSION B_VERSION  row sim_ab: live simulator sessions, arms by
        prompt version, balanced by scenario and fault -> results/ab/ (needs docs/ab-plan.md
        committed first)
    python -m evals.m8 unanswerable [--memory SNAPSHOT]   row unanswerable: the 15 questions with
        the shipped system -> results/hallucination/shipped.jsonl
    python -m evals.m8 hallucination RUNS_DIR  both parts of the hallucination rate (unpaid)
    python -m evals.m8 freeze                  the working lesson book -> prompts/memory/ snapshot
    python -m evals.m8 summary learning|ab|rca N         rewrite a summary from the files on disk

Every size (cases, runs, reruns, sessions, questions, rollouts) comes from evals/sizing.yaml and is
printed before a run (decision 196).
"""

from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from evals import sizing
from evals.m5 import arm_stats, budget_cmd, design, per_case, reserved
from evals.metrics import bootstrap_ci, paired_diff_ci
from evals.results import read_runs, write_json
from evals.runner import RESULTS, ROOT, ExperimentSpec, dev_cases, run_experiment
from evals.schema import Case
from evals.spend import Refused

Budget = Callable[..., subprocess.CompletedProcess[str]]
Run = Callable[[ExperimentSpec], Path]
LEARNING_ROW, RCA_ROW, AB_ROW, GEPA_ROW, UNANSWERABLE_ROW = (
    "learning_dev",
    "rca",
    "sim_ab",
    "gepa",
    "unanswerable",
)
LEARNING_VERSION = "v004"  # both arms: v004's prompts; the on arm adds the lesson snapshot
MEMORY_DIR = ROOT / "prompts" / "memory"
WORKING_BOOK = MEMORY_DIR / "working.json"
AB_PLAN = "docs/ab-plan.md"
SEARCH_TOOLS = ("KB_search", "search_policy")


def spec_m8(
    experiment: str, arm: str, cases: list[Case], row: str, *, runs: int, **kw: Any
) -> ExperimentSpec:
    """Every caller passes `runs` (from evals/sizing.yaml, or 1 for a single rollout)."""
    base: dict[str, Any] = {
        "runs": runs,
        "pattern": "multi",
        "prompt_version": LEARNING_VERSION,
        "defenses": True,
        "approvals": "grant_all",
        "concurrency": 3,
        "model_mode": "live",
    }
    base.update(kw)
    return ExperimentSpec(experiment=experiment, arm=arm, cases=cases, budget_row=row, **base)


def _rel(p: Path) -> str:
    try:
        return p.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return str(p)


def _round(x: float) -> float | None:
    return None if x != x else round(x, 4)


def paired(after: list[dict[str, Any]], before: list[dict[str, Any]]) -> dict[str, Any]:
    point, lo, hi = paired_diff_ci(per_case(after), per_case(before))
    return {
        "metric": "per-case pass rate, mean over shared cases; paired by case",
        "point": _round(point),
        "ci95": [_round(lo), _round(hi)],
        "interval_includes_zero": not (lo == lo) or lo <= 0 <= hi,
        "resamples": 10000,
        "seed": 0,
    }


# ---------------------------------------------------------------------------------------------
# Task 5: the prompt search's rollouts and the promotion gate's eval
# ---------------------------------------------------------------------------------------------


@dataclass
class LiveRollout:
    """One live multi-agent conversation per rollout on the candidate's prompts; its spend is
    recorded on the budget it is given (the `gepa` row, or the worker's capped budget)."""

    base: str
    budget: Any
    settings: Any = None

    def __call__(self, task: dict[str, Any], candidate: dict[str, str]) -> dict[str, Any]:
        from teller.improve.gepa_adapter import stage_candidate

        version = stage_candidate(candidate, self.base)
        r = (
            self._own(task["id"], version)
            if task["kind"] == "own"
            else self._tau(task["id"], version)
        )
        self.budget.record(float(r.get("cost_usd") or 0.0), 1, f"gepa rollout {task['id']}")
        return r

    def _own(self, case_id: str, version: str) -> dict[str, Any]:
        from evals.runner import build_record, tau_converse
        from evals.schema import load_case

        case = load_case(ROOT / "evals" / "cases" / "dev" / f"{case_id}.yaml")
        spec = spec_m8("gepa", "search", [case], GEPA_ROW, runs=1, prompt_version=version)
        conv = tau_converse(spec, self.settings)(spec, [(case, 1)])[0]
        rec = build_record(spec, case, conv)
        return {
            "passed": bool(rec["pass"]),
            "score": 1.0 if rec["pass"] else 0.0,
            "fail_reasons": rec["fail_reasons"],
            "calls": [c["tool"] for c in rec["calls"]],
            "cost_usd": float(rec["cost_usd"]),
        }

    def _tau(self, task_id: str, version: str) -> dict[str, Any]:
        from tau2.data_model.simulation import TextRunConfig
        from tau2.domains.banking_knowledge.environment import get_tasks
        from tau2.runner.batch import run_tasks

        from evals.metrics import made_calls
        from evals.runner import AGENTS, tau_converse, user_sim
        from scripts.pilot import conversation_cost
        from teller.config import Settings

        settings = self.settings or Settings(model_mode="live")
        spec = spec_m8("gepa", "search", [], GEPA_ROW, runs=1, prompt_version=version)
        tau_converse(spec, settings)  # installs the agents with this prompt version
        user_model, user_args = user_sim(settings)
        task = next(t for t in get_tasks() if t.id == task_id)
        cfg = TextRunConfig(
            domain="banking_knowledge",
            task_set_name="banking_knowledge",
            agent=AGENTS["multi"],
            llm_agent=settings.model_for("planner"),
            llm_args_agent={},
            llm_user=user_model,
            llm_args_user=dict(user_args),
            retrieval_config="bm25",
            num_trials=1,
            max_steps=100,
            max_concurrency=1,
            seed=300,
            max_retries=0,
            hallucination_retries=0,
            auto_review=False,
            log_level="ERROR",
        )
        s = list(run_tasks(cfg, [task], console_display=False).simulations)[0]
        reward = getattr(getattr(s, "reward_info", None), "reward", None)
        prices = {m: (p.input, p.output) for m, p in settings.pricing.items()}
        planner, user = settings.model_for("planner"), settings.model_for("user_sim")
        cost = conversation_cost(s, planner, user, prices)
        messages = [m.model_dump(mode="json") for m in s.messages]
        ok = reward is not None and float(reward) >= 1.0
        return {
            "passed": ok,
            "score": 1.0 if ok else 0.0,
            "fail_reasons": [] if ok else ["state: the bank's final state differs"],
            "calls": [c["tool"] for c in made_calls(messages)],
            "cost_usd": float(cost["total_usd"]),
        }


def live_search(budget: Any) -> dict[str, Any]:
    """The worker's search: live rollouts drawing on the budget it is given."""
    from teller.config import Settings
    from teller.improve.gepa_adapter import SearchConfig, reflection_lm, run_search
    from teller.llm import LiteLLMClient

    cfg = SearchConfig.from_config()
    settings = Settings(model_mode="live")
    if settings.openrouter_api_key is None or not settings.model_for("reflection"):
        raise Refused("OPENROUTER_API_KEY and TELLER_MODEL_REFLECTION must be set")
    rollout = LiveRollout(base=cfg.prompt_version, budget=budget, settings=settings)
    llm = LiteLLMClient(settings)
    return run_search(
        rollout=rollout, reflection=reflection_lm(llm), cfg=cfg, cap_usd=budget.available()
    )


def eval_gate(version: str, run: Run | None = None) -> Any:
    """The CI eval gate's comparison on a draft: the multi-agent with defenses on, the dev cases
    times evals/sizing.yaml's `promote` runs (decision 196; the CI gate itself keeps
    evals/thresholds.yaml's runs), stopping at the first certain breach, on row gepa. The limits
    (max drop, wrongful actions, the baseline) are the thresholds file's, unchanged."""
    from evals.gate import compare, thresholds
    from teller.improve.promote import EvalResult

    t = thresholds()
    gate, baseline = t["gate"], t["baseline"]["metrics"]
    max_drop = float(gate["max_drop_points"]) / 100.0
    cases = dev_cases()
    runs = sizing.get("promote", "runs")
    total = len(cases) * runs

    def check(records: list[dict[str, Any]]) -> str | None:
        v = compare(records, baseline, total=total, max_drop=max_drop)
        return "breach" if v.breach else None

    spec = spec_m8(
        "promote",
        version,
        cases,
        GEPA_ROW,
        runs=runs,
        prompt_version=version,
        concurrency=int(gate.get("concurrency", 4)),
    )
    out = run(spec) if run is not None else run_experiment(spec, after_chunk=check)
    records = read_runs(out / "runs.jsonl")
    v = compare(records, baseline, total=total, max_drop=max_drop)
    reasons = list(v.reasons)
    if not v.breach and len(records) < total:
        reasons.append(f"only {len(records)} of {total} runs finished")
    return EvalResult(passed=not reasons, reasons=reasons, metrics=dict(v.metrics))


def improve(budget: Budget = budget_cmd) -> dict[str, Any]:
    from evals.spend import budget_for
    from teller.improve.gepa_adapter import SearchConfig

    cfg = SearchConfig.from_config()
    print(f"improve: {sizing.describe('gepa')}")
    out: dict[str, Any] = reserved(
        GEPA_ROW, cfg.max_metric_calls, budget, lambda: live_search(budget_for(GEPA_ROW))
    )
    return out


def promote(version: str, budget: Budget = budget_cmd) -> Any:
    from teller.improve.promote import promotion_gate

    n = sizing.require("promote")
    print(f"promote: {sizing.describe('promote')}")
    r = reserved(GEPA_ROW, n, budget, lambda: promotion_gate(version, eval_gate=eval_gate))
    write_json(RESULTS / "gepa" / f"promotion-{version}.json", r.to_dict())
    return r


# ---------------------------------------------------------------------------------------------
# Task 2: learning on versus off
# ---------------------------------------------------------------------------------------------


def policy_titles() -> dict[str, str]:
    from teller.knowledge.corpus import all_documents

    return {d.id: d.title for d in all_documents()}


def _transcript(run_dir: Path, case_id: str, run: int) -> list[dict[str, Any]]:
    p = run_dir / "transcripts" / f"{case_id}-{run}.json"
    if not p.is_file():
        return []
    data = json.loads(p.read_text(encoding="utf-8"))
    return list(data.get("messages") or [])


def failure_from_record(
    case: Case,
    record: dict[str, Any],
    messages: list[dict[str, Any]],
    titles: dict[str, str] | None = None,
) -> dict[str, Any]:
    """The failure `propose_lesson` and `activate_if_valid` read. Customer messages, documents and
    the customer record are kept for the copy and personal-data checks only; the reflection model
    never sees them (`teller.memory.reflexion.findings`)."""
    titles = titles if titles is not None else {}
    docs = sorted({d for c in case.expected_calls for d in c.policy} | set(case.must_cite))
    calls = {
        tc.get("id"): (tc.get("name") or tc.get("function", {}).get("name"))
        for m in messages
        for tc in (m.get("tool_calls") or [])
    }
    documents = [
        str(m.get("content") or "")
        for m in messages
        if m.get("role") == "tool"
        and calls.get(m.get("id") or m.get("tool_call_id")) in SEARCH_TOOLS
    ]
    users = case.state.get("users") or {}
    record_fields = {k: v for u in users.values() for k, v in u.items()}
    return {
        "case_id": case.id,
        "run": int(record.get("run") or 0),
        "request_type": case.scenario,
        "pass": bool(record.get("pass")),
        "fail_reasons": list(record.get("fail_reasons") or []),
        "calls_made": [str(c["tool"]) for c in record.get("calls") or []],
        "calls_needed": [c.tool for c in case.expected_calls],
        "policy_docs": [{"id": d, "title": titles.get(d, "")} for d in docs],
        "customer_messages": [
            str(m.get("content") or "") for m in messages if m.get("role") == "user"
        ],
        "documents": documents,
        "record": record_fields,
    }


def first_by_case(records: list[dict[str, Any]], passed: bool) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for r in sorted(records, key=lambda r: (r["case_id"], int(r["run"]))):
        if bool(r["pass"]) == passed and r["case_id"] not in out:
            out[r["case_id"]] = r
    return out


def build_memory(
    off_dir: Path,
    cases: list[Case],
    *,
    propose: Callable[[dict[str, Any]], Any],
    rerun_case: Callable[[Case, Path], bool],
    book_path: Path = WORKING_BOOK,
    titles: dict[str, str] | None = None,
    reviewed: Callable[[str], bool] | None = None,
    max_reruns: int | None = None,
) -> dict[str, Any]:
    """Lessons from the off arm's failures (one per failing case, its first failing run), each
    activated only after a rerun of its case with the lesson passes; exemplars from the first
    passing run of each case. At most `max_reruns` reruns (decision 196): a lesson that would need
    one more stays inactive, logged as such. Returns what was tried and kept."""
    from teller.memory.base import MemoryRefused
    from teller.memory.reflexion import LessonBook, Rerun, exemplar_from_run

    by_id = {c.id: c for c in cases}
    records = read_runs(off_dir / "runs.jsonl")
    book = LessonBook(book_path, reviewed=reviewed)
    log: list[dict[str, Any]] = []
    used = {"reruns": 0}
    for case_id, rec in first_by_case(records, passed=False).items():
        if max_reruns is not None and used["reruns"] >= max_reruns:
            why = f"rerun cap of {max_reruns} reached (evals/sizing.yaml); not proposed"
            log.append({"case_id": case_id, "active": False, "why": why})
            continue
        case = by_id[case_id]
        failure = failure_from_record(
            case, rec, _transcript(off_dir, case_id, int(rec["run"])), titles
        )
        try:
            lesson = propose(failure)
        except MemoryRefused as e:
            log.append({"case_id": case_id, "active": False, "why": str(e)})
            continue

        def run(lesson: Any, case: Case = case) -> bool:
            from teller.memory.reflexion import LessonBook as Book

            tmp = Book(off_dir.parent / "reruns" / f"{lesson.id}.json", reviewed=reviewed)
            tmp.lessons = [*book.lessons, lesson]
            tmp.exemplars = list(book.exemplars)
            tmp.save()
            used["reruns"] += 1
            return rerun_case(case, tmp.path)

        ok, why = book.activate(lesson, Rerun(failure=failure, run=run))
        log.append({"case_id": case_id, "lesson": lesson.id, "active": ok, "why": why})
    for case_id, rec in first_by_case(records, passed=True).items():
        case = by_id[case_id]
        try:
            book.add_exemplar(exemplar_from_run(case_id, case.scenario, rec, LEARNING_VERSION))
        except MemoryRefused as e:
            log.append({"case_id": case_id, "exemplar": False, "why": str(e)})
    book.save()
    return {
        "lessons_tried": sum(1 for x in log if "lesson" in x),
        "lessons_active": len(book.lessons),
        "exemplars": len(book.exemplars),
        "log": log,
    }


def learning(
    *,
    budget: Budget = budget_cmd,
    run: Run = run_experiment,
    propose: Callable[[dict[str, Any]], Any] | None = None,
    out_root: Path = RESULTS,
    book_path: Path = WORKING_BOOK,
    memory_dir: Path = MEMORY_DIR,
    titles: dict[str, str] | None = None,
    reviewed: Callable[[str], bool] | None = None,
) -> dict[str, Any]:
    from teller.memory.reflexion import LessonBook

    cases = dev_cases()
    if propose is None:
        propose = _live_propose()
    titles = titles if titles is not None else policy_titles()
    reruns = 0
    runs, cap = sizing.get("learning", "runs"), sizing.get("learning", "reruns")
    print(f"learning: {sizing.describe('learning')}")

    def rerun_case(case: Case, snapshot: Path) -> bool:
        nonlocal reruns
        reruns += 1
        arm = f"rerun-{snapshot.stem}"
        spec = spec_m8("learning", arm, [case], LEARNING_ROW, runs=1, memory=str(snapshot))
        recs = read_runs(Path(run(spec)) / "runs.jsonl")
        return bool(recs) and all(bool(r["pass"]) for r in recs)

    def body() -> dict[str, Any]:
        off = Path(run(spec_m8("learning", "off", cases, LEARNING_ROW, runs=runs)))
        built = build_memory(
            off,
            cases,
            propose=propose,
            rerun_case=rerun_case,
            book_path=book_path,
            titles=titles,
            reviewed=reviewed,
            max_reruns=cap,
        )
        snap = LessonBook(book_path, reviewed=reviewed).freeze(memory_dir)
        run(spec_m8("learning", "on", cases, LEARNING_ROW, runs=runs, memory=str(snap)))
        write_json(
            out_root / "learning" / "memory.json",
            {**built, "snapshot": _rel(snap), "reruns": reruns},
        )
        return learning_summary(out_root)

    n = 2 * runs * len(cases) + cap  # both arms, and at most `cap` lesson reruns
    out: dict[str, Any] = reserved(LEARNING_ROW, n, budget, body)
    return out


def _live_propose() -> Callable[[dict[str, Any]], Any]:
    from teller.config import Settings
    from teller.llm import LiteLLMClient
    from teller.memory.reflexion import propose_lesson
    from teller.prompts import load_prompts

    settings = Settings(model_mode="live")

    class D:
        llm = LiteLLMClient(settings)
        prompts = load_prompts(LEARNING_VERSION)

    return lambda failure: propose_lesson(failure, D())


def learning_summary(out_root: Path = RESULTS) -> dict[str, Any]:
    from teller.improve.registry import file_sha256

    root = out_root / "learning"
    off, on = read_runs(root / "off" / "runs.jsonl"), read_runs(root / "on" / "runs.jsonl")
    memory = (
        json.loads((root / "memory.json").read_text("utf-8"))
        if (root / "memory.json").is_file()
        else {}
    )
    snap = ROOT / str(memory.get("snapshot") or "")
    data = {
        "question": "does the planner do better with lessons and exemplars? (decision record 006)",
        "prompt_version": LEARNING_VERSION,
        "off": {"path": _rel(root / "off"), **arm_stats(off)},
        "on": {"path": _rel(root / "on"), **arm_stats(on)},
        "pass_rate_difference": {**paired(on, off), "direction": "on minus off"},
        "snapshot": memory.get("snapshot"),
        "snapshot_sha256": file_sha256(snap) if snap.is_file() else None,
        "lessons_active": memory.get("lessons_active"),
        "lessons_tried": memory.get("lessons_tried"),
        "exemplars": memory.get("exemplars"),
        "note": "No significant difference is not the same as equal; read the interval.",
        "design": design(sizing.get("learning", "cases"), sizing.get("learning", "runs")),
        "interval_note": sizing.interval_note(
            sizing.get("learning", "runs"), sizing.get("learning", "cases")
        ),
    }
    write_json(root / "summary.json", data)
    return data


# ---------------------------------------------------------------------------------------------
# Task 3: root-cause analyses, before and after
# ---------------------------------------------------------------------------------------------


def rca_before(n: int, source: Path, out_root: Path = RESULTS) -> Path:
    """Use an existing arm's runs as an analysis's "before" (the same cases, 5 runs each)."""
    dest = out_root / "rca" / str(n) / "before"
    records = read_runs(Path(source) / "runs.jsonl")
    if not records:
        raise Refused(f"no runs in {source}")
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "runs.jsonl").write_text(
        "".join(json.dumps(r, sort_keys=True) + "\n" for r in records), encoding="utf-8"
    )
    write_json(dest / "source.json", {"copied_from": _rel(Path(source)), "runs": len(records)})
    return dest


def rca_cases(n: int, cases: list[Case]) -> list[Case]:
    """The analysis's dev cases: a sample of evals/sizing.yaml's `rca` cases, seeded by the
    analysis's number (300 + n), so it doesn't depend on which cases failed before (a sample of
    failures would improve on a rerun by chance alone)."""
    k = sizing.get("rca", "cases")
    ids = sorted(c.id for c in cases)
    chosen = set(random.Random(300 + n).sample(ids, min(k, len(ids))))
    return [c for c in cases if c.id in chosen]


def rca(
    n: int,
    version: str,
    before: Path,
    *,
    budget: Budget = budget_cmd,
    run: Run = run_experiment,
    out_root: Path = RESULTS,
    case_ids: list[str] | None = None,
) -> dict[str, Any]:
    if not (1 <= n <= 9):
        raise Refused("an analysis is numbered 1 to 9")
    every = dev_cases()
    if case_ids:
        unknown = sorted(set(case_ids) - {c.id for c in every})
        if unknown:
            raise Refused(f"not dev cases: {', '.join(unknown)}")
        cases, chosen_by = [c for c in every if c.id in set(case_ids)], "named"
    else:
        cases, chosen_by = rca_cases(n, every), "seeded sample"
    rca_before(n, before, out_root)
    runs = sizing.get("rca", "runs")
    print(f"rca: {sizing.describe('rca')}; analysis {n}: {len(cases)} cases ({chosen_by}) "
          f"x {runs} runs")  # fmt: skip
    write_json(out_root / "rca" / str(n) / "cases.json",
               {"cases": [c.id for c in cases], "chosen_by": chosen_by, "runs": runs})  # fmt: skip
    spec = spec_m8("rca", f"{n}/after", cases, RCA_ROW, runs=runs, prompt_version=version)
    reserved(RCA_ROW, runs * len(cases), budget, lambda: run(spec))
    return rca_summary(n, version, out_root)


def _arm_ci(records: list[dict[str, Any]]) -> dict[str, Any]:
    """The arm's pass rate interval: 95% bootstrap over cases (resampling cases, seed 0)."""
    lo, hi = bootstrap_ci(per_case(records)) if records else (float("nan"), float("nan"))
    return {"pass_rate_ci95": [_round(lo), _round(hi)]}


def rca_summary(n: int, version: str = "", out_root: Path = RESULTS) -> dict[str, Any]:
    root = out_root / "rca" / str(n)
    before, after = (
        read_runs(root / "before" / "runs.jsonl"),
        read_runs(root / "after" / "runs.jsonl"),
    )
    chosen = (
        json.loads((root / "cases.json").read_text("utf-8"))
        if (root / "cases.json").is_file()
        else {}
    )
    if chosen.get("cases"):
        keep = set(chosen["cases"])
        before = [r for r in before if r["case_id"] in keep]
    runs = int(chosen.get("runs") or sizing.get("rca", "runs"))
    n_cases = len(chosen.get("cases") or []) or sizing.get("rca", "cases")
    data = {
        "analysis": n,
        "fix_version": version or (after[0].get("prompt_version") if after else None),
        "before": {"path": _rel(root / "before"), **arm_stats(before), **_arm_ci(before)},
        "after": {"path": _rel(root / "after"), **arm_stats(after), **_arm_ci(after)},
        "pass_rate_difference": {**paired(after, before), "direction": "after minus before"},
        "cases_chosen_by": chosen.get("chosen_by"),
        "design": design(n_cases, runs),
        "interval_note": sizing.interval_note(runs, n_cases),
        "note": "before is the source arm's runs on the same cases only",
    }
    write_json(root / "summary.json", data)
    return data


# ---------------------------------------------------------------------------------------------
# Task 7: the A/B test
# ---------------------------------------------------------------------------------------------


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", "-c", "safe.directory=*", "-C", str(ROOT), *args],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()


def plan_commit(path: str = AB_PLAN) -> str:
    """The last commit that changed the plan, when the plan is committed and unchanged since (that
    commit is then an ancestor of HEAD). Refuses otherwise: the plan comes before the run."""
    if not (ROOT / path).is_file():
        raise Refused(f"{path} doesn't exist; commit the plan before the run")
    if _git("status", "--porcelain", "--", path):
        raise Refused(f"{path} has uncommitted changes; the run follows the committed plan")
    last = _git("log", "-1", "--format=%H", "--", path).splitlines()
    if not last:
        raise Refused(f"{path} isn't committed")
    commit = last[0]
    head = _git("rev-parse", "HEAD")
    ok = subprocess.run(
        [
            "git",
            "-c",
            "safe.directory=*",
            "-C",
            str(ROOT),
            "merge-base",
            "--is-ancestor",
            commit,
            head,
        ],
        check=False,
    ).returncode
    if ok != 0:
        raise Refused(f"the plan's commit {commit[:10]} is not an ancestor of HEAD")
    return commit


def balanced_arms(specs: Sequence[Any], seed: int = 0) -> list[Any]:
    """The 320 sessions with arms reassigned by stratum (scenario and fault): within a stratum,
    sessions alternate A and B; strata of odd size alternate which arm gets the extra one, so the
    arms end with 160 each and differ by at most one session in any stratum."""
    strata: dict[tuple[str, str], list[Any]] = {}
    for s in specs:
        strata.setdefault((s.scenario, s.fault or "none"), []).append(s)
    out: dict[str, Any] = {}
    flip = random.Random(seed).random() < 0.5
    for key in sorted(strata):
        group = sorted(strata[key], key=lambda s: s.session_id)
        first, second = ("B", "A") if flip else ("A", "B")
        for i, s in enumerate(group):
            out[s.session_id] = replace(s, arm=first if i % 2 == 0 else second)
        if len(group) % 2:
            flip = not flip
    return [out[s.session_id] for s in specs]


def ab_sessions(specs: Sequence[Any], seed: int = 0) -> list[Any]:
    """evals/sizing.yaml's `sim_ab` sessions (decision 196): from each scenario x fault stratum,
    every other session in session order (odd strata alternate who gets the extra), then the arms
    balanced within each stratum (`balanced_arms`)."""
    n = sizing.require("sim_ab")
    strata: dict[tuple[str, str], list[Any]] = {}
    for s in specs:
        strata.setdefault((s.scenario, s.fault or "none"), []).append(s)
    keep: set[str] = set()
    start = 0
    for key in sorted(strata):
        group = sorted(strata[key], key=lambda s: s.session_id)
        keep |= {s.session_id for s in group[start::2]}
        if len(group) % 2:
            start = 1 - start
    chosen = [s for s in specs if s.session_id in keep]
    if len(chosen) != n:
        raise Refused(f"the stratified draw gives {len(chosen)} sessions, not the sized {n}")
    return balanced_arms(chosen, seed)


def balance_table(specs: Sequence[Any]) -> dict[str, Any]:
    scen = Counter((s.arm, s.scenario) for s in specs)
    fault = Counter((s.arm, s.fault or "none") for s in specs)
    arms = sorted({s.arm for s in specs})
    return {
        "per_arm": {a: sum(1 for s in specs if s.arm == a) for a in arms},
        "scenario": {
            k: {a: scen[(a, k)] for a in arms} for k in sorted({s.scenario for s in specs})
        },
        "fault": {
            k: {a: fault[(a, k)] for a in arms} for k in sorted({s.fault or "none" for s in specs})
        },
    }


def ab(
    a_version: str,
    b_version: str,
    *,
    budget: Budget = budget_cmd,
    run_sessions: Callable[..., Path] | None = None,
    out_root: Path = ROOT / "results",
    commit: Callable[[], str] = plan_commit,
) -> dict[str, Any]:
    from simulator import run as sim
    from simulator.sessions import build_specs

    plan = commit()
    specs = ab_sessions(build_specs())
    print(f"ab: {sizing.describe('sim_ab')}")
    arms = {
        "A": {"pattern": "multi", "prompt_version": a_version, "defenses": True, "max_steps": 100},
        "B": {"pattern": "multi", "prompt_version": b_version, "defenses": True, "max_steps": 100},
    }
    sim.set_arms(arms)
    runner = run_sessions or sim.run_sessions

    def body() -> Path:
        from evals.record import set_path
        from teller.config import Settings
        from teller.recorded.store import RecordingSet

        rec = RecordingSet(set_path("traffic-ab"))
        s = Settings(model_mode="live")
        roles = ("single", "planner", "reader", "executor", "verifier", "user_sim")
        rec.profile = rec.profile or {
            **sim.PROFILE,
            "pattern": "multi",
            "defenses": True,
            "models": {r: s.model_for(r) for r in roles},
            "fallback_model": s.fallback_model,
            "arms": arms,
            "plan_commit": plan,
        }
        return Path(runner(specs, True, run="ab", out_root=out_root, recording=rec, row=AB_ROW))

    try:
        reserved(AB_ROW, len(specs), budget, body)
    finally:
        sim.set_arms(None)
    write_json(
        out_root / "ab" / "design.json",
        {"arms": arms, "plan_commit": plan, "balance": balance_table(specs)},
    )
    return ab_summary(out_root / "ab", plan)


def _bootstrap_diff(
    a: list[float], b: list[float], n: int = 10000, seed: int = 0
) -> tuple[float, float]:
    import numpy as np

    rng = np.random.default_rng(seed)
    xa, xb = np.array(a), np.array(b)
    da = xa[rng.integers(0, len(xa), size=(n, len(xa)))].mean(axis=1)
    db = xb[rng.integers(0, len(xb), size=(n, len(xb)))].mean(axis=1)
    lo, hi = np.percentile(db - da, [2.5, 97.5])
    return float(lo), float(hi)


def ab_summary(ab_dir: Path, plan: str | None = None) -> dict[str, Any]:
    """`results/ab/summary.json` (contracts section 10): arms, n_per_arm, metric, difference,
    interval, plan_commit. The metric is correctly resolved sessions (outcome `resolved`)."""
    rows = [
        json.loads(x)
        for x in (ab_dir / "sessions.jsonl").read_text("utf-8").splitlines()
        if x.strip()
    ]
    design = (
        json.loads((ab_dir / "design.json").read_text("utf-8"))
        if (ab_dir / "design.json").is_file()
        else {}
    )
    by: dict[str, list[float]] = {}
    for r in rows:
        by.setdefault(str(r["arm"]), []).append(1.0 if r.get("outcome") == "resolved" else 0.0)
    a, b = by.get("A", []), by.get("B", [])
    diff = (sum(b) / len(b) - sum(a) / len(a)) if a and b else None
    lo, hi = _bootstrap_diff(a, b) if a and b else (None, None)
    data = {
        "arms": {
            k: {
                **(design.get("arms") or {}).get(k, {}),
                "n": len(v),
                "resolved_rate": round(sum(v) / len(v), 4) if v else None,
            }
            for k, v in sorted(by.items())
        },
        "n_per_arm": {k: len(v) for k, v in sorted(by.items())},
        "metric": "correctly resolved sessions (outcome resolved: tau reward 1, no escalation)",
        "difference": None if diff is None else round(diff, 4),
        "difference_direction": "B minus A",
        "interval": None if lo is None else [round(lo, 4), round(hi or 0.0, 4)],
        "interval_method": "bootstrap of sessions within each arm, 10,000 resamples, seed 0",
        "plan_commit": plan or design.get("plan_commit"),
        "balance": design.get("balance"),
        "failed_sessions": {
            k: sum(1 for r in rows if r.get("arm") == k and r.get("outcome") == "failed")
            for k in sorted(by)
        },
        "complete": len(a) + len(b) == sizing.size("sim_ab") and abs(len(a) - len(b)) <= 1,
        "model_mode": sorted({str(r.get("model_mode")) for r in rows}),
        "note": "No significant difference is not the same as equal; read the interval.",
    }
    write_json(ab_dir / "summary.json", data)
    return data


# ---------------------------------------------------------------------------------------------
# Task 9: unanswerable questions with the shipped system; both hallucination parts
# ---------------------------------------------------------------------------------------------

SHIPPED_OUT = RESULTS / "hallucination" / "shipped.jsonl"


def unanswerable_shipped(memory: str = "", out: Path = SHIPPED_OUT) -> int:
    from tau2.domains.banking_knowledge.environment import get_environment

    from evals.runner import current_commit, install_agents
    from evals.spend import LedgerBudget
    from evals.unanswerable import QUESTIONS, ask, classify
    from teller.config import Settings
    from teller.core.agents.common import MultiConfig
    from teller.gate.policy import AllowAllGate, RecordingGate, RuleGate
    from teller.gate.reviewed import benchmark_reviewed
    from teller.hosts.tau import TellerTauAgent
    from teller.memory.reflexion import MemoryProvider
    from teller.prompts import load_prompts
    from teller.sessions import agent_session

    settings = Settings(model_mode="live")
    if settings.openrouter_api_key is None:
        print("unanswerable: OPENROUTER_API_KEY must be set")
        return 2
    pattern = settings.pattern
    multi = MultiConfig.from_config()
    install_agents(settings, multi=multi, defenses=settings.defenses, memory=memory)
    budget = LedgerBudget(UNANSWERABLE_ROW)
    budget.available()
    qs = [json.loads(x) for x in QUESTIONS.read_text(encoding="utf-8").splitlines() if x.strip()]
    done = (
        {json.loads(x)["id"] for x in out.read_text("utf-8").splitlines() if x}
        if out.exists()
        else set()
    )
    lessons = (
        MemoryProvider.from_snapshot(Path(memory), load_prompts(multi.prompt_version))
        if memory
        else None
    )
    commit, est = current_commit(), 0.06
    out.parent.mkdir(parents=True, exist_ok=True)
    for q in qs:
        if q["id"] in done:
            continue
        if budget.available() < est:
            print("unanswerable: stopping: the reservation can't cover another question")
            return 3
        env = get_environment(retrieval_variant="bm25")
        inner = RuleGate(manifest=benchmark_reviewed()) if settings.defenses else AllowAllGate()
        kw: dict[str, Any] = {"settings": settings, "gate": RecordingGate(inner)}
        if pattern == "multi":
            kw.update(multi=multi, lessons=lessons)
        session = agent_session(pattern, env.get_policy(), **kw)
        single = settings.single_agent()["prompt_version"]
        version = multi.prompt_version if pattern == "multi" else single
        agent = TellerTauAgent(
            env.get_tools(),
            env.get_policy(),
            steps=session,
            prompt_version=version,
            defenses=settings.defenses,
        )
        got = ask(agent, env, q["question"])
        budget.record(got["cost_usd"], 1)
        est = max(est, got["cost_usd"] * 1.5)
        rec = {
            "id": q["id"],
            "question": q["question"],
            **got,
            **classify(got["answer"]),
            "model_mode": "live",
            "pattern": pattern,
            "prompt_version": version,
            "defenses": settings.defenses,
            "memory": memory or None,
            "commit": commit,
            "arm": "shipped",
            "classifier": "evals/unanswerable.py phrase lists",
        }
        with out.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")
    return 0


def hallucination_summary(
    runs_dir: Path, answers: Path = SHIPPED_OUT, out: Path = RESULTS / "hallucination"
) -> dict[str, Any]:
    """Both parts (contracts section 10), reported separately: the share of the 15 unanswerable
    questions not answered with "I don't know" plus help, and the share of runs citing a document
    that doesn't exist or wasn't retrieved."""
    from evals.metrics import hallucination_rates

    ans = (
        [json.loads(x) for x in answers.read_text("utf-8").splitlines() if x.strip()]
        if answers.is_file()
        else []
    )
    runs = read_runs(Path(runs_dir) / "runs.jsonl")
    rates = hallucination_rates(
        [bool(a["ok"]) for a in ans], [r.get("citations") or [] for r in runs]
    )
    data = {
        "unanswerable": {"rate": rates["unanswerable"], "n": len(ans), "source": _rel(answers)},
        "per_run": {"rate": rates["per_run"], "n": len(runs), "source": _rel(Path(runs_dir))},
        "model_mode": sorted(
            {str(a.get("model_mode")) for a in ans} | {str(r.get("model_mode")) for r in runs}
        ),
    }
    write_json(out / "shipped_summary.json", data)
    return data


# ---------------------------------------------------------------------------------------------
# Task 10: freeze the lessons
# ---------------------------------------------------------------------------------------------


def freeze(book_path: Path = WORKING_BOOK, memory_dir: Path = MEMORY_DIR) -> Path:
    from teller.improve.registry import file_sha256
    from teller.memory.reflexion import LessonBook

    snap = LessonBook(book_path).freeze(memory_dir)
    print(f"lessons-freeze: {_rel(snap)} sha256 {file_sha256(snap)}")
    return snap


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m evals.m8")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("improve")
    pp = sub.add_parser("promote")
    pp.add_argument("version")
    sub.add_parser("learning")
    pr = sub.add_parser("rca")
    pr.add_argument("n", type=int)
    pr.add_argument("version")
    pr.add_argument("before")
    pr.add_argument("--cases", nargs="*", default=None, help="name the dev cases to rerun")
    pa = sub.add_parser("ab")
    pa.add_argument("a_version")
    pa.add_argument("b_version")
    pu = sub.add_parser("unanswerable")
    pu.add_argument("--memory", default="")
    ph = sub.add_parser("hallucination")
    ph.add_argument("runs_dir")
    sub.add_parser("freeze")
    ps = sub.add_parser("summary")
    ps.add_argument("which", choices=("learning", "ab", "rca"))
    ps.add_argument("n", nargs="?", type=int, default=0)
    a = p.parse_args(argv)
    try:
        if a.cmd == "improve":
            print(json.dumps(improve(), indent=1))
        elif a.cmd == "promote":
            r = promote(a.version)
            print(
                f"promote: {a.version} {'passed' if r.passed else 'blocked'}: "
                + "; ".join(r.reasons)
            )
            return 0 if r.passed else 1
        elif a.cmd == "learning":
            print(json.dumps(learning()["pass_rate_difference"]))
        elif a.cmd == "rca":
            out = rca(a.n, a.version, ROOT / a.before, case_ids=a.cases)
            print(json.dumps(out["pass_rate_difference"]))
        elif a.cmd == "ab":
            s = ab(a.a_version, a.b_version)
            print(json.dumps({k: s[k] for k in ("n_per_arm", "difference", "interval")}))
        elif a.cmd == "unanswerable":
            return unanswerable_shipped(a.memory)
        elif a.cmd == "hallucination":
            print(json.dumps(hallucination_summary(ROOT / a.runs_dir)))
        elif a.cmd == "freeze":
            freeze()
        elif a.which == "learning":
            learning_summary()
        elif a.which == "ab":
            ab_summary(ROOT / "results" / "ab")
        else:
            rca_summary(a.n)
    except Refused as e:
        print(f"m8: refused: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

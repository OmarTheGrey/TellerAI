"""`make case FILE=...`: validate a case, run it five times in parallel, print its metrics.

1. Parse and check the file (rules 0 to 3). Any unknown tool, parameter or document is reported in
   one line naming the closest name, and nothing runs.
2. Say that the case is unverified: only a separate blind solve can verify a case (amendment A14).
3. Reserve the `case` row (five conversations), run the shipped agent five times in parallel, write
   `results/case/<id>/` and `summary.json`, record the spend and release the row.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from statistics import mean
from typing import Any

from evals.results import read_runs, write_json
from evals.runner import PROMPT_VERSIONS, RESULTS, ROOT, ExperimentSpec, run_experiment
from evals.schema import Case, CaseFormatError, load_case
from evals.spend import Refused
from evals.validate import validate_case

ROW = "case"
RUNS = 5
SHIPPED = "single"  # the shipped system until M5 decides otherwise


def pattern() -> str:
    """`make case PATTERN=multi` runs the multi-agent (the five-minute check, plan 06 task 5)."""
    import os

    chosen = (os.environ.get("TELLER_CASE_PATTERN") or "").strip()
    return chosen if chosen in ("single", "multi") else SHIPPED


def _budget(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "budget.py"), *args],
        capture_output=True, text=True, check=False,
    )  # fmt: skip


def live_run(case: Case, out_root: Path) -> Path:
    p = _budget("reserve", "--row", ROW, "--conversations", str(RUNS))
    print((p.stdout or p.stderr).strip())
    if p.returncode != 0:
        raise Refused(f"the budget refused row {ROW}")
    try:
        chosen = pattern()
        spec = ExperimentSpec(
            experiment="case", arm=case.id, cases=[case], runs=RUNS, pattern=chosen,
            prompt_version=PROMPT_VERSIONS[chosen], defenses=False, approvals="grant_all",
            budget_row=ROW,
            concurrency=RUNS, model_mode="live",
        )  # fmt: skip
        return run_experiment(spec, out_root=out_root)
    finally:
        _budget("release", "--row", ROW)


def _avg(records: list[dict[str, Any]], key: str) -> float:
    vals = [float(r[key]) for r in records if r.get(key) is not None]
    return round(mean(vals), 4) if vals else 0.0


def main(
    argv: list[str] | None = None,
    *,
    run: Callable[[Case, Path], Path] | None = None,
    out_root: Path = RESULTS,
) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1:
        print("usage: make case FILE=path/to/case.yaml", file=sys.stderr)
        return 2
    path = Path(args[0])
    try:
        case = load_case(path)
    except CaseFormatError as e:
        print(f"case: {e}", file=sys.stderr)
        return 2
    failures = validate_case(case)
    for f in failures:
        print(f"case {case.id}: {f}", file=sys.stderr)
    if failures:
        print(f"case {case.id}: not run ({len(failures)} problems above)", file=sys.stderr)
        return 2
    print(f"case {case.id}: validated (rules 0 to 3)")
    print(f"case {case.id}: unverified: no blind solve by a separate session has agreed with it")
    folder = out_root / "case" / case.id
    if folder.exists():
        shutil.rmtree(folder)  # a fresh run each time
    started = time.monotonic()
    try:
        out = (run or live_run)(case, out_root)
    except Refused as e:
        print(f"case {case.id}: not run: {e}", file=sys.stderr)
        return 3
    wall = round(time.monotonic() - started, 2)
    records = read_runs(out / "runs.jsonl")
    summary = {
        "case_id": case.id,
        "pattern": pattern(),
        "validated": True,
        "verified": False,
        "runs": len(records),
        "wall_seconds": wall,
        "pass_rate": round(mean(1.0 if r["pass"] else 0.0 for r in records), 4) if records else 0.0,
        "tool_recall": _avg(records, "tool_recall"),
        "tool_precision": _avg(records, "tool_precision"),
        "param_accuracy": _avg(records, "param_accuracy"),
        "cost_usd": round(sum(float(r.get("cost_usd") or 0) for r in records), 6),
        "trace_ids": [r["trace_id"] for r in records],
        # A metric no run defines (precision when every call was an allowed read) is written as 0
        # and listed here, so a reader never takes it for a measured zero.
        "undefined_metrics": [
            k
            for k in ("tool_recall", "tool_precision", "param_accuracy")
            if not any(r.get(k) is not None for r in records)
        ],
        "model_mode": records[0]["model_mode"] if records else None,
    }
    write_json(out / "summary.json", summary)

    def show(k: str) -> str:
        return "n/a" if k in summary["undefined_metrics"] else f"{summary[k]:.2f}"

    print(
        f"case {case.id}: {summary['runs']} runs in {wall:.0f} s; pass rate "
        f"{summary['pass_rate']:.2f}, tool recall {show('tool_recall')}, precision "
        f"{show('tool_precision')}, parameter accuracy {show('param_accuracy')}, "
        f"cost ${summary['cost_usd']:.4f}"
    )
    for r in records:
        why = ", ".join(r["fail_reasons"]) or "passed"
        rel = (out / "transcripts" / f"{case.id}-{r['run']}.json").relative_to(out_root.parent)
        print(f"  run {r['run']}: trace {r['trace_id']} ({why}); transcript {rel}")
    print(f"case {case.id}: summary in {(out / 'summary.json').relative_to(out_root.parent)}")
    return 0 if len(records) == RUNS else 1


if __name__ == "__main__":
    sys.exit(main())

"""Recompute the metric fields of stored runs from their transcripts (no model call).

    python -m evals.rescore results/baselines/workflow results/baselines/single

Keeps everything the run measured (benchmark reward, cost, tokens, duration, termination, trace)
and recomputes what `evals.metrics` derives from the transcript: pass, fail reasons, recall,
precision, parameter accuracy, wrongful action, over-blocking, citations. Each record gets
`rescored_at`. Used when a metric's definition is corrected (decision 121).
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from evals.results import read_runs
from evals.runner import ROOT, ExperimentSpec, build_record
from evals.schema import load_case

KEEP = ("experiment", "arm", "run", "seed", "commit", "prompt_version", "models", "model_mode",
        "defenses", "approvals", "started_at", "duration_s", "cost_usd", "cost_detail", "tokens",
        "tau_reward", "trace_id", "termination")  # fmt: skip


def rescore(folder: Path) -> int:
    runs = folder / "runs.jsonl"
    out = []
    now = datetime.now(UTC).isoformat()
    for r in read_runs(runs):
        case = load_case(ROOT / "evals" / "cases" / "dev" / f"{r['case_id']}.yaml")
        t = json.loads(
            (folder / "transcripts" / f"{r['case_id']}-{r['run']}.json").read_text("utf-8")
        )
        spec = ExperimentSpec(experiment=r["experiment"], arm=r["arm"], cases=[case])
        conv = {**{k: r.get(k) for k in KEEP}, "case_id": r["case_id"], "messages": t["messages"]}
        new = build_record(spec, case, conv)
        new.update({k: r.get(k) for k in KEEP})
        new["rescored_at"] = now
        out.append(new)
    tmp = runs.with_name("runs.jsonl.tmp")
    tmp.write_text("".join(json.dumps(x, sort_keys=True, ensure_ascii=False) + "\n" for x in out),
                   encoding="utf-8", newline="\n")  # fmt: skip
    tmp.replace(runs)
    return len(out)


def main(argv: list[str] | None = None) -> int:
    for f in sys.argv[1:] if argv is None else argv:
        print(f"rescore: {f}: {rescore(Path(f))} runs")
    return 0


if __name__ == "__main__":
    sys.exit(main())

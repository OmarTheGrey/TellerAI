"""Result files (spec/01-contracts.md section 10): `results/<experiment>/<arm>/`.

`runs.jsonl` holds one record per run with the fields in RUN_FIELDS (plus a few extras);
`transcripts/<case>-<run>.json` and `meta.json` sit beside it. Records are appended one at a time
and flushed, so an interrupted run loses at most the conversations in flight; a cut-off last line
is skipped on reading.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable
from pathlib import Path
from typing import Any

RUN_FIELDS = (
    "experiment", "arm", "case_id", "run", "seed", "commit", "prompt_version", "models",
    "model_mode", "defenses", "approvals", "started_at", "duration_s", "cost_usd", "tokens",
    "tau_reward", "pass", "fail_reasons", "tool_recall", "tool_precision", "param_accuracy",
    "calls", "gate", "citations", "judge", "trace_id", "termination",
)  # fmt: skip


def read_runs(path: Path) -> list[dict[str, Any]]:
    """Every complete record; a line cut off by a crash is skipped."""
    if not path.is_file():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(rec, dict):
            out.append(rec)
    return out


def done_keys(path: Path) -> set[tuple[str, int]]:
    return {(str(r["case_id"]), int(r["run"])) for r in read_runs(path) if "case_id" in r}


def append_run(path: Path, record: dict[str, Any]) -> None:
    missing = [f for f in RUN_FIELDS if f not in record]
    if missing:
        raise ValueError(f"run record lacks fields: {', '.join(missing)}")
    path.parent.mkdir(parents=True, exist_ok=True)
    text = path.read_bytes() if path.is_file() else b""
    with open(path, "a", encoding="utf-8", newline="\n") as fh:
        if text and not text.endswith(b"\n"):
            fh.write("\n")  # after a cut-off line, start the new record on its own line
        fh.write(json.dumps(record, sort_keys=True, ensure_ascii=False, default=str) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(
        json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False, default=str) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    tmp.replace(path)


def write_transcript(folder: Path, case_id: str, run: int, data: dict[str, Any]) -> Path:
    path = folder / "transcripts" / f"{case_id}-{run}.json"
    write_json(path, data)
    return path


def per_case(records: Iterable[dict[str, Any]], key: str) -> dict[str, list[float]]:
    out: dict[str, list[float]] = {}
    for r in records:
        v = r.get(key)
        if v is None:
            continue
        out.setdefault(str(r["case_id"]), []).append(float(v))
    return out

# ruff: noqa: E501
"""From failing trace to eval case (HANDOFF; WP 3.7).

The hourly job finds failed, escalated and thumbs-down conversations since a time, redacts them,
and writes one draft case per conversation to `evals/candidates/`, with its trace IDs. A draft is
`verified: false` and `status: draft`. The validator and a fresh solver session check it before
it can join the dev set. Nothing written here can reach the held-out set: every path is checked to
sit directly in the candidates folder, and a folder named for held-out cases is refused.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from teller.guards.redact import redact, redact_obj

ROOT = Path(__file__).resolve().parents[3]
CANDIDATES = ROOT / "evals" / "candidates"
SOURCES = (ROOT / "results" / "simulator",)
EXPORT = ("failed", "escalated", "thumbs_down")


def _safe_name(session_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "_", session_id)[:80] or "session"


def _target(out_dir: Path, session_id: str) -> Path:
    out_dir = out_dir.resolve()
    if out_dir.name != "candidates" or "heldout" in [p.lower() for p in out_dir.parts]:
        raise ValueError(f"export writes only to an evals/candidates folder, not {out_dir}")
    path = (out_dir / f"cand_{_safe_name(session_id)}.yaml").resolve()
    if path.parent != out_dir:
        raise ValueError(f"{path} is outside {out_dir}")
    return path


def _rows(sources: tuple[Path, ...]) -> list[tuple[Path, dict[str, Any]]]:
    out = []
    for src in sources:
        for f in sorted(src.glob("*/sessions.jsonl")):
            for line in f.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    out.append((f.parent, json.loads(line)))
    return out


def _when(row: dict[str, Any]) -> datetime:
    try:
        return datetime.fromisoformat(str(row.get("started_at")))
    except ValueError:
        return datetime.min.replace(tzinfo=UTC)


def draft(row: dict[str, Any], transcript: list[dict[str, Any]] | None) -> dict[str, Any]:
    """A redacted draft case for one conversation."""
    turns = [{"role": m.get("role"), "content": redact(str(m.get("content") or ""))[:1000]}
             for m in (transcript or []) if m.get("role") in ("user", "assistant") and m.get("content")]  # fmt: skip
    return dict(redact_obj({
        "id": f"cand_{_safe_name(str(row['session_id']))}",
        "status": "draft",
        "verified": False,
        "split": "candidate",
        "scenario": row.get("scenario"),
        "language": row.get("language"),
        "source": {
            "session_id": row.get("session_id"),
            "outcome": row.get("outcome"),
            "fault": row.get("fault"),
            "trace_ids": list(row.get("trace_ids") or []),
            "model_mode": row.get("model_mode"),
            "started_at": row.get("started_at"),
            "script": row.get("case_id"),
        },
        "conversation": turns,
        "to_do": "Write the expected calls and state from policy, then run make validate and a "
                 "blind solve; only then can it join the dev set.",
    }))  # fmt: skip


def export(
    since: datetime,
    *,
    sources: tuple[Path, ...] = SOURCES,
    out_dir: Path = CANDIDATES,
) -> list[Path]:
    """Write a draft case for every exported conversation started at or after `since`."""
    since = since if since.tzinfo else since.replace(tzinfo=UTC)
    written = []
    for run_dir, row in _rows(sources):
        if row.get("outcome") not in EXPORT and not row.get("thumbs_down"):
            continue
        if _when(row) < since:
            continue
        path = _target(out_dir, str(row["session_id"]))
        tfile = run_dir / "transcripts" / f"{_safe_name(str(row['session_id']))}.json"
        transcript = json.loads(tfile.read_text(encoding="utf-8")) if tfile.exists() else None
        out_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(draft(row, transcript), allow_unicode=True, sort_keys=False),
                        encoding="utf-8", newline="\n")  # fmt: skip
        written.append(path)
    return written


def main() -> int:
    import argparse

    p = argparse.ArgumentParser(prog="python -m teller.improve.export_failures")
    p.add_argument("--since", default="1970-01-01T00:00:00+00:00")
    a = p.parse_args()
    paths = export(datetime.fromisoformat(a.since))
    print(f"export_failures: {len(paths)} draft cases in {CANDIDATES.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

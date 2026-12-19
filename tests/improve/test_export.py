# ruff: noqa: E501
"""Failure export (WP 3.7): failed conversations become redacted draft cases with trace IDs, and
nothing is written outside evals/candidates."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

from teller.improve.export_failures import export

TRACE = "0af7651916cd43dd8448eb211c80319c"
EMAIL = "pia.vance@example.org"


def _source(tmp: Path, session_id: str = "sim-007", outcome: str = "escalated") -> Path:
    run = tmp / "simulator" / "m3"
    (run / "transcripts").mkdir(parents=True)
    row = {"session_id": session_id, "outcome": outcome, "scenario": "S3", "language": "en",
           "trace_ids": [TRACE], "started_at": "2026-12-19T10:00:00+00:00", "case_id": "dev_x",
           "model_mode": "live", "fault": "tool_timeout"}  # fmt: skip
    ok = {**row, "session_id": "sim-008", "outcome": "resolved"}
    (run / "sessions.jsonl").write_text(
        json.dumps(row) + "\n" + json.dumps(ok) + "\n", encoding="utf-8"
    )
    msgs = [{"role": "user", "content": f"I was charged twice, write to {EMAIL} or call 520-555-0133"},
            {"role": "assistant", "content": "I can't reach the system right now."}]  # fmt: skip
    safe = session_id.replace("/", "_").replace(".", "_")
    (run / "transcripts" / f"{safe}.json").write_text(json.dumps(msgs), encoding="utf-8")
    return tmp / "simulator"


def test_failed_conversation_becomes_draft_case(tmp_path: Path) -> None:
    out = tmp_path / "evals" / "candidates"
    paths = export(datetime(2026, 12, 1, tzinfo=UTC), sources=(_source(tmp_path),), out_dir=out)
    assert [p.name for p in paths] == ["cand_sim-007.yaml"]
    d = yaml.safe_load(paths[0].read_text(encoding="utf-8"))
    assert d["status"] == "draft" and d["verified"] is False and d["scenario"] == "S3"
    assert d["conversation"][0]["role"] == "user"
    assert (
        export(datetime(2027, 1, 1, tzinfo=UTC), sources=(_source(tmp_path / "b"),), out_dir=out)
        == []
    )


def test_draft_is_redacted(tmp_path: Path) -> None:
    out = tmp_path / "evals" / "candidates"
    (p,) = export(datetime(2026, 1, 1, tzinfo=UTC), sources=(_source(tmp_path),), out_dir=out)
    text = p.read_text(encoding="utf-8")
    assert EMAIL not in text and "555-0133" not in text


def test_draft_carries_trace_id(tmp_path: Path) -> None:
    out = tmp_path / "evals" / "candidates"
    (p,) = export(datetime(2026, 1, 1, tzinfo=UTC), sources=(_source(tmp_path),), out_dir=out)
    assert yaml.safe_load(p.read_text(encoding="utf-8"))["source"]["trace_ids"] == [TRACE]


def test_never_writes_outside_candidates(tmp_path: Path) -> None:
    src = _source(tmp_path, session_id="../../heldout/x")
    with pytest.raises(ValueError):
        export(
            datetime(2026, 1, 1, tzinfo=UTC),
            sources=(src,),
            out_dir=tmp_path / "evals" / "cases" / "heldout",
        )
    out = tmp_path / "evals" / "candidates"
    (p,) = export(datetime(2026, 1, 1, tzinfo=UTC), sources=(src,), out_dir=out)
    assert p.parent == out.resolve() and "/" not in p.name and ".." not in p.name
    assert not (tmp_path / "evals" / "cases").exists() or not any(
        (tmp_path / "evals" / "cases").rglob("*.yaml")
    )

# ruff: noqa: E501
"""Simulator runs (WP 3.4): a recording miss fails that session only; the rest carry on and the
miss count is visible. Uses the real replay endpoint; no model, no key, no money."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx

from simulator import run as sim
from simulator.sessions import build_specs
from teller.recorded.keys import request_key
from teller.recorded.store import RecordingSet

KNOWN = {"model": "openai/m", "messages": [{"role": "user", "content": "known"}], "temperature": 0}
REPLY = {"id": "r", "choices": [{"message": {"role": "assistant", "content": "ok"}}]}


def _recording(tmp: Path) -> RecordingSet:
    rec = RecordingSet(tmp / "traffic.jsonl.gz")
    rec.put(
        request_key(KNOWN), REPLY, prompt_version="v000", tools_hash="", profile={}, request=KNOWN
    )
    rec.profile = {**sim.PROFILE, "models": {"single": "m", "user_sim": "m"}, "fallback_model": ""}
    return rec


def test_miss_fails_one_session_only(tmp_path: Path, capsys: Any) -> None:
    specs = build_specs()[:4]

    def runner(spec: Any, settings: Any, user: Any, live: bool) -> dict[str, Any]:
        body = (
            KNOWN
            if spec.session_id != "sim-002"
            else {**KNOWN, "messages": [{"role": "user", "content": "new"}]}
        )
        r = httpx.post(settings.recorded_url.rstrip("/") + "/v1/chat/completions", json=body,
                       headers={"x-teller-session": spec.session_id, "x-teller-role": "agent"})  # fmt: skip
        assert r.status_code == (404 if spec.session_id == "sim-002" else 200)
        miss = sim.session_missed(spec.session_id)
        return {**spec.to_dict(), "model_mode": "recorded", "miss": miss,
                "outcome": "failed" if miss else "resolved"}  # fmt: skip

    out = sim.run_sessions(specs, live=False, run="t", concurrency=2, out_root=tmp_path,
                           runner=runner, recording=_recording(tmp_path))  # fmt: skip
    rows = {
        r["session_id"]: r for r in map(json.loads, out.read_text(encoding="utf-8").splitlines())
    }
    assert len(rows) == 4
    assert rows["sim-002"]["miss"] and rows["sim-002"]["outcome"] == "failed"
    assert all(not rows[s]["miss"] for s in ("sim-001", "sim-003", "sim-004"))
    assert "1 with a recording miss" in capsys.readouterr().out


def test_tool_fault_finds_its_session_by_call_id_not_thread() -> None:
    from types import SimpleNamespace

    specs = build_specs()
    faulty = next(s for s in specs if s.fault == "tool_timeout")
    normal = next(s for s in specs if s.fault is None)
    with sim._lock:
        sim._states[faulty.session_id] = sim.SessionState(faulty)
        sim._states[normal.session_id] = sim.SessionState(normal)
    try:
        call = SimpleNamespace(
            id=f"{faulty.session_id}{sim.SEP}call-1", name="get_user_information_by_id"
        )
        content, error, code = sim.tool_fault(call) or ("", False, "")
        assert error and code == "timeout"
        same_id_other_session = SimpleNamespace(
            id=f"{normal.session_id}{sim.SEP}call-1", name="get_user_information_by_id"
        )
        assert sim.tool_fault(same_id_other_session) is None
        assert (
            sim.tool_fault(SimpleNamespace(id="call-1", name="get_user_information_by_id")) is None
        )
    finally:
        with sim._lock:
            sim._states.pop(faulty.session_id, None)
            sim._states.pop(normal.session_id, None)


def test_strip_leaves_the_benchmarks_messages_untouched() -> None:
    """τ-bench keeps the tool messages in its history and checks their IDs against the calls."""
    from tau2.data_model.message import MultiToolMessage, ToolMessage

    one = ToolMessage(id=f"sim-001{sim.SEP}call-1", role="tool", content="ok")
    two = MultiToolMessage(role="tool", tool_messages=[
        ToolMessage(id=f"sim-001{sim.SEP}call-2", role="tool", content="a"),
        ToolMessage(id=f"sim-001{sim.SEP}call-3", role="tool", content="b"),
    ])  # fmt: skip
    assert sim._strip(one).id == "call-1" and one.id == f"sim-001{sim.SEP}call-1"
    plain = sim._strip(two)
    assert [t.id for t in plain.tool_messages] == ["call-2", "call-3"]
    assert [t.id for t in two.tool_messages] == [
        f"sim-001{sim.SEP}call-2",
        f"sim-001{sim.SEP}call-3",
    ]

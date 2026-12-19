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

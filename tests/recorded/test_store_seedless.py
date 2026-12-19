"""Decision 137: a replay request that differs from exactly one recorded request only in `seed`
gets a recorded reply, the first by key when several match."""

from __future__ import annotations

from pathlib import Path

from teller.recorded.keys import request_key
from teller.recorded.store import RecordingSet

BASE = {"model": "m", "messages": [{"role": "user", "content": "hi"}], "temperature": 0}


def test_seed_only_difference_hits_once(tmp_path: Path) -> None:
    rec = RecordingSet(tmp_path / "s.jsonl.gz")
    req = {**BASE, "seed": 1}
    rec.put(request_key(req), {"r": 1}, prompt_version="v", tools_hash="", profile={}, request=req)
    assert rec.get(request_key({**BASE, "seed": 2})) is None
    assert rec.get_seedless({**BASE, "seed": 2}) == {"r": 1}
    assert rec.seedless_hits == 1
    assert (
        rec.get_seedless({**BASE, "seed": 2, "temperature": 1}) is None
    )  # other fields still count


def test_two_seed_variants_pick_one_by_key(tmp_path: Path) -> None:
    rec = RecordingSet(tmp_path / "s.jsonl.gz")
    keys = {}
    for s in (1, 2):
        req = {**BASE, "seed": s}
        keys[request_key(req)] = {"r": s}
        rec.put(
            request_key(req), {"r": s}, prompt_version="v", tools_hash="", profile={}, request=req
        )
    assert rec.get_seedless({**BASE, "seed": 3}) == keys[sorted(keys)[0]]
    assert rec.get_seedless({**BASE, "seed": 3, "temperature": 1}) is None

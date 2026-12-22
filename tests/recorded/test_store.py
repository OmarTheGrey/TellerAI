import gzip
import json
from pathlib import Path

import pytest

from teller.recorded.keys import request_key
from teller.recorded.store import RecordingError, RecordingSet


def test_store_roundtrip(tmp_path: Path) -> None:
    s = RecordingSet(tmp_path / "t.jsonl.gz")
    s.put("k1", {"id": "r"}, prompt_version="v001", tools_hash="h", profile={"pattern": "single"})
    s.save()
    again = RecordingSet(tmp_path / "t.jsonl.gz")
    assert again.get("k1") == {"id": "r"}
    assert again.profile == {"pattern": "single"}


@pytest.mark.parametrize(
    "content",
    [b"", b"not gzip", gzip.compress(b"{broken", mtime=0)],
    ids=["empty", "not-gzip", "broken-json"],
)
def test_bad_file_names_the_path(tmp_path: Path, content: bytes) -> None:
    p = tmp_path / "bad.jsonl.gz"
    p.write_bytes(content)
    with pytest.raises(RecordingError) as e:
        RecordingSet(p)
    assert "bad.jsonl.gz" in str(e.value)


def test_old_recordings_match_without_max_tokens(tmp_path: Path) -> None:
    """Decision 199: a recording made when max_tokens was part of the key is found by a request
    without it; the key is recomputed from the stored request on load."""
    import json

    from teller.recorded.keys import request_key

    old = {"model": "m", "messages": [{"role": "user", "content": "hi"}], "max_tokens": 4096}
    line = {"key": "stale-key-with-max-tokens", "request": old, "reply": {"id": "r"}}
    p = tmp_path / "old.jsonl.gz"
    p.write_bytes(gzip.compress((json.dumps(line) + "\n").encode(), mtime=0))
    s = RecordingSet(p)
    new = {"model": "m", "messages": [{"role": "user", "content": "hi"}]}
    assert s.get(request_key(new)) == {"id": "r"}


def test_a_replay_only_set_answers_the_same_without_the_requests(tmp_path: Path) -> None:
    """Decision 216: the traffic set's requests hold whole conversations; four replay processes that
    each kept them all filled the simulator's 4 GB."""
    path = tmp_path / "s.jsonl.gz"
    full = RecordingSet(path)
    long = [{"role": "user", "content": "x" * 5000}, {"role": "user", "content": "last"}]
    req = {"model": "m", "messages": long, "seed": 1}
    full.put(request_key(req), {"id": "r"}, prompt_version="v", tools_hash="h",
             profile={"pattern": "single"}, request=req)  # fmt: skip
    full.save()
    slim = RecordingSet(path, replay_only=True)
    assert slim.get(request_key(req)) == {"id": "r"} and slim.profile == {"pattern": "single"}
    assert slim.get_seedless({**req, "seed": 2}) == {"id": "r"}
    assert slim.closest({**req, "messages": [long[0], {"role": "user", "content": "lost"}]})[0]
    assert "x" * 100 not in json.dumps(slim.entries)
    with pytest.raises(RuntimeError, match="replay only"):
        slim.save()

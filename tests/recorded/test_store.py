import gzip
from pathlib import Path

import pytest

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

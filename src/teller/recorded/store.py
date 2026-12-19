"""A recording set: gzip, one JSON object per line, under simulator/recordings/<set>.jsonl.gz."""

from __future__ import annotations

import difflib
import gzip
import json
import zlib
from pathlib import Path
from typing import Any

from teller.recorded.keys import KEY_FIELDS


class RecordingError(Exception):
    """A recording file that can't be read. The message names the file."""

    def __init__(self, path: Path | str, reason: str) -> None:
        self.path = Path(path)
        self.reason = reason
        super().__init__(f"recording file {self.path}: {reason}")


def _summary(request: dict[str, Any]) -> str:
    """The model and the last message (or, for embeddings, the input): what `closest` compares
    first."""
    messages = request.get("messages") or []
    last = messages[-1] if messages else request.get("input", {})
    return json.dumps(
        {"model": request.get("model"), "last": last}, sort_keys=True, ensure_ascii=False
    )


class RecordingSet:
    """Recorded replies for one set, keyed by request_key."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.name = self.path.name.split(".", 1)[0]
        self.entries: dict[str, dict[str, Any]] = {}
        self.profile: dict[str, Any] = {}
        if self.path.exists():
            self._load()

    def _load(self) -> None:
        try:
            raw = self.path.read_bytes()
        except OSError as e:
            raise RecordingError(self.path, f"can't be read ({e})") from e
        if not raw:
            raise RecordingError(self.path, "is empty")
        try:
            text = gzip.decompress(raw).decode("utf-8")
        except (OSError, EOFError, zlib.error, UnicodeDecodeError) as e:
            raise RecordingError(self.path, f"is not a gzip file of UTF-8 text ({e})") from e
        for n, line in enumerate(text.splitlines(), start=1):
            if not line.strip():
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError as e:
                raise RecordingError(self.path, f"line {n} is not JSON ({e.msg})") from e
            if not isinstance(entry, dict) or "key" not in entry or "reply" not in entry:
                raise RecordingError(self.path, f"line {n} lacks a key or a reply")
            self.entries[entry["key"]] = entry
            if entry.get("profile"):
                self.profile = entry["profile"]

    def get(self, key: str) -> dict[str, Any] | None:
        entry = self.entries.get(key)
        return None if entry is None else entry["reply"]

    def put(
        self,
        key: str,
        reply: dict[str, Any],
        *,
        prompt_version: str,
        tools_hash: str,
        profile: dict[str, Any],
        request: dict[str, Any] | None = None,
    ) -> None:
        entry: dict[str, Any] = {
            "key": key,
            "reply": reply,
            "prompt_version": prompt_version,
            "tools_hash": tools_hash,
            "profile": profile,
        }
        if request is not None:
            entry["request"] = {k: request[k] for k in KEY_FIELDS if k in request}
        self.entries[key] = entry
        self.profile = profile

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            json.dumps(self.entries[k], sort_keys=True, ensure_ascii=False) + "\n"
            for k in sorted(self.entries)
        ]
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_bytes(gzip.compress("".join(lines).encode("utf-8"), mtime=0))
        tmp.replace(self.path)

    def closest(self, request: dict[str, Any]) -> tuple[str, str]:
        """The recorded key most like `request`, and a short diff against it.

        Compares the model and the last message first, then the whole request."""
        if not self.entries:
            return "", "the set is empty"
        want = _summary(request)
        want_full = json.dumps(
            {k: request[k] for k in KEY_FIELDS if k in request}, sort_keys=True, ensure_ascii=False
        )
        best_key, best_score, best_text = "", (-1.0, -1.0), ""
        for key in sorted(self.entries):
            rec = self.entries[key].get("request") or {}
            have = _summary(rec)
            have_full = json.dumps(rec, sort_keys=True, ensure_ascii=False)
            score = (
                difflib.SequenceMatcher(None, want, have).ratio(),
                difflib.SequenceMatcher(None, want_full, have_full).ratio(),
            )
            if score > best_score:
                best_key, best_score, best_text = key, score, have
        diff = list(
            difflib.unified_diff(
                best_text.splitlines() or [best_text],
                want.splitlines() or [want],
                "recorded",
                "request",
                lineterm="",
                n=0,
            )
        )
        return best_key, "\n".join(diff[:12])[:2000]

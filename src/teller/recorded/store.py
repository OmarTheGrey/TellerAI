"""A recording set: gzip, one JSON object per line, under simulator/recordings/<set>.jsonl.gz."""

from __future__ import annotations

import difflib
import gzip
import json
import zlib
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from teller.recorded.keys import KEY_FIELDS, request_key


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

    def __init__(self, path: Path, *, replay_only: bool = False) -> None:
        """`replay_only` keeps each reply but only the model, length and last message of its
        request, which is a fraction of the memory; such a set can't be saved."""
        self.path = Path(path)
        self.replay_only = replay_only
        self.name = self.path.name.split(".", 1)[0]
        self.entries: dict[str, dict[str, Any]] = {}
        self.profile: dict[str, Any] = {}
        self._seedless: dict[str, list[str]] | None = None
        self.seedless_hits = 0
        if self.path.exists():
            self._load()

    def _load(self) -> None:
        try:
            empty = self.path.stat().st_size == 0
        except OSError as e:
            raise RecordingError(self.path, f"can't be read ({e})") from e
        if empty:
            raise RecordingError(self.path, "is empty")
        try:
            # A line at a time: the whole text at once is several times the size of what is kept.
            with gzip.open(self.path, "rb") as fh:
                self._read_lines(fh)
        except (OSError, EOFError, zlib.error) as e:
            raise RecordingError(self.path, f"is not a gzip file of UTF-8 text ({e})") from e

    def _read_lines(self, lines: Iterable[bytes]) -> None:
        seedless: dict[str, list[str]] = {}
        for n, line in enumerate(lines, start=1):
            if not line.strip():
                continue
            try:
                entry = json.loads(line)
            except UnicodeDecodeError as e:
                raise RecordingError(self.path, f"is not a gzip file of UTF-8 text ({e})") from e
            except json.JSONDecodeError as e:
                raise RecordingError(self.path, f"line {n} is not JSON ({e.msg})") from e
            if not isinstance(entry, dict) or "key" not in entry or "reply" not in entry:
                raise RecordingError(self.path, f"line {n} lacks a key or a reply")
            # Re-key from the stored request, so a recording made under older key fields (decision
            # 199 dropped max_tokens) is found by today's requests.
            req = entry.get("request")
            key = request_key(req) if isinstance(req, dict) and req else entry["key"]
            if entry.get("profile"):
                self.profile = entry["profile"]
            if self.replay_only:
                if isinstance(req, dict) and req:
                    bare = request_key({f: v for f, v in req.items() if f != "seed"})
                    seedless.setdefault(bare, []).append(key)
                    last = (req.get("messages") or [])[-1:]
                    count = len(req.get("messages") or [])
                    entry = {
                        "key": entry["key"],
                        "reply": entry["reply"],
                        "request": {
                            "model": req.get("model"),
                            "messages": [None] * (count - len(last)) + last,
                        },
                    }
            self.entries[key] = entry
        if self.replay_only:
            self._seedless = seedless

    def get(self, key: str) -> dict[str, Any] | None:
        entry = self.entries.get(key)
        return None if entry is None else entry["reply"]

    def get_seedless(self, request: dict[str, Any]) -> dict[str, Any] | None:
        """The reply for a request that matches a recorded request in every key field but `seed`
        (decision 137). τ-bench draws the simulated customer's per-request seed from shared random
        state, so concurrent sessions can record a different seed than a replay sends."""
        if "seed" not in request:
            return None
        if self._seedless is None:
            index: dict[str, list[str]] = {}
            for k, e in self.entries.items():
                req = e.get("request")
                if req:
                    index.setdefault(
                        request_key({f: v for f, v in req.items() if f != "seed"}), []
                    ).append(k)
            self._seedless = index
        hits = self._seedless.get(
            request_key({f: v for f, v in request.items() if f != "seed"}), []
        )
        if not hits:
            return None
        # Several sessions with the same script record the same request under different seeds.
        # Every one is a recorded reply to this exact conversation; take the first by key.
        self.seedless_hits += 1
        reply: dict[str, Any] = self.entries[sorted(hits)[0]]["reply"]
        return reply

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
        if self.replay_only:
            raise RuntimeError(f"{self.path.name} was opened for replay only")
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
        # Only requests to the same model with the same number of messages are compared, at most
        # 200, so a miss stays cheap and never stalls the replay endpoint for other sessions.
        n = len(request.get("messages") or [])

        def same_shape(k: str) -> bool:
            r = self.entries[k].get("request") or {}
            same_model = r.get("model") == request.get("model")
            return bool(same_model and len(r.get("messages") or []) == n)

        pool = [k for k in sorted(self.entries) if same_shape(k)][:200]
        for key in pool or sorted(self.entries)[:200]:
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
        if not diff and best_key:
            # Same model and last message: show where the whole requests first differ.
            rec = self.entries[best_key].get("request") or {}
            have_lines = json.dumps(rec, sort_keys=True, ensure_ascii=False, indent=1).splitlines()
            want_lines = json.dumps(
                {k: request[k] for k in KEY_FIELDS if k in request},
                sort_keys=True,
                ensure_ascii=False,
                indent=1,
            ).splitlines()
            diff = list(
                difflib.unified_diff(
                    have_lines, want_lines, "recorded", "request", lineterm="", n=1
                )
            )
        return best_key, "\n".join(diff[:16])[:2000]

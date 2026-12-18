"""Injected faults on the bank server (`make break TOOL=… MODE=…`, `make unbreak`).

Modes, placed by tool name (a wrapper call matches its inner tool too), never by timing:
- `timeout`: the call hangs longer than any client limit and never runs;
- `error`:   the call fails with a retryable UPSTREAM error and never runs;
- `malformed`: the call answers with text that is not the server's JSON envelope, without running;
- `slow`:    the call runs, then answers late (a write that times out on the client but succeeds
             on the server).
A fault may be limited to its first `times` calls. Every call that meets a fault is counted, so a
test can see how many tries reached the server.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Literal

Mode = Literal["timeout", "error", "malformed", "slow"]
MODES: tuple[Mode, ...] = ("timeout", "error", "malformed", "slow")


@dataclass
class FaultBook:
    hang_s: float = 30.0
    slow_s: float = 12.0
    faults: dict[str, Mode] = field(default_factory=dict)
    remaining: dict[str, int | None] = field(default_factory=dict)
    hits: dict[str, int] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def set(self, tool: str, mode: str, times: int | None = None) -> None:
        if mode not in MODES:
            raise ValueError(f"unknown fault mode {mode!r}; one of {', '.join(MODES)}")
        if times is not None and times < 1:
            raise ValueError("times must be at least 1")
        with self._lock:
            self.faults[tool] = mode
            self.remaining[tool] = times
            self.hits[tool] = 0

    def clear(self, tool: str | None = None) -> None:
        with self._lock:
            if tool is None:
                self.faults.clear()
                self.remaining.clear()
            else:
                self.faults.pop(tool, None)
                self.remaining.pop(tool, None)

    def match(self, *names: str) -> tuple[str, Mode] | None:
        """The fault for the first matching name, counting the hit."""
        with self._lock:
            for name in names:
                mode = self.faults.get(name)
                if mode is None:
                    continue
                self.hits[name] = self.hits.get(name, 0) + 1
                left = self.remaining.get(name)
                if left is not None:
                    if left <= 1:
                        self.faults.pop(name, None)
                        self.remaining.pop(name, None)
                    else:
                        self.remaining[name] = left - 1
                return name, mode
        return None

    def snapshot(self) -> dict[str, dict[str, object]]:
        with self._lock:
            names = set(self.faults) | set(self.hits)
            return {
                n: {"mode": self.faults.get(n), "hits": self.hits.get(n, 0)} for n in sorted(names)
            }

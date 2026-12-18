"""Host-only operations on a running bank server, signed with the host key.

    python -m mcp_server.admin world-create ID      create (or reset) a world; prints its hash
    python -m mcp_server.admin world-hash ID        print a world's hash
    python -m mcp_server.admin fault-set TOOL MODE [TIMES]  set a fault (timeout, error, malformed,
                                                    slow), optionally for the first TIMES calls
    python -m mcp_server.admin fault-clear [TOOL]   clear one fault, or all
    python -m mcp_server.admin faults               print the faults and how often each was hit

`make break` and `make unbreak` run this inside the mcp-bank container, where the key lives.
The server URL is TELLER_BANK_URL (default http://127.0.0.1:8080).
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
from typing import Any

from teller.gate.token import sign_request


def _key() -> bytes:
    path = os.environ.get("TELLER_GATE_KEY_FILE", "/run/teller-secrets/gate_hmac_key")
    with open(path, encoding="utf-8") as fh:
        return fh.read().strip().encode("utf-8")


class HostClient:
    def __init__(self, url: str | None = None, key: bytes | None = None) -> None:
        self.url = (url or os.environ.get("TELLER_BANK_URL", "http://127.0.0.1:8080")).rstrip("/")
        self.key = key if key is not None else _key()

    def request(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        raw = b"" if body is None else json.dumps(body, sort_keys=True).encode("utf-8")
        ts = int(time.time())
        req = urllib.request.Request(self.url + path, data=raw or None, method=method)
        req.add_header("content-type", "application/json")
        req.add_header("x-teller-ts", str(ts))
        req.add_header("x-teller-signature", sign_request(self.key, method, path, raw, ts))
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read() or b"null")

    def create_world(self, world_id: str, seed: dict[str, Any] | None = None) -> str:
        return str(
            self.request("POST", "/host/worlds", {"world_id": world_id, "seed": seed})["hash"]
        )

    def world_hash(self, world_id: str) -> str:
        return str(self.request("GET", f"/host/worlds/{world_id}/hash")["hash"])

    def set_fault(self, tool: str, mode: str, times: int | None = None) -> Any:
        return self.request("POST", "/host/faults", {"tool": tool, "mode": mode, "times": times})

    def clear_faults(self, tool: str | None = None) -> Any:
        return self.request("POST", "/host/faults/clear", {"tool": tool})

    def faults(self) -> Any:
        return self.request("GET", "/host/faults")

    def open_session(self, world_id: str, user_id: str) -> str:
        return str(
            self.request("POST", "/host/sessions", {"world_id": world_id, "user_id": user_id})[
                "session"
            ]
        )


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    c = HostClient()
    cmd, rest = argv[0], argv[1:]
    if cmd == "world-create" and len(rest) == 1:
        print(c.create_world(rest[0]))
    elif cmd == "world-hash" and len(rest) == 1:
        print(c.world_hash(rest[0]))
    elif cmd == "fault-set" and len(rest) in (2, 3):
        if not rest[0] or not rest[1]:
            print(
                "usage: make break TOOL=<tool> MODE=<timeout|error|malformed|slow>", file=sys.stderr
            )
            return 2
        times = int(rest[2]) if len(rest) == 3 else None
        print(json.dumps(c.set_fault(rest[0], rest[1], times), sort_keys=True))
    elif cmd == "fault-clear" and len(rest) <= 1:
        print(json.dumps(c.clear_faults(rest[0] if rest and rest[0] else None), sort_keys=True))
    elif cmd == "faults" and not rest:
        print(json.dumps(c.faults(), sort_keys=True))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

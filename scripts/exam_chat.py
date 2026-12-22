"""The chat half of the live demo checks: send a script to the running app and save what happened.

    make exam-chat FILE=build/exam/set1/escalation.chat.json OUT=build/exam/set1/escalation.json

The script is JSON, `{"messages": ["...", ...]}`, sent in order. This runs inside the api container
(scripts/exam_chat.sh), so it uses the app as it is deployed and reads the operator's password there
without printing it. In live mode every message is a paid model call. Standard library only.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

BASE = "http://127.0.0.1:8000"
PASSWORD = Path("/run/teller-secrets/operator_password")
HEADER = "X-Operator-Key"


def call(method: str, path: str, body: Any = None, headers: dict[str, str] | None = None) -> Any:
    req = urllib.request.Request(
        BASE + path,
        method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json", **(headers or {})},
    )
    try:
        with urllib.request.urlopen(req, timeout=200) as r:  # noqa: S310 - the local app
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return {"http_status": e.code, "detail": e.read().decode()[:400]}


def run(script: dict[str, Any]) -> dict[str, Any]:
    thread: dict[str, Any] = {}
    turns = []
    for text in script["messages"]:
        body = {"message": text, **({"thread_id": thread["id"]} if thread else {})}
        t0 = time.monotonic()
        out = call("POST", "/chat", body, {"X-Thread-Token": thread.get("token", "")})
        if out.get("thread_id"):
            thread = {"id": out["thread_id"], "token": out.get("thread_token", "")}
        shown = {k: v for k, v in out.items() if k != "thread_token"}
        turns.append({"customer": text, "seconds": round(time.monotonic() - t0, 1), "app": shown})
    key = PASSWORD.read_text(encoding="utf-8").strip()
    view = call("GET", f"/operator/threads/{thread['id']}", None, {HEADER: key})
    queue = call("GET", "/operator/queue", None, {HEADER: key})
    listed = [e for e in queue.get("escalations", []) if e["thread_id"] == thread["id"]]
    return {"thread_id": thread["id"], "turns": turns, "operator": view, "in_queue": listed}


if __name__ == "__main__":
    print(json.dumps(run(json.loads(sys.argv[1])), ensure_ascii=False, indent=1))

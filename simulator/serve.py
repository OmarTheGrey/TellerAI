"""The simulator service in `docker compose up` (contracts section 14).

It answers /healthz at once and, in a background thread, replays the full recorded `traffic` set
once at a steady pace: recorded model replies, with the real graph, gate, tools and telemetry.
Then it idles, still healthy. `SIM_LOOP=1` keeps replaying, for a demo. A missing recording set
or a failed replay is logged and reported on /healthz; the service stays up either way.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

log = logging.getLogger("teller.simulator")
STATUS = {"state": "starting", "runs": 0, "error": None}


class Health(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 - the stdlib's name
        body = json.dumps(STATUS).encode()
        self.send_response(200 if self.path.startswith("/healthz") else 404)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        return


def replay_forever() -> None:
    from simulator.run import run_sessions
    from simulator.sessions import build_specs
    from teller.telemetry.setup import init_telemetry

    init_telemetry(None)
    specs = build_specs()
    n = int(os.environ.get("SIM_N", "0") or 0)
    if n:
        specs = specs[:n]
    while True:
        STATUS["state"] = "replaying"
        try:
            run_sessions(
                specs,
                live=False,
                run=f"compose-{int(time.time())}",
                concurrency=int(os.environ.get("SIM_CONCURRENCY", "8")),
                pace_s=float(os.environ.get("SIM_PACE_S", "0")),
                out_root=Path(os.environ.get("SIM_OUT", "/tmp/simulator")),
            )
            STATUS["runs"] += 1
            log.info("simulator: replay %s finished", STATUS["runs"])
        except BaseException as e:  # noqa: BLE001 - the service stays healthy and says why
            STATUS["error"] = f"{type(e).__name__}: {str(e)[:300]}"
            log.warning("simulator: replay stopped: %s", STATUS["error"])
        if os.environ.get("SIM_LOOP") != "1":
            STATUS["state"] = "idle"
            return
        time.sleep(5)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    threading.Thread(target=replay_forever, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8080"))), Health).serve_forever()


if __name__ == "__main__":
    main()

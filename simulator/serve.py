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
from typing import Any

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


def replay_slice(k: int, procs: int, run: str, done: Any = None, stop: Any = None) -> None:
    """One replay process: every `procs`-th session from `k`, so each process passes through the
    normal mix into the shifted one. Its own replay endpoint and telemetry. When it has finished it
    counts itself in `done` and waits for `stop`: a process that exited would stop exporting its
    counters, and Prometheus would drop them five minutes later, so the sessions would vanish."""
    from simulator.run import PROFILE, run_sessions
    from simulator.sessions import build_specs
    from teller.telemetry.setup import init_telemetry, set_defaults

    set_defaults(release=PROFILE["prompt_version"])
    init_telemetry(None)
    specs = build_specs()
    n = int(os.environ.get("SIM_N", "0") or 0)
    if n:
        specs = specs[:n]
    run_sessions(
        specs[k::procs],
        live=False,
        run=f"{run}-p{k}",
        concurrency=int(os.environ.get("SIM_CONCURRENCY", "8")),
        pace_s=float(os.environ.get("SIM_PACE_S", "0")),
        out_root=Path(os.environ.get("SIM_OUT", "/tmp/simulator")),
    )
    if done is not None:
        with done.get_lock():
            done.value += 1
    if stop is not None:
        stop.wait()


def replay_forever() -> None:
    """Replay in SIM_PROCS processes (Python runs one CPU per process; the replay is CPU-bound)."""
    import multiprocessing as mp

    procs = max(int(os.environ.get("SIM_PROCS", "1") or 1), 1)
    ctx = mp.get_context("spawn")
    while True:
        STATUS["state"] = "replaying"
        try:
            run = f"compose-{int(time.time())}"
            done, stop = ctx.Value("i", 0), ctx.Event()
            workers = [
                ctx.Process(target=replay_slice, args=(k, procs, run, done, stop))
                for k in range(procs)
            ]
            for w in workers:
                w.start()
            # Wait until every process has finished its sessions (or one has died).
            while done.value < procs and not any(w.exitcode for w in workers):
                time.sleep(1)
            failed = [w.exitcode for w in workers if w.exitcode]
            if os.environ.get("SIM_LOOP") == "1":
                stop.set()  # a new replay replaces these processes and their counters
                for w in workers:
                    w.join()
            if failed:
                raise RuntimeError(f"{len(failed)} replay processes failed: exit codes {failed}")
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

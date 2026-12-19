"""The compose simulator's replay processes stay alive after their sessions, so their counters keep
being exported (Prometheus drops a series five minutes after its last sample)."""

from __future__ import annotations

import multiprocessing as mp
import threading

import pytest

from simulator import serve


def test_finished_slice_counts_itself_done_then_waits(monkeypatch: pytest.MonkeyPatch) -> None:
    import simulator.run as run_mod
    import teller.telemetry.setup as setup

    ran: list[int] = []
    monkeypatch.setattr(run_mod, "run_sessions", lambda specs, **kw: ran.append(len(specs)))
    monkeypatch.setattr(setup, "init_telemetry", lambda *_: None)
    done, stop = mp.Value("i", 0), threading.Event()
    t = threading.Thread(target=serve.replay_slice, args=(0, 4, "t", done, stop), daemon=True)
    t.start()
    t.join(timeout=30)
    assert ran and done.value == 1
    assert t.is_alive(), "the slice exited instead of waiting; its counters would go stale"
    stop.set()
    t.join(timeout=5)
    assert not t.is_alive()


def test_replay_slice_without_coordination_returns(monkeypatch: pytest.MonkeyPatch) -> None:
    import simulator.run as run_mod
    import teller.telemetry.setup as setup

    monkeypatch.setattr(run_mod, "run_sessions", lambda specs, **kw: None)
    monkeypatch.setattr(setup, "init_telemetry", lambda *_: None)
    serve.replay_slice(0, 4, "t")  # make traffic and tests: no done/stop, returns at once

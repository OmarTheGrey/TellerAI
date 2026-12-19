"""Decision 139: in recorded mode the agent's turn clock stands still, so a replay makes the same
decisions as the live run it reproduces however slow the machine; live mode keeps the real clock."""

from __future__ import annotations

import time

from teller.baselines.single import single_agent_session
from teller.config import Settings


def test_recorded_mode_turn_clock_stands_still() -> None:
    s = single_agent_session("p", settings=Settings(model_mode="recorded", models={"single": "m"}))
    a = s.deps.clock()
    time.sleep(0.01)
    assert s.deps.clock() == a


def test_live_mode_keeps_the_real_clock() -> None:
    s = single_agent_session("p", settings=Settings(model_mode="live", models={"single": "m"}))
    a = s.deps.clock()
    time.sleep(0.01)
    assert s.deps.clock() > a

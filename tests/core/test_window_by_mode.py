"""Decision 215: the 150,000-token window for the multi-agent, by model mode."""

from __future__ import annotations

from dataclasses import fields

import pytest

from teller.config import Settings
from teller.core.agents.common import MultiConfig
from teller.core.context import ContextBudget, estimate_tokens
from teller.core.session import Session, SessionConfig
from teller.sessions import agent_session
from tests.core.scripted import RoleLLM, multi_deps, say

REPLY = '{"steps": [], "respond": true, "reply": "ok"}'


def _deps(mode: str, **kw):  # type: ignore[no-untyped-def]
    settings = Settings(model_mode=mode, models={"planner": "m"})
    return agent_session("multi", "policy", settings=settings, llm=object(), **kw).deps


def test_live_multi_has_the_150k_window() -> None:
    d = _deps("live")
    assert d.sections is not None and d.sections.total_input == 150_000
    shares = [getattr(d.sections, f.name) for f in fields(ContextBudget) if f.name != "total_input"]
    assert sum(shares) <= d.sections.total_input, "the shares fit the window"
    base = ContextBudget.from_config()
    assert all(d.sections.share(f.name) > base.share(f.name) for f in fields(ContextBudget))
    assert d.multi is not None and d.multi.reader_passage_chars >= 7814, "documents are whole"


def test_recorded_multi_has_the_same_window() -> None:
    live, rec = _deps("live"), _deps("recorded")
    assert rec.sections == live.sections and rec.multi == live.multi


@pytest.mark.parametrize("mode", ["live", "recorded"])
def test_the_callers_version_and_arm_are_kept(mode: str) -> None:
    multi = MultiConfig.from_config(prompt_version="v004", tool_selection="all")
    d = _deps(mode, multi=multi)
    assert d.multi is not None
    assert (d.multi.prompt_version, d.multi.tool_selection) == ("v004", "all")


def test_the_graph_uses_the_window_it_is_given() -> None:
    def largest(sections: ContextBudget | None) -> int:
        llm = RoleLLM(planner=[], defaults={"planner": say(REPLY)})
        d = multi_deps(llm)
        d.sections = sections
        session = Session(d, pattern="multi")
        session.start("word " * 700, SessionConfig(thread_id="x"))
        for _ in range(20):
            session.resume("x", "word " * 700)
        return max(estimate_tokens(s["messages"]) for s in llm.seen)

    live = ContextBudget.from_config(changes=Settings(model_mode="live").context_window())
    assert largest(None) <= 16_000 < largest(live) <= 150_000

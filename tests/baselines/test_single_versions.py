"""The single agent's prompt and context view by model mode (decision 212).

Live and recorded runs use the same prompt, window and evidence, so a recorded run replays the
shipped agent (decision 215).
"""

from __future__ import annotations

from teller.baselines.single import single_agent_session
from teller.config import Settings
from teller.prompts import load_prompts


def _session(mode: str):  # type: ignore[no-untyped-def]
    return single_agent_session("p", settings=Settings(model_mode=mode, models={"single": "m"}))


def test_live_uses_v009_and_the_150k_window() -> None:
    d = _session("live").deps
    assert d.prompts["single"] == load_prompts("v009")["single"]
    assert d.budget is not None and d.budget.evidence == "full"
    assert d.budget.total_input == 150_000 and d.budget.conversation == 150_000


def test_recorded_mode_runs_the_same_agent() -> None:
    # Decision 215: the recordings were made again, so a keyless checkout shows the shipped agent.
    live, rec = _session("live").deps, _session("recorded").deps
    assert rec.prompts["single"] == live.prompts["single"] and rec.budget == live.budget


def test_settings_report_the_single_prompt_version() -> None:
    assert Settings(model_mode="live").single_agent()["prompt_version"] == "v009"
    assert Settings(model_mode="recorded").single_agent()["prompt_version"] == "v009"


def test_v007_search_results_carry_the_citation_marker() -> None:
    ctx = load_prompts("v007")["notices"]["context"]
    assert ctx["search_full_entry"].startswith("[doc:{id}]")
    assert ctx["search_entry"].startswith("[doc:{id}]")
    assert "[doc:" in load_prompts("v009")["single"]

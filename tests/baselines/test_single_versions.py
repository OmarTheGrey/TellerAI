"""The single agent's prompt and context view by model mode (decision 212).

Live runs use the improved prompt and the kept-evidence context; recorded runs replay what the
recordings were made with, so their requests stay byte-identical.
"""

from __future__ import annotations

from teller.baselines.single import single_agent_session
from teller.config import Settings
from teller.prompts import load_prompts


def _session(mode: str):  # type: ignore[no-untyped-def]
    return single_agent_session("p", settings=Settings(model_mode=mode, models={"single": "m"}))


def test_live_uses_v008_and_the_150k_window() -> None:
    d = _session("live").deps
    assert d.prompts["single"] == load_prompts("v008")["single"]
    assert d.budget is not None and d.budget.evidence == "full"
    assert d.budget.total_input == 150_000 and d.budget.conversation == 150_000


def test_recorded_replays_v001_and_titles() -> None:
    d = _session("recorded").deps
    assert d.prompts["single"] == load_prompts("v001")["single"]
    assert d.budget is None or (d.budget.evidence, d.budget.total_input) == ("titles", 16_000)


def test_settings_report_the_single_prompt_version() -> None:
    assert Settings(model_mode="live").single_agent()["prompt_version"] == "v007"
    assert Settings(model_mode="recorded").single_agent()["prompt_version"] == "v001"


def test_v007_search_results_carry_the_citation_marker() -> None:
    ctx = load_prompts("v007")["notices"]["context"]
    assert ctx["search_full_entry"].startswith("[doc:{id}]")
    assert ctx["search_entry"].startswith("[doc:{id}]")
    assert "[doc:" in load_prompts("v008")["single"]

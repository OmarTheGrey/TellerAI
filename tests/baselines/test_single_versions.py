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


def test_live_uses_v012_and_the_150k_window() -> None:
    d = _session("live").deps
    assert d.prompts["single"] == load_prompts("v012")["single"]
    assert d.budget is not None and d.budget.evidence == "full"
    assert d.budget.total_input == 150_000 and d.budget.conversation == 150_000


def test_recorded_mode_keeps_the_version_it_was_recorded_with() -> None:
    # Decision 218: the recordings were made with v009, before product pages and longer reasoning.
    live, rec = Settings(model_mode="live"), Settings(model_mode="recorded")
    assert (live.product_pages(), rec.product_pages()) == (True, False)
    assert rec.single_agent()["prompt_version"] == "v009"
    assert rec.output_limits("single")["reasoning"] == {"max_tokens": 1024}
    assert live.output_limits("single")["reasoning"] == {"max_tokens": 2048}
    assert live.output_limits("planner") == rec.output_limits("planner")
    live_budget, rec_budget = _session("live").deps.budget, _session("recorded").deps.budget
    assert rec_budget is not None and rec_budget.min_docs == 0
    assert live_budget is not None and live_budget.min_docs > 20


def test_settings_report_the_single_prompt_version() -> None:
    assert Settings(model_mode="live").single_agent()["prompt_version"] == "v012"


def test_v007_search_results_carry_the_citation_marker() -> None:
    ctx = load_prompts("v007")["notices"]["context"]
    assert ctx["search_full_entry"].startswith("[doc:{id}]")
    assert ctx["search_entry"].startswith("[doc:{id}]")
    assert "[doc:" in load_prompts("v009")["single"]

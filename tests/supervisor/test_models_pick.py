import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "models_pick", ROOT / "scripts" / "supervisor" / "models_pick.py"
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


mp = _load()
assign, MissingModel = mp.assign, mp.MissingModel

IDS = (
    "deepseek/deepseek-v4.1-flash",
    "deepseek/deepseek-v4.1-flash-1214",
    "z-ai/glm-5.3-flash",
    "nvidia/nemotron-3.5-super-vl",
)
CAT: list[dict[str, Any]] = [
    {"id": i, "canonical_slug": i + "-2026", "supported_parameters": ["tools", "temperature"]}
    for i in IDS
]
WANTED = yaml.safe_load((ROOT / "scripts" / "supervisor" / "models.yaml").read_text())


def family(lid: str) -> str:
    return lid.split("/")[1]


def test_assignment_matches_runbook() -> None:
    p = assign(CAT, WANTED)
    assert (
        p["TELLER_MODEL_STRONG"]
        == p["TELLER_MODEL_CHEAP"]
        == p["TELLER_MODEL_REFLECTION"]
        == "openrouter/deepseek/deepseek-v4.1-flash"
    )
    assert (
        p["TELLER_MODEL_USER_SIM"] == p["TELLER_MODEL_FALLBACK"] == "openrouter/z-ai/glm-5.3-flash"
    )
    assert p["TELLER_MODEL_JUDGE"] == "openrouter/nvidia/nemotron-3.5-super-vl"


def test_judge_family_differs_from_agent_and_customer() -> None:
    p = assign(CAT, WANTED)
    fams = {
        family(p["TELLER_MODEL_STRONG"]),
        family(p["TELLER_MODEL_USER_SIM"]),
        family(p["TELLER_MODEL_JUDGE"]),
    }
    assert len(fams) == 3


def test_compare_is_three_families() -> None:
    compare = assign(CAT, WANTED)["TELLER_MODELS_COMPARE"].split(",")
    assert len({family(m) for m in compare}) == 3


def test_labellers_three_on_two_models_none_the_judge() -> None:
    p = assign(CAT, WANTED)
    labs = p["TELLER_MODEL_LABELERS"].split(",")
    assert len(set(labs)) == 3 and len({family(m) for m in labs}) >= 2
    assert p["TELLER_MODEL_JUDGE"] not in labs


def test_missing_model_is_an_error_not_a_substitute() -> None:
    with pytest.raises(MissingModel):
        assign(CAT[:3], WANTED)


def test_model_without_tool_support_refused() -> None:
    no_tools = [
        dict(c, supported_parameters=["temperature"]) if c["id"].startswith("nvidia") else c
        for c in CAT
    ]
    with pytest.raises(MissingModel):
        assign(no_tools, WANTED)


def test_free_variant_refused() -> None:
    with pytest.raises(MissingModel):
        assign(CAT, {**WANTED, "TELLER_MODEL_JUDGE": "nvidia/nemotron-3.5-super-vl:free"})

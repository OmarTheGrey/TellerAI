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
    free = "nvidia/nemotron-3.5-super-vl:free"
    cat = [*CAT, {"id": free, "canonical_slug": free, "supported_parameters": ["tools"]}]
    with pytest.raises(MissingModel) as e:
        assign(cat, {**WANTED, "TELLER_MODEL_JUDGE": free})
    assert "free" in e.value.reason


# --- The spend path, offline (M0 review I7, M5). http_json and budget are replaced, so nothing
# here reaches OpenRouter or the real ledger, and .env and decision 101 are scratch files.


class Fake:
    def __init__(
        self, *, reserve: int = 0, record: int = 0, fail_probe: str = "", cost: Any = 0.001
    ):
        self.calls: list[tuple[str, ...]] = []
        self.codes = {"reserve": reserve, "record": record, "release": 0}
        self.fail_probe, self.cost = fail_probe, cost

    def http_json(self, url: str, body: Any = None, key: str = "") -> Any:
        if body is None:
            self.calls.append(("catalogue",))
            return {"data": CAT}
        self.calls.append(("probe", body["model"]))
        assert body["max_tokens"] == 1 and key == "sk-or-test-NOTREAL"
        if body["model"] == self.fail_probe:
            raise mp.urllib.error.URLError("down")
        usage = {} if self.cost is None else {"cost": self.cost}
        return {"choices": [{"message": {"content": "o"}}], "usage": usage}

    def budget(self, *args: str) -> int:
        self.calls.append(("budget", *args))
        return self.codes[args[0]]


@pytest.fixture
def scratch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    env = tmp_path / ".env"
    env.write_text('OPENROUTER_API_KEY="sk-or-test-NOTREAL"\r\nTELLER_BUDGET_USD=50\r\n')
    return env, tmp_path / "101-model-ids.md"


def run_main(fake: Fake, scratch: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> int:
    monkeypatch.setattr(mp, "http_json", fake.http_json)
    monkeypatch.setattr(mp, "budget", fake.budget)
    env, decision = scratch
    code: int = mp.main(env_path=env, decision_path=decision)
    return code


def kinds(fake: Fake) -> list[str]:
    return [c[0] if c[0] != "budget" else c[1] for c in fake.calls]


def test_reservation_comes_before_any_probe(scratch: tuple[Path, Path], monkeypatch: Any) -> None:
    fake = Fake()
    assert run_main(fake, scratch, monkeypatch) == 0
    k = kinds(fake)
    assert k.index("reserve") < k.index("probe") and k[-2:] == ["record", "release"]
    assert k.count("probe") == 4
    env = scratch[0].read_text()
    assert "TELLER_MODEL_JUDGE=openrouter/nvidia/nemotron-3.5-super-vl\n" in env
    assert 'OPENROUTER_API_KEY="sk-or-test-NOTREAL"' in env and "\r" not in env
    assert scratch[1].exists()


def test_refused_reservation_sends_no_probe(scratch: tuple[Path, Path], monkeypatch: Any) -> None:
    before = scratch[0].read_bytes()
    fake = Fake(reserve=2)
    assert run_main(fake, scratch, monkeypatch) != 0
    assert "probe" not in kinds(fake)
    assert scratch[0].read_bytes() == before and not scratch[1].exists()


def test_failed_probe_writes_nothing(scratch: tuple[Path, Path], monkeypatch: Any) -> None:
    before = scratch[0].read_bytes()
    fake = Fake(fail_probe="z-ai/glm-5.3-flash")
    assert run_main(fake, scratch, monkeypatch) != 0
    assert kinds(fake)[-2:] == ["record", "release"]  # the spend so far is still recorded
    assert scratch[0].read_bytes() == before and not scratch[1].exists()


def test_failed_record_is_an_error(scratch: tuple[Path, Path], monkeypatch: Any) -> None:
    before = scratch[0].read_bytes()
    assert run_main(Fake(record=2), scratch, monkeypatch) != 0
    assert scratch[0].read_bytes() == before and not scratch[1].exists()


def test_missing_cost_records_the_reserved_amount(
    scratch: tuple[Path, Path], monkeypatch: Any
) -> None:
    fake = Fake(cost=None)
    assert run_main(fake, scratch, monkeypatch) == 0
    record = next(c for c in fake.calls if c[:2] == ("budget", "record"))
    assert record[record.index("--usd") + 1] == "reserved"
    assert "--note" in record

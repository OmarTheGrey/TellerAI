import json
import os
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Result:
    code: int
    stdout: str
    stderr: str


Run = Callable[..., Result]


@pytest.fixture
def budget_dir(tmp_path: Path) -> Path:
    d = tmp_path / "budget"
    d.mkdir()
    (d / "costs.json").write_text(json.dumps({"workflow": 1.0, "single": 1.0, "multi": 1.0}))
    return d


@pytest.fixture
def ledger(budget_dir: Path) -> Path:
    return budget_dir / "ledger.jsonl"


@pytest.fixture
def run(budget_dir: Path, tmp_path: Path) -> Run:
    def _run(*args: str, ceiling: str) -> Result:
        env = dict(
            os.environ,
            BUDGET_DIR=str(budget_dir),
            TELLER_BUDGET_USD=ceiling,
            ENV_FILE=str(tmp_path / "no.env"),
        )
        p = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "budget.py"), *args],
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        return Result(p.returncode, p.stdout, p.stderr)

    return _run


@pytest.fixture
def rows() -> dict[str, Any]:
    data = yaml.safe_load((ROOT / "scripts" / "budget_rows.yaml").read_text(encoding="utf-8"))
    rows: dict[str, Any] = data["rows"]
    return rows


def test_refuses_without_a_ceiling(run: Run) -> None:
    r = run("reserve", "--row", "pilot", ceiling="")
    assert r.code == 2 and "TELLER_BUDGET_USD" in r.stderr


def test_fifteen_percent_stays_unreserved(run: Run) -> None:
    assert run("reserve", "--row", "pilot", "--conversations", "85", ceiling="100").code == 0
    assert run("reserve", "--row", "examiner", "--conversations", "1", ceiling="100").code == 2


def test_refusal_leaves_ledger_unchanged(run: Run, ledger: Path) -> None:
    run("reserve", "--row", "pilot", ceiling="100")
    before = ledger.read_text()
    run("reserve", "--row", "final", ceiling="100")
    assert ledger.read_text() == before


def test_drop_plan_order(run: Run) -> None:
    out = run("drop-plan", ceiling="3000").stdout.split()
    order = ["nightly_demo", "fuzz_live", "redteam_declined", "tau_heldout", "models", "gepa"]
    assert out and out[:6] == order[: len(out)]
    assert "final" not in out and "sim_record_m3" not in out


def test_protected_row_that_cannot_run_is_code_3(run: Run) -> None:
    assert run("reserve", "--row", "final", ceiling="500").code == 3


def test_final_is_never_cut_below_five_runs(rows: dict[str, Any]) -> None:
    assert rows["final"]["conversations"] == 36 * 5 * 4 and rows["final"]["protected"] is True


def test_rows_total_matches_the_spec(rows: dict[str, Any]) -> None:
    handoff = [
        "baseline_workflow",
        "models",
        "ablation",
        "learning_dev",
        "rca",
        "gepa",
        "redteam",
        "sim_ab",
        "final",
        "tau_heldout",
    ]
    assert sum(rows[r]["conversations"] for r in handoff) == 3470


def test_record_then_status(run: Run) -> None:
    run("reserve", "--row", "pilot", ceiling="100")
    run("record", "--row", "pilot", "--usd", "4.5", "--conversations", "10", ceiling="100")
    s = json.loads(run("status", "--json", ceiling="100").stdout)
    assert s["spent_usd"] == 4.5 and s["ceiling_usd"] == 100


def test_truncated_last_line_is_skipped_with_a_warning(run: Run, ledger: Path) -> None:
    run("reserve", "--row", "pilot", ceiling="100")
    ledger.write_text(ledger.read_text() + '{"ts": "2026', encoding="utf-8")
    r = run("status", "--json", ceiling="100")
    assert r.code == 0 and "skipped" in r.stderr


def test_probe_row_is_reserved_and_protected(rows: dict[str, Any]) -> None:
    assert rows["models_probe"]["conversations"] == 4 and rows["models_probe"]["protected"] is True

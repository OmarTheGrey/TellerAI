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
    # A ceiling far below the projection: every droppable row is listed, in drop_rank order.
    out = run("drop-plan", ceiling="100").stdout.split()
    order = ["nightly_demo", "fuzz_live", "redteam_declined", "tau_heldout", "models", "gepa"]
    assert out == order
    assert "final" not in out and "sim_record_m3" not in out


def test_protected_row_that_cannot_run_is_code_3(run: Run) -> None:
    assert run("reserve", "--row", "final", ceiling="100").code == 3


def test_final_is_sized_by_the_sizing_file(rows: dict[str, Any]) -> None:
    """Decision 196: the held-out run is 36 cases x the arms x the runs evals/sizing.yaml gives;
    decision 213: three arms, because multi_learn was never built."""
    from evals import sizing
    from evals.vault import HELDOUT_ARMS

    e = sizing.entry("final")
    assert e["arms"] == len(HELDOUT_ARMS) == 3
    assert rows["final"]["conversations"] == 36 * e["arms"] * e["runs"] and e["cases"] == 36
    assert rows["final"]["protected"] is True


def test_rows_total_matches_the_sizing_file(rows: dict[str, Any]) -> None:
    """The HANDOFF's 3,470 conversations became these sizes under decision 196."""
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
    assert (
        sum(rows[r]["conversations"] for r in handoff)
        == 120 + 48 + 96 + 56 + 50 + 88 + 100 + 160 + 108 + 0  # rca: 197; final: 213
    )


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


# --- M0 review fixes: I1 (record discipline), I2 (append after a crash), I3 (ceiling and
# overrides), M5 (recording the reserved amount).


def events(ledger: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in ledger.read_text().splitlines() if x.strip()]


def test_record_needs_an_open_reservation(run: Run, ledger: Path) -> None:
    r = run("record", "--row", "pilot", "--usd", "3", "--conversations", "1", ceiling="100")
    assert r.code == 2 and not ledger.exists()
    run("reserve", "--row", "pilot", ceiling="100")
    run("release", "--row", "pilot", ceiling="100")
    before = ledger.read_text()
    r = run("record", "--row", "pilot", "--usd", "3", "--conversations", "1", ceiling="100")
    assert r.code == 2 and ledger.read_text() == before
    assert (
        run("record", "--row", "nope", "--usd", "1", "--conversations", "1", ceiling="100").code
        == 2
    )


@pytest.mark.parametrize(
    "args",
    [
        ("record", "--row", "pilot", "--usd", "-15", "--conversations", "0"),
        ("record", "--row", "pilot", "--usd", "1", "--conversations", "-1"),
        ("record", "--row", "pilot", "--usd", "nan", "--conversations", "1"),
        ("reserve", "--row", "pilot", "--conversations", "-500"),
        ("reserve", "--row", "pilot", "--conversations", "0"),
    ],
)
def test_negative_or_odd_amounts_are_refused(run: Run, ledger: Path, args: tuple[str, ...]) -> None:
    run("reserve", "--row", "examiner", ceiling="100")
    before = ledger.read_text()
    assert run(*args, ceiling="100").code == 2
    assert ledger.read_text() == before


def test_record_past_the_reservation_warns_and_notes_it(run: Run, ledger: Path) -> None:
    run("reserve", "--row", "pilot", ceiling="100")  # 10 conversations at $1
    r = run("record", "--row", "pilot", "--usd", "12", "--conversations", "10", ceiling="100")
    assert r.code == 0 and "warning" in r.stderr
    assert events(ledger)[-1]["note"].startswith("over_reservation")


def test_record_the_reserved_amount(run: Run) -> None:
    run("reserve", "--row", "pilot", "--conversations", "4", ceiling="100")
    r = run("record", "--row", "pilot", "--usd", "reserved", "--conversations", "4", ceiling="100")
    assert r.code == 0
    assert json.loads(run("status", "--json", ceiling="100").stdout)["spent_usd"] == 4.0


def test_append_after_a_cut_off_line_keeps_the_new_event(run: Run, ledger: Path) -> None:
    run("reserve", "--row", "pilot", ceiling="100")  # $10
    ledger.write_text(ledger.read_text() + '{"ts": "2026', encoding="utf-8")
    assert run("reserve", "--row", "examiner", "--conversations", "1", ceiling="100").code == 0
    s = json.loads(run("status", "--json", ceiling="100").stdout)
    assert s["reserved_usd"] == 11.0


def test_reserve_refuses_a_ledger_broken_in_the_middle(run: Run, ledger: Path) -> None:
    run("reserve", "--row", "pilot", "--conversations", "1", ceiling="100")
    run("reserve", "--row", "examiner", "--conversations", "1", ceiling="100")
    lines = ledger.read_text().splitlines()
    ledger.write_text(lines[0][:20] + "\n" + lines[1] + "\n", encoding="utf-8")
    before = ledger.read_text()
    assert run("reserve", "--row", "examiner", "--conversations", "1", ceiling="100").code == 2
    assert ledger.read_text() == before


@pytest.mark.parametrize("bad", ["inf", "nan", "-5", "0", "lots"])
def test_non_finite_or_non_positive_ceiling_is_refused(run: Run, bad: str) -> None:
    assert run("reserve", "--row", "pilot", "--conversations", "1", ceiling=bad).code == 2


@pytest.fixture
def fake_repo(tmp_path: Path) -> Path:
    """A copy of budget.py and its rows in a scratch repo whose .env holds a $50 ceiling."""
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    for f in ("budget.py", "budget_rows.yaml"):
        (repo / "scripts" / f).write_bytes((ROOT / "scripts" / f).read_bytes())
    (repo / ".env").write_text("TELLER_BUDGET_USD=50 # cap\r\n", encoding="utf-8")
    (repo / "results" / "budget").mkdir(parents=True)
    (repo / "results" / "budget" / "costs.json").write_text(
        json.dumps({"workflow": 1.0, "single": 1.0, "multi": 1.0})
    )
    return repo


def run_in(repo: Path, *args: str, **env: str) -> Result:
    base = {k: v for k, v in os.environ.items() if k not in ("BUDGET_DIR", "ENV_FILE")}
    base.pop("TELLER_BUDGET_USD", None)
    p = subprocess.run(
        [sys.executable, str(repo / "scripts" / "budget.py"), *args],
        env={**base, **env},
        capture_output=True,
        text=True,
        timeout=60,
    )
    return Result(p.returncode, p.stdout, p.stderr)


def test_environment_can_only_lower_the_ceiling(fake_repo: Path) -> None:
    status = json.loads(run_in(fake_repo, "status", "--json", TELLER_BUDGET_USD="1000").stdout)
    assert status["ceiling_usd"] == 50
    status = json.loads(run_in(fake_repo, "status", "--json", TELLER_BUDGET_USD="10").stdout)
    assert status["ceiling_usd"] == 10
    # 45 conversations at $1 pass 85% of $50 even though the environment says $1000
    r = run_in(
        fake_repo, "reserve", "--row", "pilot", "--conversations", "45", TELLER_BUDGET_USD="1000"
    )
    assert r.code in (2, 3)


def test_environment_alone_does_not_set_the_real_ceiling(fake_repo: Path) -> None:
    (fake_repo / ".env").write_text("OTHER=1\n")
    r = run_in(
        fake_repo, "reserve", "--row", "pilot", "--conversations", "1", TELLER_BUDGET_USD="100"
    )
    assert r.code == 2


def test_ledger_override_alone_is_refused_while_the_real_ceiling_is_set(
    fake_repo: Path, tmp_path: Path
) -> None:
    r = run_in(
        fake_repo,
        "reserve",
        "--row",
        "pilot",
        "--conversations",
        "1",
        BUDGET_DIR=str(tmp_path / "elsewhere"),
    )
    assert r.code == 2 and "BUDGET_DIR" in r.stderr


def test_overrides_inside_the_repo_are_refused(fake_repo: Path, tmp_path: Path) -> None:
    (tmp_path / "x.env").write_text("TELLER_BUDGET_USD=100\n")
    inside = str(fake_repo / "results" / "other")
    r = run_in(fake_repo, "status", BUDGET_DIR=inside, ENV_FILE=str(tmp_path / "x.env"))
    assert r.code == 2
    r = run_in(
        fake_repo, "status", BUDGET_DIR=str(tmp_path / "l"), ENV_FILE=str(fake_repo / ".env")
    )
    assert r.code == 2


def test_overrides_outside_the_repo_are_logged(fake_repo: Path, tmp_path: Path) -> None:
    (tmp_path / "x.env").write_text("TELLER_BUDGET_USD=100\n")
    r = run_in(
        fake_repo, "status", BUDGET_DIR=str(tmp_path / "l"), ENV_FILE=str(tmp_path / "x.env")
    )
    assert r.code == 0 and "override" in r.stderr


# --- M1: measured costs, estimated rows, per-unit rows (M0 review M1, deferred to M1).


def test_rows_for_non_conversation_model_calls(rows: dict[str, Any]) -> None:
    for name in ("judge", "labelling", "reranker", "deepteam"):
        assert name in rows, name
        assert rows[name]["usd_per_unit"] > 0 and rows[name]["unit"]


def test_unreserved_fraction_comes_from_the_rows_file() -> None:
    data = yaml.safe_load((ROOT / "scripts" / "budget_rows.yaml").read_text(encoding="utf-8"))
    assert data["unreserved_fraction"] == 0.15
    assert "UNRESERVED = 0.15" not in (ROOT / "scripts" / "budget.py").read_text(encoding="utf-8")


def test_projection_lists_every_row_with_a_cost(
    run: Run, budget_dir: Path, rows: dict[str, Any], tmp_path: Path
) -> None:
    (budget_dir / "costs.json").write_text(json.dumps({"workflow": 0.01, "single": 0.02}))
    out = tmp_path / "projection.md"
    r = run("project", "--out", str(out), ceiling="20")
    assert r.code == 0, r.stderr
    text = out.read_text(encoding="utf-8")
    for name in rows:
        line = next((x for x in text.splitlines() if x.startswith(f"| {name} |")), None)
        assert line is not None, name
        assert any(ch.isdigit() for ch in line)
    multi = next(x for x in text.splitlines() if x.startswith("| ablation |"))
    assert "0.0600" in multi and "estimated" in multi, "multi = single x 3, marked estimated"
    single = next(x for x in text.splitlines() if x.startswith("| baseline_single |"))
    assert "0.0200" in single and "measured" in single
    assert "Total" in text


def test_dropped_row_cannot_be_reserved(run: Run) -> None:
    assert run("drop-plan", "--apply", ceiling="3000").code in (0, 3)
    assert run("reserve", "--row", "nightly_demo", ceiling="3000").code == 2


def test_partial_drop_keeps_the_rest_of_the_row(
    run: Run, ledger: Path, rows: dict[str, Any]
) -> None:
    run("drop-plan", "--apply", ceiling="100")
    drops = [e for e in events(ledger) if e["event"] == "drop"]
    models = [e for e in drops if e["row"] == "models"]
    assert models, "models is dropped at this ceiling"
    part, full = rows["models"]["partial"], rows["models"]["conversations"]
    assert models[0]["conversations"] == part, "only the second compare model is dropped"
    r = run("reserve", "--row", "models", ceiling="1000000")
    assert r.code == 0 and f"{full - part} conversations" in r.stdout


def test_spent_rows_project_their_actual_ledger_figures(
    run: Run, budget_dir: Path, tmp_path: Path
) -> None:
    """M1 review M5: a row that has run shows what it cost, not a made-up estimate."""
    (budget_dir / "costs.json").write_text(json.dumps({"workflow": 0.01, "single": 0.02}))
    run("reserve", "--row", "models_probe", ceiling="20")
    run(
        "record", "--row", "models_probe", "--usd", "0.000014", "--conversations", "4", ceiling="20"
    )
    run("release", "--row", "models_probe", ceiling="20")
    out = tmp_path / "p.md"
    assert run("project", "--out", str(out), ceiling="20").code == 0
    line = next(x for x in out.read_text().splitlines() if x.startswith("| models_probe |"))
    assert "0.00" in line and "spent" in line
    assert "0.0147" not in line and "0.06" not in line


def test_a_row_that_ran_in_part_projects_its_spend_plus_what_is_left(
    run: Run, budget_dir: Path, tmp_path: Path
) -> None:
    """Decision 196: m5_pilot's 6 ran; make all-tools' 24 are still to come and are projected."""
    (budget_dir / "costs.json").write_text(
        json.dumps({"workflow": 0.01, "single": 0.02, "multi": 0.03})
    )
    run("reserve", "--row", "m5_pilot", "--conversations", "6", ceiling="20")
    run("record", "--row", "m5_pilot", "--usd", "0.1", "--conversations", "6", ceiling="20")
    run("release", "--row", "m5_pilot", ceiling="20")
    out = tmp_path / "p.md"
    assert run("project", "--out", str(out), ceiling="20").code == 0
    line = next(x for x in out.read_text().splitlines() if x.startswith("| m5_pilot |"))
    assert "| 0.82 |" in line, line  # 0.10 spent + 24 x 0.03
    assert "spent (ledger) + 24 projected" in line


def test_projection_can_be_shown_against_a_given_ceiling(
    run: Run, budget_dir: Path, tmp_path: Path
) -> None:
    out = tmp_path / "p.md"
    r = run("project", "--out", str(out), "--ceiling", "30", ceiling="20")
    assert r.code == 0, r.stderr
    text = out.read_text()
    assert "Ceiling $30.00 (given with --ceiling" in text and "$25.50 can be reserved" in text


def test_pilot_row_is_for_both_baselines(rows: dict[str, Any]) -> None:
    assert rows["pilot"]["system"] == "baselines"


def test_ci_row_moves_only_with_the_ci_secret(run: Run, monkeypatch: Any) -> None:
    """blocked_pr funds CI through the TELLER_CI_BUDGET_USD secret, so it is reserved and released
    only through make ci-reserve / ci-release, which also update the secret (M2 review I4)."""
    monkeypatch.delenv("TELLER_CI_SECRET_SYNC", raising=False)
    r = run("reserve", "--row", "blocked_pr", "--conversations", "2", ceiling="100")
    assert r.code == 2 and "make ci-reserve" in r.stderr
    monkeypatch.setenv("TELLER_CI_SECRET_SYNC", "1")
    assert run("reserve", "--row", "blocked_pr", "--conversations", "2", ceiling="100").code == 0
    monkeypatch.delenv("TELLER_CI_SECRET_SYNC")
    r = run("release", "--row", "blocked_pr", ceiling="100")
    assert r.code == 2 and "make ci-release" in r.stderr
    monkeypatch.setenv("TELLER_CI_SECRET_SYNC", "1")
    assert run("release", "--row", "blocked_pr", ceiling="100").code == 0

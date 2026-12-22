"""`make musthaves` (decision 214): the four must-haves are checked and their logs kept in
results/musthaves/; evals.musthaves reads those logs into summary.json, which the report's claims
use. A must-have counts as met only when its log shows it passed."""

from __future__ import annotations

import json
from pathlib import Path

from evals import musthaves

SECRETS = (
    "6:54AM INF 236 commits scanned.\n"
    "6:54AM INF scanned ~459 MB in 36.1s\n"
    "6:54AM INF no leaks found\n"
)
CHECKS = """== 1. clean start
ok: stack starts healthy with no key
== 2. eval set
validate: 36 held-out entries checked
validate: 24 dev cases checked; 0 problems
== 3. traffic simulator (make traffic N=20)
simulator: 20 sessions run (replay-x); 0 with a recording miss; 0 missed requests
ok: must-haves pass
"""
SESSIONS = """stack healthy after 412s
t=430s conversations=12
t=1300s conversations=320
RESULT ok: 320 sessions visible in Prometheus
"""


def make_root(
    tmp: Path, secrets: str = SECRETS, checks: str = CHECKS, sessions: str = SESSIONS
) -> Path:
    d = tmp / "results/musthaves"
    d.mkdir(parents=True)
    (d / "secrets.log").write_text(secrets, encoding="utf-8")
    (d / "checks.log").write_text(checks, encoding="utf-8")
    (d / "sessions.log").write_text(sessions, encoding="utf-8")
    rec = tmp / "results/simulator/m3/sessions.jsonl"
    rec.parent.mkdir(parents=True)
    faults = ["tool_timeout"] * 3 + ["slow_model"] * 2 + [None] * 5
    rec.write_text(
        "".join(
            json.dumps({"session_id": f"s{i}", "fault": f}) + "\n" for i, f in enumerate(faults)
        )
    )
    tasks = tmp / "evals/tau2-bench/data/tau2/domains/banking_knowledge/tasks.json"
    tasks.parent.mkdir(parents=True)
    tasks.write_text(json.dumps([{"id": f"task_{i:03d}"} for i in range(4)]), encoding="utf-8")
    sp = tmp / "evals/splits"
    sp.mkdir(parents=True)
    (sp / "tau_dev.txt").write_text("task_000\n", encoding="utf-8")
    (sp / "tau_heldout.txt").write_text("task_001\ntask_002\n", encoding="utf-8")
    return tmp


def test_summary_reads_every_must_have(tmp_path: Path) -> None:
    s = musthaves.summarize(make_root(tmp_path), commit="c" * 40)
    assert s["commit"] == "c" * 40
    assert s["secrets"] == {"commits_scanned": 236, "leaks": 0, "met": True}
    assert s["compose_up"] == {"clean_copy_healthy": True, "met": True}
    assert s["eval_set"] == {
        "dev_cases": 24, "heldout_cases": 36, "problems": 0,
        "tau2_tasks": 4, "tau_dev": 1, "tau_heldout": 2, "met": True,
    }  # fmt: skip
    assert s["simulator"]["replay"] == {"sessions": 20, "misses": 0}
    assert s["simulator"]["prometheus_sessions"] == 320
    assert s["simulator"]["recorded"] == {"sessions": 10, "fault_sessions": 5, "fault_kinds": 2}
    assert s["simulator"]["met"] is True
    assert s["all_met"] is True


def test_a_leak_fails_the_secrets_must_have(tmp_path: Path) -> None:
    root = make_root(tmp_path, secrets="236 commits scanned.\nWRN leaks found: 1\n")
    s = musthaves.summarize(root, commit="c" * 40)
    assert s["secrets"]["met"] is False and s["all_met"] is False


def test_fewer_than_300_sessions_fails_the_simulator_must_have(tmp_path: Path) -> None:
    root = make_root(tmp_path, sessions="t=900s conversations=120\nRESULT FAIL: only 120\n")
    s = musthaves.summarize(root, commit="c" * 40)
    assert s["simulator"]["prometheus_sessions"] == 120
    assert s["simulator"]["met"] is False and s["all_met"] is False


def test_a_failed_clean_start_fails_compose_up(tmp_path: Path) -> None:
    root = make_root(tmp_path, checks=CHECKS.replace("ok: stack starts healthy with no key\n", ""))
    s = musthaves.summarize(root, commit="c" * 40)
    assert s["compose_up"]["met"] is False and s["all_met"] is False

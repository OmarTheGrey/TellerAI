"""The report (plan 11 task 1, WP 10.1 and 10.2): rendered from docs/report.tmpl.md and results/
only, every number followed by its claim marker, organized by C1 to C13, each scenario target
marked met or missed, one Methods section generated from the records, and wording that follows
the records (labels, walkthroughs, reviews)."""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path

import pytest
import yaml

from evals import claims, report

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def rendered(tmp_path_factory: pytest.TempPathFactory) -> str:
    out = tmp_path_factory.mktemp("report") / "report.md"
    report.render(root=ROOT, out=out)
    return out.read_text(encoding="utf-8")


# --- numbers and markers --------------------------------------------------------------------


def test_every_number_has_a_claim_marker(rendered: str, tmp_path: Path) -> None:
    p = tmp_path / "r.md"
    p.write_text(rendered, encoding="utf-8")
    assert report.check(p) == []
    ids = {
        c["id"] for c in yaml.safe_load((ROOT / "evals/claims.yaml").read_text("utf-8"))["claims"]
    }
    markers = set(re.findall(r"<!--\s*claim:\s*([^\s>]+?)\s*-->", rendered))
    assert len(markers) >= 13
    assert markers <= ids


def test_bare_number_fails_check(tmp_path: Path) -> None:
    p = tmp_path / "r.md"
    p.write_text(
        "The single agent passed 0.63 of dev cases.\n"
        "Covered: 0.40 [0.21, 0.58]<!--claim:m5.ablation-->.\n"
        "Not covered by a later marker: 0.3 and 0.5<!--claim:m5.ablation-->.\n"
        "A cost of $12.50 here.\n",
        encoding="utf-8",
    )
    found = report.check(p)
    numbers = sorted(f.split(" | ")[0].split(": ", 1)[1] for f in found)
    assert numbers == ["0.3", "0.63", "12.50"], found


def test_identifiers_dates_and_code_are_exempt(tmp_path: Path) -> None:
    p = tmp_path / "r.md"
    p.write_text(
        "## C9 Validation (M2, S1 to S5)\n"
        "Rows C1 to C13, case task_004, prompt v004, model deepseek-v4.1-flash, claim c9.pass.x.\n"
        "Written on 2026-12-19 at 18:54, see decision 122 and decisions 196 and 201, PR #1.\n"
        "Run `make test T=tests/evals/test_x.py` or `make case FILE=a1.yaml`.\n"
        "See [the run](https://github.com/o/r/actions/runs/50441633343).\n"
        "```text\nruns: 120\n```\n"
        "1. a numbered list item\n",
        encoding="utf-8",
    )
    assert report.check(p) == []


def test_recorded_runs_refused(tmp_path: Path) -> None:
    run = {"case_id": "c1", "run": 1, "pass": True, "model_mode": "recorded"}
    (tmp_path / "results/x/a").mkdir(parents=True)
    (tmp_path / "results/x/a/runs.jsonl").write_text(json.dumps(run) + "\n", encoding="utf-8")
    recipe = {"fn": "mean", "file": "results/x/a/runs.jsonl", "field": "pass"}
    claim = {"id": "c9.x", "value": 1.0, "sources": ["results/x/a/runs.jsonl"], "compute": recipe}
    (tmp_path / "evals").mkdir()
    (tmp_path / "evals/claims.yaml").write_text(yaml.safe_dump({"claims": [claim]}), "utf-8")
    with pytest.raises(claims.RecordedRunRefused):
        claims.compute("c9.x", root=tmp_path)
    assert claims.reproduce("c9.x", root=tmp_path).matches is False


# --- structure ------------------------------------------------------------------------------


def test_open_problems_reports_failing_checks_without_open_marker(tmp_path: Path) -> None:
    (tmp_path / "build").mkdir()
    (tmp_path / "build/BLOCKED.md").write_text(
        "# Checks that can't pass honestly\n\n## Per milestone: what still fails\n\n| M5 | x |\n\n"
        "## Resolved along the way\n\n- fixed\n",
        encoding="utf-8",
    )
    text = report._open_problems(tmp_path)
    assert "no open problem" not in text
    assert "still fails" in text


def test_open_problems_none_when_only_resolved(tmp_path: Path) -> None:
    (tmp_path / "build").mkdir()
    (tmp_path / "build/BLOCKED.md").write_text(
        "# Checks\n\n## Resolved along the way\n\n- fixed\n", encoding="utf-8"
    )
    assert "no open problem" in report._open_problems(tmp_path)


def test_ab_block_reads_as_a_sentence() -> None:
    claims_ = {
        "c11.ab": {
            "value": {
                "a_resolved": 0.2375,
                "b_resolved": 0.25,
                "difference": 0.0125,
                "n_per_arm": 80,
            },
            "interval": {"difference": [-0.125, 0.1375]},
        }
    }
    text = report._ab_block(ROOT, claims_)
    assert not text.lstrip().startswith("-")
    assert "80" in text and "24%" in text and "25%" in text
    assert "[-0.125, 0.138]" in text
    assert "not the same as equal" in text


def test_sections_c1_to_c13_present(rendered: str) -> None:
    for c in range(1, 14):
        assert re.search(rf"^#+ .*\bC{c}\b", rendered, re.M), f"no section for C{c}"
    assert len(re.findall(r"^#+ .*methods", rendered, re.M | re.I)) == 1
    assert "deepeval.red_team" in rendered
    assert re.search(r"nightly", rendered, re.I)
    assert re.search(r"still work", rendered, re.I)
    url = json.loads((ROOT / "docs/evidence/blocked-pr.json").read_text("utf-8"))["url"]
    assert url in rendered


def test_each_target_marked_met_or_missed(rendered: str) -> None:
    # In the rendered report every scenario line says met or missed (or that neither is known yet).
    for s in ("S1", "S2", "S3", "S4", "S5"):
        lines = [ln for ln in rendered.splitlines() if re.search(rf"\b{s}\b", ln)]
        assert any(re.search(r"\b(met|missed)\b", ln, re.I) for ln in lines), s
    targets = yaml.safe_load((ROOT / "evals/targets.yaml").read_text("utf-8"))["targets"]
    # With results: a value inside the bound is met, outside is missed.
    have = {
        "c1.target.S2.fully_resolved_rate": {"value": 0.7},
        "c1.target.S3.fully_resolved_rate": {"value": 0.2},
    }
    rows = report.target_status(targets, have, final_present=True)
    by = {(r["scenario"], r["metric"]): r["status"] for r in rows}
    assert by[("S2", "fully_resolved_rate")] == "met"
    assert by[("S3", "fully_resolved_rate")] == "missed"
    assert by[("S1", "correct_with_citation_rate")] == "not judged"
    # Without the held-out run: nothing is judged, and the report says why.
    rows = report.target_status(targets, {}, final_present=False)
    assert {r["status"] for r in rows} == {"not judged"}
    assert all("held-out run was not made" in r["why"] for r in rows)


# --- Methods --------------------------------------------------------------------------------


def methods_repo(tmp: Path) -> Path:
    (tmp / "build/repairs").mkdir(parents=True)
    (tmp / "build/reviews").mkdir(parents=True)
    (tmp / "results/budget").mkdir(parents=True)
    (tmp / "build/SUPERVISOR_LOG.md").write_text(
        "# Teller build log\n\n## 2026-12-18: Kickoff started\n\n- Kickoff.\n"
        "- Dec 19: M2 built by one Opus implementer.\n- Dec 19: M3 built in the main checkout.\n",
        encoding="utf-8",
    )
    (tmp / "build/repairs/LOG.md").write_text(
        "- 2026-12-19T00:12:17Z M1 build/repairs/M1-hidden-count.patch sha256 33c1\n"
        "- 2026-12-20T00:12:17Z M4 build/repairs/150-accept-M4.patch sha256 44d2\n",
        encoding="utf-8",
    )
    (tmp / "build/reviews/M2.md").write_text(
        "# M2 review\n\nReviewer: a fresh Opus subagent (read-only).\n", encoding="utf-8"
    )
    (tmp / "build/reviews/M3.md").write_text(
        "# M3 review\n\nNo review was done. On 2026-12-19 the owner asked the build to skip "
        "reviewer subagents.\n",
        encoding="utf-8",
    )
    rows = [
        {"event": "reserve", "row": "baseline_single", "usd": 1.0},
        {"event": "record", "row": "baseline_single", "usd": 0.5},
        {"event": "drop", "row": "nightly_demo", "usd": 0.0},
        {"event": "drop", "row": "tau_heldout", "usd": 0.0},
    ]
    (tmp / "results/budget/ledger.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8"
    )
    return tmp


def test_methods_lists_repairs_drops_and_review_status(tmp_path: Path) -> None:
    text = report.methods(root=methods_repo(tmp_path))
    assert "M1-hidden-count" in text and "150-accept-M4" in text
    assert "nightly_demo" in text and "tau_heldout" in text
    assert "baseline_single" in text
    assert re.search(r"M3[^.\n]*no review", text, re.I)
    assert re.search(r"M2[^.\n]*review", text, re.I)
    assert "owner's request" in text
    out = tmp_path / "m.md"
    out.write_text(text, encoding="utf-8")
    assert report.check(out) == []


# --- wording follows the records -------------------------------------------------------------


def write_labels(tmp: Path, reviewer: str = "", sessions: bool = False) -> Path:
    from teller.labels import COLUMNS

    p = tmp / "evals/judge/labels.csv"
    p.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    for i in range(3):
        r = {k: "" for k in COLUMNS}
        r.update(transcript=f"t{i}", split="test", question="clear", draft_label="yes")
        if reviewer:
            r.update(reviewer=reviewer, reviewed_at="2026-12-20T10:00:00Z", reviewer_label="yes")
        rows.append(r)
    with p.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(COLUMNS))
        w.writeheader()
        w.writerows(rows)
    if sessions:
        s = tmp / "results/judge/review_sessions.jsonl"
        s.parent.mkdir(parents=True, exist_ok=True)
        s.write_text(
            "".join(
                json.dumps(
                    {
                        "transcript": r["transcript"],
                        "question": "clear",
                        "label": "yes",
                        "reviewer": reviewer,
                    }
                )
                + "\n"
                for r in rows
            ),  # fmt: skip
            encoding="utf-8",
        )
    return tmp


def test_wording_draft_labels_when_unreviewed(tmp_path: Path, rendered: str) -> None:
    text = report.label_wording(root=write_labels(tmp_path))
    assert "draft labels, awaiting review" in text
    assert "reviewed and corrected by" not in text
    from teller.labels import read_labels, review_status

    if not review_status(read_labels(ROOT / "evals/judge/labels.csv"))["n_reviewed"]:
        assert "draft labels, awaiting review" in rendered
        assert "reviewed and corrected by" not in rendered


def test_wording_updates_when_reviewed(tmp_path: Path) -> None:
    text = report.label_wording(
        root=write_labels(tmp_path, reviewer="Dana Reviewer", sessions=True)
    )
    assert "reviewed and corrected by Dana Reviewer" in text
    assert "awaiting review" not in text


def test_no_person_credited_without_record(tmp_path: Path, rendered: str) -> None:
    # Reviewer columns filled without the review page's session record credit nobody.
    text = report.label_wording(root=write_labels(tmp_path, reviewer="Dana Reviewer"))
    assert "Dana Reviewer" not in text
    assert "draft labels, awaiting review" in text
    # The rendered report credits no reviewer, tester or user that the records don't name.
    assert not re.search(r"reviewed by (?!a |the |no )", rendered, re.I)
    assert not re.search(r"\b(tested|reviewed|approved) by Omar\b", rendered)
    users = ROOT / "results/users"
    if not users.is_dir() or not any(users.iterdir()):
        assert "simulated walkthrough" in rendered.lower()
        assert not re.search(r"\b\d+ (real )?users\b", rendered)
    for m in range(3, 10):
        review = ROOT / f"build/reviews/M{m}.md"
        if review.is_file() and "No review was done" in review.read_text("utf-8"):
            assert re.search(rf"M{m}\b[^\n]*no review", rendered, re.I), f"M{m}"


def test_held_out_run_is_present_once_its_log_exists(tmp_path: Path) -> None:
    # make heldout writes evals/HELDOUT_LOG.md on completion and no summary.json (decision 213), so
    # the log is what marks the held-out run as made.
    assert not report.final_present(tmp_path)
    (tmp_path / "evals").mkdir()
    (tmp_path / "evals/HELDOUT_LOG.md").write_text("# Held-out run\n", encoding="utf-8")
    assert report.final_present(tmp_path)
    assert "not in this report" not in report._final_block(tmp_path, {})

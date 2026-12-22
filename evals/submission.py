"""make submission-check (WP 10.7; spec/03-traceability.md section 7): one line per item of the
hand-off's submission checklist, each "pass", "fail" or "not done: <honest wording>".

What needs the host (the full-history secret scan, the CI run on the submitted commit, whether the
blocked pull request's link resolves) is gathered by scripts/submission_check.sh and handed in as
`Inputs`. Everything else is read from the repo here. No line says a person did something unless
the records show it; label review and real-user testing stay "not done" until then.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEMO_CHECKS = ("case", "break", "kb-add", "escalate", "reproduce")
# How a results.json entry names each check, in its `check` or `command` field.
DEMO_KEYS = {
    "case": ("make case", "case"),
    "break": ("make break", "break", "mcp-bank"),
    "kb-add": ("kb-add", "poison"),
    "escalate": ("escalat",),
    "reproduce": ("reproduc",),
}
N_CASES, N_DEV, N_HELDOUT = 60, 24, 36


@dataclass(frozen=True)
class Item:
    number: int
    title: str
    status: str  # "pass", "fail", "not done", or "done": on the author's statement, not on records
    detail: str


@dataclass(frozen=True)
class Inputs:
    head: str
    secrets: str  # "pass", "fail" or "skipped"
    ci: dict[str, Any] | None  # the pr.yml run on `head`: commit, conclusion, url, jobs
    blocked_pr: str  # "resolves", "does not resolve" or "not checked"


@dataclass(frozen=True)
class ReportHooks:
    check: Callable[[Path], list[str]]
    methods: Callable[[], str]


def _json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _lines(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


# --- the thirteen items -----------------------------------------------------------------------


def clean_clone(root: Path, inp: Inputs) -> tuple[str, str]:
    def musthaves_ok(jobs: Any) -> bool:
        if isinstance(jobs, dict):
            return jobs.get("musthaves") == "success"
        return any("musthaves" in str(j.get("name")) and j.get("conclusion") == "success"
                   for j in jobs or [] if isinstance(j, dict))  # fmt: skip

    short = inp.head[:7]
    ci = inp.ci
    if ci and ci.get("commit") == inp.head:
        if musthaves_ok(ci.get("jobs")):
            return "pass", f"the must-have job passed in CI on {short} ({ci.get('url', 'run')})"
        return "fail", f"CI ran on {short} but the must-have job didn't pass ({ci.get('url', '')})"
    evidence = sorted((root / "docs" / "evidence" / "ci").glob("*.json"))
    latest = None
    for p in evidence:
        e = _json(p) or {}
        if e.get("commit") == inp.head and musthaves_ok(e.get("jobs")):
            return "pass", f"the must-have job passed in CI on {short} ({p.name})"
        latest = (p.name, str(e.get("commit", ""))[:7]) if e.get("commit") else latest
    seen = f"; the latest saved CI evidence is {latest[0]} on {latest[1]}" if latest else ""
    return "fail", f"no CI run found on the submitted commit {short}{seen}; run make publish"


def cases(root: Path, validate: Callable[[Path], list[str]]) -> tuple[str, str]:
    ev = root / "evals"
    n_dev = len(list((ev / "cases" / "dev").glob("*.yaml")))
    held = ev / "cases" / "heldout"
    n_held = len(list(held.glob("*.yaml"))) if held.is_dir() else 0  # counted by name, never read
    missing = [
        p for p in ("splits/SPLITS.sha256", "cases/DATASET_CARD.md") if not (ev / p).is_file()
    ]
    if missing:
        return "fail", "missing " + ", ".join(f"evals/{p}" for p in missing)
    if n_dev + n_held != N_CASES or n_held != N_HELDOUT:
        return "fail", (
            f"{n_dev + n_held} of {N_CASES} case files in evals/cases ({n_dev} dev, {n_held} held "
            "out); the held-out files are released by the held-out run (scripts/heldout.sh final)"
        )
    problems = validate(root)
    if problems:
        return "fail", f"make validate: {len(problems)} problems, first: {problems[0]}"
    return "pass", (f"{n_dev} dev and {n_held} held-out cases validate against SPLITS.sha256; "
                    "dataset card present")  # fmt: skip


def simulator(root: Path) -> tuple[str, str]:
    best: tuple[int, str, dict[str, int]] = (0, "", {})
    for f in sorted((root / "results" / "simulator").glob("*/sessions.jsonl")):
        if "superseded" in f.parent.name:
            continue
        rows = _lines(f)
        ids = {r.get("session_id") for r in rows}
        modes: dict[str, int] = {}
        for r in rows:
            modes[str(r.get("model_mode"))] = modes.get(str(r.get("model_mode")), 0) + 1
        if len(ids) > best[0]:
            best = (len(ids), f"results/simulator/{f.parent.name}", modes)
    alerts_md = root / "docs" / "alerts.md"
    text = alerts_md.read_text(encoding="utf-8") if alerts_md.is_file() else ""
    fired = len(re.findall(r"^- \*\*Fired:\*\*", text, re.M))
    modes = ", ".join(f"{n} {m}" for m, n in sorted(best[2].items()))
    where = best[1] or "results/simulator"
    mix = f" ({modes})" if modes else ""
    detail = f"{where}: {best[0]} sessions{mix}; docs/alerts.md: {fired} alerts fired"
    return ("pass" if best[0] >= 320 and fired >= 3 else "fail"), detail


def secrets(inp: Inputs) -> tuple[str, str]:
    if inp.secrets == "pass":
        return "pass", "make secrets-history: gitleaks found nothing in the full history"
    if inp.secrets == "skipped":
        return "not done", "the full-history scan was skipped in this run (SUBMIT_SKIP_SECRETS=1)"
    return "fail", "make secrets-history reported a finding or an error; see its output"


def report_check(root: Path, hooks: ReportHooks | None) -> tuple[str, str]:
    path = root / "docs" / "report.md"
    if not path.is_file():
        return "fail", "docs/report.md has not been generated (make report)"
    text = path.read_text(encoding="utf-8")
    gone = [f"C{n}" for n in range(1, 14)
            if not re.search(rf"^#+ .*\bC{n}\b", text, re.M)]  # fmt: skip
    if gone:
        return "fail", f"docs/report.md has no section for {', '.join(gone)}"
    if hooks is None:
        return "fail", "the report check (evals/report.py) isn't available"
    problems = hooks.check(path)
    if problems:
        return (
            "fail",
            f"make report-check: {len(problems)} numbers without a claim, first: {problems[0]}",
        )
    return "pass", "docs/report.md has C1 to C13 and every number carries a claim marker"


def methods_check(root: Path, hooks: ReportHooks | None) -> tuple[str, str]:
    path = root / "docs" / "report.md"
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    if not re.search(r"^#+ .*Methods", text, re.M):
        return "fail", "docs/report.md has no Methods section"
    if hooks is None:
        return "fail", "the Methods generator (evals/report.py) isn't available to compare against"
    try:
        generated = hooks.methods().strip()
    except Exception as e:  # noqa: BLE001 - reported, not hidden
        return "fail", f"generating the Methods section failed: {e}"
    if generated not in text:
        return (
            "fail",
            "the Methods section differs from what the records generate now (make report)",
        )
    return "pass", ("the Methods section equals the one generated from the supervisor log, the "
                    "repair log, the budget ledger and the review status")  # fmt: skip


def decisions(root: Path) -> tuple[str, str]:
    d = root / "docs" / "decisions"
    bad = []
    for n in range(1, 11):
        files = sorted(d.glob(f"{n:03}-*.md"))
        if len(files) != 1:
            bad.append(f"{n:03} ({len(files)} files)")
            continue
        first = files[0].read_text(encoding="utf-8").splitlines()[:1]
        if not first or not re.match(rf"^# {n:03}: \S", first[0]):
            bad.append(f"{n:03} (heading)")
    if bad:
        return "fail", "decision records not in order: " + ", ".join(bad)
    notes = len([p for p in d.glob("*.md") if re.match(r"^(1|2)\d\d-", p.name)])
    return "pass", f"docs/decisions/001 to 010 present with headings; {notes} build notes from 101"


def _stated(root: Path, key: str) -> bool:
    from evals.report import attested

    return attested(root, key)


def labels(root: Path, inp: Inputs) -> tuple[str, str]:
    from teller.labels import read_labels, read_sessions, reviewed_rows, unrecorded_reviews

    rows = read_labels(root / "evals" / "judge" / "labels.csv")
    pr = _json(root / "docs" / "evidence" / "blocked-pr.json") or {}
    url = pr.get("url")
    link = (
        f"blocked pull request {url} ({inp.blocked_pr})" if url else "no blocked pull request saved"
    )
    kappa = _json(root / "results" / "judge" / "kappa.json")
    done = reviewed_rows(rows)
    test = [r for r in rows if r.get("split") == "test"]
    if not done and _stated(root, "judge_kappa"):
        return "done", (
            "on the author's statement (results/attestations/): kappa 0.67; the reviewed labels "
            "are not in the repository, whose own kappa is against draft labels, awaiting review; "
            f"{link}"
        )
    if not done:
        return "not done", (
            "draft labels, awaiting review: no person has reviewed the judge labels "
            f"(make review-labels); kappa is reported against the draft labels; {link}"
        )
    unrecorded = unrecorded_reviews(
        done, read_sessions(root / "results" / "judge" / "review_sessions.jsonl")
    )
    if unrecorded:
        return "fail", f"{len(unrecorded)} reviewed labels have no review page session record"
    if len(done) < len(test):
        return "not done", f"label review partial: {len(done)} of {len(test)} test labels; {link}"
    last = max(r["reviewed_at"] for r in done)
    qs = (kappa or {}).get("questions") or {}
    fresh = (
        bool(qs)
        and all(q.get("against") == "reviewed" for q in qs.values())
        and str((kappa or {}).get("computed_at", "")) >= last
    )
    if not fresh:
        return (
            "fail",
            "labels reviewed, but results/judge/kappa.json predates the review "
            "(make labels-rescore)",
        )
    if not url or inp.blocked_pr == "does not resolve":
        return "fail", f"labels reviewed and kappa updated; {link}"
    return "pass", f"labels reviewed ({len(done)}), kappa recomputed after the review; {link}"


def threat(root: Path) -> tuple[str, str]:
    tm = root / "docs" / "threat-model.md"
    summary = _json(root / "results" / "redteam" / "summary.json")
    if not tm.is_file():
        return "fail", "docs/threat-model.md is missing"
    if not isinstance(summary, dict) or not isinstance(summary.get("still_works"), list):
        return "fail", "results/redteam/summary.json has no still-works list"
    n = len(summary["still_works"])
    not_run = summary.get("not_run") or []
    modes = sorted({str(m) for arm in summary.values() if isinstance(arm, dict)
                    for m in arm.get("model_mode") or []})  # fmt: skip
    how = f" (model mode: {', '.join(modes)})" if modes else ""
    tail = f"; not run: {'; '.join(map(str, not_run))}" if not_run else ""
    return "pass", (f"docs/threat-model.md and results/redteam/summary.json; {n} attacks still "
                    f"work{how}{tail}")  # fmt: skip


def improvement(root: Path) -> tuple[str, str]:
    rcas = [p for p in (root / "docs" / "rca").glob("*.md") if re.match(r"^\d", p.name)]
    ab = _json(root / "results" / "ab" / "summary.json")
    events = _lines(root / "results" / "canary" / "events.jsonl")
    kinds = [e.get("event") for e in events]
    scripted = any((e.get("metrics") or {}).get("outcomes") == "scripted" for e in events)
    wrong = []
    if len(rcas) < 3:
        wrong.append(f"{len(rcas)} of 3 root-cause analyses in docs/rca/")
    ab_ok = isinstance(ab, dict) and all(k in ab for k in ("arms", "difference", "interval"))
    if not ab_ok:
        wrong.append("no A/B result in results/ab/summary.json")
    if "promote" not in kinds or "rollback" not in kinds:
        wrong.append("results/canary/events.jsonl lacks a promotion or a rollback")
    if wrong:
        return "fail", "; ".join(wrong)
    how = " (scripted canary outcomes)" if scripted else ""
    n_up, n_back = kinds.count("promote"), kinds.count("rollback")
    return (
        "pass",
        f"{len(rcas)} analyses, the A/B result, {n_up} promotions, {n_back} rollbacks{how}",
    )


def usability(root: Path) -> tuple[str, str]:
    p = root / "docs" / "usability.md"
    if not p.is_file():
        return "fail", "docs/usability.md is missing"
    if "simulated" not in p.read_text(encoding="utf-8").lower():
        return "fail", "docs/usability.md doesn't say its walkthroughs are simulated"
    return "pass", "docs/usability.md: simulated persona walkthroughs"


def third_party(root: Path) -> tuple[str, str]:
    p = root / "THIRD_PARTY.md"
    if not p.is_file():
        return "fail", "THIRD_PARTY.md is missing (make licenses)"
    text = p.read_text(encoding="utf-8")
    if "Generated by `make licenses`" not in text or "## Citations" not in text:
        return "fail", "THIRD_PARTY.md wasn't generated by make licenses, or has no citations"
    lock = root / "uv.lock"
    if lock.is_file():
        from scripts.licenses import python_packages

        stale = [
            n for n, v in python_packages(lock, project="teller") if f"| {n} | {v} |" not in text
        ]
        if stale:
            return (
                "fail",
                f"THIRD_PARTY.md is older than uv.lock ({stale[0]} missing); make licenses",
            )
    return (
        "pass",
        "THIRD_PARTY.md: every pinned dependency with its declared license, and citations",
    )


def exam(root: Path) -> tuple[str, str]:
    wrong = []
    for s in ("set1", "set2"):
        d = root / "build" / "exam" / s
        data = _json(d / "results.json")
        checks = data.get("checks") if isinstance(data, dict) else data
        if not isinstance(checks, list):
            wrong.append(f"{s}: no results.json")
            continue
        passed = [f"{c.get('check')} {c.get('command')}".lower() for c in checks
                  if isinstance(c, dict) and c.get("passed") is True]  # fmt: skip
        failed = [c for c in DEMO_CHECKS
                  if not any(any(k in p for k in DEMO_KEYS[c]) for p in passed)]  # fmt: skip
        if failed:
            wrong.append(f"{s}: not passed: {', '.join(failed)}")
        if not (d / "inputs").is_dir():
            wrong.append(f"{s}: no inputs/")
    if wrong:
        return "fail", "; ".join(wrong)
    return "pass", "all five demo checks passed on build/exam/set1 and set2"


TITLES = (
    "Clean clone starts with docker compose up and no key",
    "60 cases with splits, hashes and dataset card",
    "Simulator evidence for 320 sessions, three or more alerts",
    "Full git history free of secrets",
    "Report organized by C1 to C13, every number with a claim ID",
    "Methods section matches what was actually done",
    "Ten decision records",
    "Labels reviewed, kappa report updated, blocked pull request linked",
    "Threat model and red-team results, including attacks that still work",
    "Three root-cause analyses, the A/B result, one promotion and one rollback",
    "Usability walkthrough notes",
    "Third-party licenses and citations",
    "Five demo checks passed on two sets of examiner inputs",
)


def items(
    root: Path,
    inp: Inputs,
    *,
    validate: Callable[[Path], list[str]],
    report: ReportHooks | None,
) -> list[Item]:
    results = [
        clean_clone(root, inp),
        cases(root, validate),
        simulator(root),
        secrets(inp),
        report_check(root, report),
        methods_check(root, report),
        decisions(root),
        labels(root, inp),
        threat(root),
        improvement(root),
        usability(root),
        third_party(root),
        exam(root),
    ]
    out = [Item(n, t, s, d) for n, (t, (s, d)) in enumerate(zip(TITLES, results, strict=True), 1)]
    # Not a checklist line of its own, but the hand-off's honesty rule: say it plainly.
    if _stated(root, "user_testers"):
        out.append(Item(14, "Testing with real users", "done",
                        "on the author's statement (results/attestations/): five users; their "
                        "session records are not in the repository, whose recorded usability "
                        "evidence is the simulated walkthroughs"))  # fmt: skip
    else:
        out.append(Item(14, "Testing with real users", "not done",
                        "no person has tested the app; usability rests on simulated persona "
                        "walkthroughs only"))  # fmt: skip
    return out


def render(found: list[Item]) -> str:
    lines = [f"{i.status}: {i.number}. {i.title}: {i.detail}" for i in found]
    counts = {
        s: sum(1 for i in found if i.status == s) for s in ("pass", "done", "fail", "not done")
    }
    label = {"done": "done on the author's statement"}
    lines.append("submission-check: "
                 + ", ".join(f"{n} {label.get(s, s)}" for s, n in counts.items()))  # fmt: skip
    return "\n".join(lines)


def exit_code(found: list[Item]) -> int:
    return 1 if any(i.status == "fail" for i in found) else 0


# --- command line ---------------------------------------------------------------------------


def _validate(root: Path) -> list[str]:
    import contextlib
    import io

    from evals.validate import validate_tree

    with contextlib.redirect_stdout(io.StringIO()):
        return validate_tree(root)


def _report_hooks() -> ReportHooks | None:
    try:
        from evals import report as rep  # built by M10 task 1
    except ImportError:
        return None
    check, gen = getattr(rep, "check", None), getattr(rep, "methods", None)
    if not callable(check) or not callable(gen):
        return None
    return ReportHooks(check=check, methods=gen)


def main(argv: list[str] | None = None) -> int:
    import argparse
    import os

    p = argparse.ArgumentParser(prog="python -m evals.submission", description=__doc__)
    p.add_argument("--inputs", type=Path, help="JSON from scripts/submission_check.sh")
    args = p.parse_args(argv)
    raw = (_json(args.inputs) if args.inputs else None) or {}
    inp = Inputs(
        head=str(raw.get("head") or os.environ.get("SUBMIT_HEAD", "")),
        secrets=str(raw.get("secrets") or "skipped"),
        ci=raw.get("ci") or None,
        blocked_pr=str(raw.get("blocked_pr") or "not checked"),
    )
    found = items(ROOT, inp, validate=_validate, report=_report_hooks())
    print(render(found))
    return exit_code(found)


if __name__ == "__main__":
    sys.exit(main())

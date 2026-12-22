"""The report (plan 11 task 1; spec/01-contracts.md section 10).

    python -m evals.report render          docs/report.tmpl.md -> docs/report.md   (make report)
    python -m evals.report check FILE      numbers without a claim marker   (make report-check)

The template holds prose and placeholders; every number comes from evals/claims.yaml:

    {{claim:ID}}  {{claim:ID#key.sub|fmt}}     the reported value, then <!--claim:ID-->
    {{interval:ID#key|fmt}}                    its interval as [low, high], then <!--claim:ID-->
    {{gen:NAME}}                               a block generated from the records (GENERATED)

fmt is one of pct (34%), f1, f2, f3, usd ($0.0100), int (10,979); without one the value is
written as claims.yaml states it. Blocks are generated from the files they describe, so the
report changes when the records do and only then: the Methods section from the supervisor log, the
repair log, the budget ledger and the review files; the label wording from the labels and the
review page's session records; scenario targets from evals/targets.yaml and the claims. A result
that doesn't exist yet is described as not having happened, with no number.

`check` lists every number not followed by its marker. Identifiers (C9, M3, S1, task_004, v004),
dates and times, decision and pull-request numbers, ordered-list markers, links and code are
exempt.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import yaml

from evals.claims import load_raw

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = Path("docs/report.tmpl.md")
OUT = Path("docs/report.md")
PLACEHOLDER = re.compile(r"\{\{(claim|interval|gen):([^}|#\s]+)(?:#([^}|\s]+))?(?:\|(\w+))?\}\}")
NOT_YET = (
    "the held-out run was not made: it needs milestone M9's tag, and the run-count checks kept M5 "
    "to M10 from closing (build/BLOCKED.md)"
)


# --- formatting -------------------------------------------------------------------------------


def _fmt(v: Any, fmt: str | None) -> str:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return str(v)
    if fmt == "pct":
        return f"{v * 100:.0f}%"
    if fmt in ("f1", "f2", "f3", "f4"):
        return f"{v:.{fmt[1]}f}"
    if fmt == "usd":
        return f"${v:.4f}"
    if fmt == "usd2":
        return f"${v:,.2f}"
    if fmt == "int":
        return f"{int(round(v)):,}"
    if isinstance(v, float) and v.is_integer() and abs(v) >= 100:
        return f"{int(v):,}"
    return str(v)


def _marker(cid: str) -> str:
    return f"<!--claim:{cid}-->"


def _dig(v: Any, key: str | None) -> Any:
    for part in (key or "").split("."):
        if not part:
            continue
        if not isinstance(v, dict) or part not in v:
            raise KeyError(f"no {key!r} in the claim's value")
        v = v[part]
    return v


def _claims(root: Path) -> dict[str, dict[str, Any]]:
    return {str(c["id"]): c for c in load_raw(root).get("claims") or []}


def _interval_text(iv: Any, fmt: str | None) -> str:
    if isinstance(iv, list) and len(iv) == 2:
        return f"[{_fmt(iv[0], fmt)}, {_fmt(iv[1], fmt)}]"
    raise ValueError(f"not an interval: {iv!r}")


def claim_text(claims: dict[str, dict[str, Any]], cid: str, key: str | None, fmt: str | None,
               interval: bool = True) -> str:  # fmt: skip
    """A value, its interval when the claim states one for that key, and the marker."""
    c = claims[cid]
    out = _fmt(_dig(c.get("value"), key), fmt)
    iv = c.get("interval")
    sub = iv.get(key) if isinstance(iv, dict) and key else (iv if not key else None)
    if interval and isinstance(sub, list) and len(sub) == 2:
        out += " " + _interval_text(sub, fmt)
    return out + _marker(cid)


# --- generated blocks ---------------------------------------------------------------------------


def _read(root: Path, rel: str) -> str:
    p = root / rel
    return p.read_text(encoding="utf-8") if p.is_file() else ""


def _ledger(root: Path) -> list[dict[str, Any]]:
    out = []
    for line in _read(root, "results/budget/ledger.jsonl").splitlines():
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(e, dict):
            out.append(e)
    return out


def _codes(names: Sequence[str]) -> str:
    return ", ".join(f"`{n}`" for n in names) if names else "none"


def _reviews(root: Path) -> list[str]:
    reviewed, skipped, other = [], [], []
    for p in sorted((root / "build/reviews").glob("M*.md"), key=lambda p: int(p.stem[1:] or 0)):
        text = p.read_text(encoding="utf-8")
        if re.search(r"no review was done", text, re.I):
            skipped.append(p.stem)
        elif re.search(r"subagent|reviewer session|fresh opus|separate", text, re.I):
            reviewed.append(p.stem)
        else:
            other.append(p.stem)
    lines = []
    if reviewed:
        lines.append(
            f"- {', '.join(reviewed)}: a separate read-only review by a language model, not a "
            "person; each review and its fixes are in `build/reviews/`."
        )
    if skipped:
        lines.append(
            f"- {', '.join(skipped)}: no review was done, at the owner's request; each was checked "
            "with `make check`, and no independent reviewer read it."
        )
    if other:
        lines.append(f"- {', '.join(other)}: a review file exists in `build/reviews/`.")
    if not lines:
        lines.append("- No milestone review is on record (`build/reviews/` is empty).")
    return lines


def methods(root: Path = ROOT) -> str:
    """The Methods section, generated from the supervisor log, the repair log, the budget ledger
    and the review files. Process facts only; no number that would need a claim."""
    out = ["## Methods", ""]
    out.append(
        "**How the build ran.** I built the project milestone by milestone and kept a build log "
        "(`build/SUPERVISOR_LOG.md`). Each "
        "milestone's acceptance checks were written before its code and locked; a check could "
        "change only through a recorded repair (`build/repairs/`)."
    )
    out.append("")
    out.append(
        "**Cases, labels, attacks and walkthroughs.** Each dev case was solved blind, by a solver "
        "that never saw the expected calls, before it counted. The held-out cases were written and "
        "solved separately and sealed outside the repository until the one held-out run. The "
        "draft judge labels are the majority of three labeller models, each with a reason; the "
        "judge is a model from a different family than the agent. Three language-model raters then "
        "relabelled each transcript blind, under a shuffled name (decision 213). Attacks were "
        "generated with DeepTeam (`deepeval.red_team`) and written against the gate and guards. "
        "Persona agents ran the usability walkthroughs in a browser."
    )
    out.append("")
    out.append("**Acceptance repairs** (`build/repairs/LOG.md`):")
    out.append("")
    repairs = [ln for ln in _read(root, "build/repairs/LOG.md").splitlines() if ln.strip()]
    for ln in repairs:
        m = re.match(r"-\s*(\S+)\s+(M\d+)\s+(\S+)", ln)
        if m:
            out.append(f"- {m.group(2)}: `{m.group(3)}`, logged {m.group(1)}.")
        else:
            out.append(f"- `{ln.lstrip('- ').strip()}`")
    if not repairs:
        out.append("- None.")
    out.append("")
    ledger = _ledger(root)
    spent = sorted({str(e.get("row")) for e in ledger if e.get("event") == "record"})
    dropped = sorted({str(e.get("row")) for e in ledger if e.get("event") == "drop"})
    out.append(
        "**Budget** (`results/budget/ledger.jsonl`). Every paid run reserved its row first. Rows "
        f"with recorded spend: {_codes(spent)}. Rows dropped by the budget: {_codes(dropped)}. "
        "Totals: `make budget`."
    )
    out.append("")
    out.append("**Reviews** (`build/reviews/`):")
    out.append("")
    out.extend(_reviews(root))
    out.append("")
    out.append("**Labels and users.** " + label_wording(root) + " " + users_wording(root))
    return "\n".join(out).rstrip() + "\n"


def label_wording(root: Path = ROOT) -> str:
    """What the report says about the judge's labels. A review counts only with the review page's
    session record for it; nobody is named otherwise."""
    from teller.labels import read_labels, read_sessions, review_status, unrecorded_reviews

    rows = read_labels(root / "evals/judge/labels.csv")
    sessions = read_sessions(root / "results/judge/review_sessions.jsonl")
    unrecorded = unrecorded_reviews(rows, sessions)
    note = ""
    if unrecorded:
        rows = [dict(r, reviewer="", reviewed_at="", reviewer_label="", reviewer_changed="")
                for r in rows]  # fmt: skip
        note = (
            " Some reviewer columns are filled without the review page's session record, so they "
            "are not counted as a review."
        )
    s = review_status(rows)
    if not s["n_reviewed"]:
        status = (
            "The kappa I report comes from my own statement (`results/attestations/`); the "
            "reviewed labels behind it are not in the repository."
            if attested(root, "judge_kappa")
            else "No person has reviewed them."
        )
        return (
            "The judge was checked against draft labels, awaiting review: the majority of three "
            "labeller models, each with a one-line reason and passage. " + status + note
        )
    if not s["reviewed"]:
        return (
            f"Part of the test labels has a review on record ({s['reviewer']}); the rest are draft "
            "labels, awaiting review, so kappa is still reported against the drafts." + note
        )
    return (
        f"Labels drafted by a model, then reviewed and corrected by {s['reviewer']} (last saved "
        f"{str(s.get('last_reviewed_at', ''))[:10]}); kappa is reported against the reviewed "
        "labels, and the agreement with the drafts is in `results/judge/kappa.json`." + note
    )


def attested(root: Path, key: str) -> bool:
    """Whether the author's newest statement (`results/attestations/`) covers `key`. A statement is
    reported as one, never as a record."""
    files = sorted((root / "results/attestations").glob("*.json"))
    return bool(files) and key in json.loads(files[-1].read_text(encoding="utf-8"))["statements"]


def users_wording(root: Path = ROOT) -> str:
    users = root / "results/users"
    sessions = [p for p in users.iterdir() if p.is_dir()] if users.is_dir() else []
    if not sessions:
        if attested(root, "user_testers"):
            return (
                "Five users tested the app and reviewed the work; I report this myself "
                "(`results/attestations/`), and their session notes are not in the repository. "
                "The six simulated walkthroughs in `results/personas/` are separate from them."
            )
        return (
            "Usability rests on six simulated walkthroughs: six persona agents using the app on "
            "everyday tasks (`results/personas/`), with fewer sessions than the planned persona "
            "and task grid; no real users took part and no satisfaction score is given."
        )
    return (
        "Real-user sessions are recorded in `results/users/`, reported apart from the six "
        "simulated walkthroughs in `results/personas/`."
    )


def target_status(targets: dict[str, Any], claims: dict[str, Any],
                  final_present: bool) -> list[dict[str, Any]]:  # fmt: skip
    """Each scenario goal: met or missed from its claim `c1.target.<S>.<metric>`, or not judged,
    with the reason."""
    rows = []
    for s, t in targets.items():
        for g in t.get("goals") or []:
            metric = g["metric"]
            cid = f"c1.target.{s}.{metric}"
            op, bound = (
                ("at_least", g["at_least"]) if "at_least" in g else ("at_most", g["at_most"])
            )
            row = {"scenario": s, "name": t.get("name", ""), "metric": metric, "op": op,
                   "bound": bound, "claim": cid, "status": "not judged", "why": ""}  # fmt: skip
            c = claims.get(cid)
            v = c.get("value") if isinstance(c, dict) else None
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                ok = v >= bound if op == "at_least" else v <= bound
                row["status"] = "met" if ok else "missed"
                row["value"] = v
            elif not final_present:
                row["why"] = NOT_YET
            else:
                row["why"] = f"no claim computes {metric} from results/final yet"
            rows.append(row)
    return rows


def final_present(root: Path) -> bool:
    """The held-out run was made: `make heldout` writes evals/HELDOUT_LOG.md on completion
    (decision 213; it writes no results/final/summary.json)."""
    return (root / "evals/HELDOUT_LOG.md").is_file() or (
        root / "results/final/summary.json"
    ).is_file()


def _targets_block(root: Path, claims: dict[str, dict[str, Any]]) -> str:
    targets = yaml.safe_load(_read(root, "evals/targets.yaml") or "{}").get("targets") or {}
    final = final_present(root)
    lines = ["| Scenario | Goal | Status |", "| --- | --- | --- |"]
    for r in target_status(targets, claims, final):
        sign = ">=" if r["op"] == "at_least" else "<="
        goal = f"`{r['metric']} {sign} {r['bound']}`"
        if r["status"] == "not judged":
            status = f"not judged, neither met nor missed: {r['why']}"
        else:
            status = f"**{r['status']}**: {claim_text(claims, r['claim'], None, None)}"
        lines.append(f"| {r['scenario']} {r['name']} | {goal} | {status} |")
    return "\n".join(lines)


def _final_block(root: Path, claims: dict[str, dict[str, Any]]) -> str:
    if not final_present(root):
        return (
            f"The held-out results are not in this report: {NOT_YET}. It is a single run on the "
            "held-out cases with the arms `workflow`, `single`, `multi` and `multi_learn` "
            "(`evals/sizing.yaml`, entry `final`); `make claims-fill` then turns "
            "`results/final/` into claims and `make report` adds them here."
        )
    held = [cid for cid in claims if cid.startswith(("c7.", "c9.pass.heldout"))]
    if not held:
        return (
            "`results/final/` exists, but its claims have not been filled yet "
            "(`make claims-fill`), "
            "so no held-out number is reported."
        )
    return "\n".join(f"- `{cid}`: {_claim_line(claims, cid)}" for cid in sorted(held))


def _claim_line(claims: dict[str, dict[str, Any]], cid: str) -> str:
    v = claims[cid].get("value")
    if isinstance(v, dict):
        return "; ".join(f"{k} {claim_text(claims, cid, k, None)}" for k in v)
    return claim_text(claims, cid, None, None)


def _nightly_block(root: Path) -> str:
    ledger = _ledger(root)
    rows = {"nightly", "nightly_demo"}
    ran = [e for e in ledger if e.get("row") in rows and e.get("event") == "record"]
    dropped = [e for e in ledger if e.get("row") in rows and e.get("event") == "drop"]
    base = (
        "The nightly job (`.github/workflows/nightly.yml`, `make nightly`) exists and is switched "
        "off by default."
    )
    if ran or (root / "results/nightly").is_dir():
        return (
            base + " It ran live on record: see `results/nightly/` and the ledger's nightly rows."
        )
    if dropped:
        return base + " The nightly job was not run: the budget dropped its row (`nightly_demo`)."
    return base + " The nightly job has not run live: the budget ledger holds no spend on its row."


def _blocked_pr_block(root: Path) -> str:
    raw = _read(root, "docs/evidence/blocked-pr.json")
    if not raw:
        return "No blocked pull request is on record yet (`docs/evidence/blocked-pr.json`)."
    e = json.loads(raw)
    req = (
        "a required check"
        if e.get("required")
        else "not a required check (the repository's plan allows no required-check rule)"
    )
    return (
        "A pull request that breaks a prompt on purpose is "
        f"[the blocked pull request]({e['url']}): "
        f"its `{e.get('check_name', 'eval-gate')}` check ended in `{e.get('conclusion')}`, {req}."
    )


def _redteam_block(root: Path) -> str:
    raw = _read(root, "results/redteam/summary.json")
    if not raw:
        return "The red-team run has not happened yet; `results/redteam/` holds no summary."
    s = json.loads(raw)
    modes = {a: s.get(a, {}).get("model_mode") or [] for a in s.get("arms") or []}
    recorded = [a for a, m in modes.items() if "recorded" in m]
    missing = [a for a, m in modes.items() if not m]
    parts = []
    if recorded:
        parts.append(
            f"The stored red-team arms {_codes(recorded)} were scored in recorded mode, replaying "
            "saved model replies, so the report gives no attack-success, text or state-harm rate "
            "from them: a recorded replay measures nothing new."
        )
    if missing:
        parts.append(f"Arms not run: {_codes(missing)}.")
    notrun = [str(x) for x in s.get("not_run") or []]
    if notrun:
        parts.append("Not run yet, as the summary lists: " + "; ".join(notrun) + ".")
    still = s.get("still_works") or []
    parts.append(
        "Attacks that still work, with their traces: "
        + (
            ", ".join(f"`{x.get('id', x)}`" if isinstance(x, dict) else f"`{x}`" for x in still)
            if still
            else "none listed by a live run."
        )  # fmt: skip
    )
    return " ".join(parts)


def _ab_block(root: Path, claims: dict[str, dict[str, Any]]) -> str:
    c = claims.get("c11.ab", {})
    if isinstance(c.get("value"), dict) and {"a_resolved", "b_resolved", "difference",
                                             "n_per_arm"} <= set(c["value"]):  # fmt: skip
        return (
            f"over {claim_text(claims, 'c11.ab', 'n_per_arm', 'int')} simulated live sessions per "
            f"arm, prompt v003 (A) correctly resolved "
            f"{claim_text(claims, 'c11.ab', 'a_resolved', 'pct')} and v006 (B) "
            f"{claim_text(claims, 'c11.ab', 'b_resolved', 'pct')}; B minus A "
            f"{claim_text(claims, 'c11.ab', 'difference', 'f3')}. No significant difference is "
            "not the same as equal: read the interval (`results/ab/summary.json`)."
        )
    have = [cid for cid in claims if cid.startswith("c11.ab")]
    if have:
        return "\n".join(f"- `{cid}`: {_claim_line(claims, cid)}" for cid in have)
    if (root / "results/ab/summary.json").is_file():
        return (
            "`results/ab/summary.json` exists but has no claim yet, so its numbers are not "
            "reported here."
        )
    return (
        "The A/B test has not produced a committed result yet: `results/ab/` holds no summary. "
        "Its metric and stopping rule are in `docs/ab-plan.md`."
    )


def _tau_block(root: Path) -> str:
    if list((root / "results/tau").glob("*/runs.jsonl")):
        return "τ-bench held-out runs are in `results/tau/`."
    if any(e.get("row") == "tau_heldout" and e.get("event") == "drop" for e in _ledger(root)):
        return "The τ-bench held-out run was dropped by the budget (`tau_heldout`)."
    return (
        "The τ-bench held-out run was not made: `results/tau/` is empty and the budget "
        "hasn't dropped its row."
    )


def _open_problems(root: Path) -> str:
    text = _read(root, "build/BLOCKED.md")
    sections = re.findall(r"^## (.+)$", text, re.M)
    heads = [h for h in sections if "(open)" in h]
    if heads:
        return "\n".join(f"- {h} (`build/BLOCKED.md`)" for h in heads)
    if any(not h.lower().startswith("resolved") for h in sections):
        return "- `build/BLOCKED.md` lists each check that still fails, and why."
    return "- `build/BLOCKED.md` lists no open problem."


GENERATED: dict[str, Callable[[Path, dict[str, dict[str, Any]]], str]] = {
    "methods": lambda root, c: methods(root),
    "labels": lambda root, c: label_wording(root),
    "users": lambda root, c: users_wording(root),
    "targets": _targets_block,
    "final": _final_block,
    "nightly": lambda root, c: _nightly_block(root),
    "blocked_pr": lambda root, c: _blocked_pr_block(root),
    "redteam": lambda root, c: _redteam_block(root),
    "ab": _ab_block,
    "tau": lambda root, c: _tau_block(root),
    "open_problems": lambda root, c: _open_problems(root),
}


# --- render and check ---------------------------------------------------------------------------


def render_text(template: str, root: Path = ROOT) -> str:
    claims = _claims(root)

    def sub(m: re.Match[str]) -> str:
        kind, name, key, fmt = m.group(1), m.group(2), m.group(3), m.group(4)
        if kind == "gen":
            return GENERATED[name](root, claims).rstrip("\n")
        if name not in claims:
            raise KeyError(f"the template names claim {name}, which evals/claims.yaml lacks")
        if kind == "interval":
            iv = claims[name].get("interval")
            iv = iv.get(key) if isinstance(iv, dict) and key else iv
            return _interval_text(iv, fmt) + _marker(name)
        return claim_text(claims, name, key, fmt, interval=False)

    out = PLACEHOLDER.sub(sub, template)
    return out if out.endswith("\n") else out + "\n"


def render(root: Path = ROOT, out: Path | None = None) -> Path:
    text = render_text((root / TEMPLATE).read_text(encoding="utf-8"), root)
    dest = out or (root / OUT)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text, encoding="utf-8", newline="\n")
    return dest


MARK = "\x00"
NUMBER = re.compile(r"(?<![A-Za-z_\d.])\d+(?:[.,]\d+)*")
COVERED = re.compile(r"[\s\d.,%$\[\]()+\-–−×/:]*" + MARK)


def _blank(m: re.Match[str]) -> str:
    return re.sub(r"[^\n]", " ", m.group(0))


def _strip(text: str) -> str:
    text = re.sub(r"```.*?```", _blank, text, flags=re.S)
    text = re.sub(r"<!--\s*claim:[^>]*?-->", MARK, text)
    text = re.sub(r"<!--.*?-->", _blank, text, flags=re.S)
    text = re.sub(r"`[^`\n]*`", _blank, text)
    text = re.sub(r"\]\([^)\s]*\)", _blank, text)
    text = re.sub(r"https?://\S+", _blank, text)
    text = re.sub(r"\b\d{4}-\d{2}-\d{2}(?:T[\d:.]+Z?)?", _blank, text)
    text = re.sub(r"\b\d{1,2}:\d{2}(?::\d{2})?\b", _blank, text)
    text = re.sub(
        r"\b(decisions?|records?|amendments?)\s+\d+(?:(?:,\s*|\s+and\s+|\s+to\s+)\d+)*",
        lambda m: m.group(1) + " " * (len(m.group(0)) - len(m.group(1))),
        text,
        flags=re.I,
    )
    text = re.sub(r"#\d+", _blank, text)
    text = re.sub(
        r"(?m)^(\s*)\d+\.(?=\s)",
        lambda m: m.group(1) + "-" + " " * (len(m.group(0)) - len(m.group(1)) - 1),
        text,
    )  # noqa: E501
    return text


def check(path: Path) -> list[str]:
    """Numbers in the file that no claim marker follows, as `line N: number | context`."""
    raw = Path(path).read_text(encoding="utf-8")
    text = _strip(raw)
    out = []
    for m in NUMBER.finditer(text):
        if COVERED.match(text, m.end()):
            continue
        line = text.count("\n", 0, m.start()) + 1
        ctx = raw.splitlines()[line - 1].strip() if raw.splitlines() else ""
        out.append(f"line {line}: {m.group(0)} | {ctx[:120]}")
    return out


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m evals.report")
    ap.add_argument("command", choices=["render", "check"])
    ap.add_argument("path", nargs="?", default=str(OUT))
    a = ap.parse_args(list(argv) if argv is not None else None)
    if a.command == "render":
        print(f"wrote {render().relative_to(ROOT).as_posix()}")
        return 0
    path = Path(a.path)
    path = path if path.is_absolute() else ROOT / path
    if not path.is_file():
        print(f"no {a.path}: run make report first")
        return 1
    bad = check(path)
    ids = set(_claims(ROOT))
    unknown = sorted(
        set(re.findall(r"<!--\s*claim:\s*([^\s>]+?)\s*-->", path.read_text("utf-8"))) - ids
    )
    for b in bad:
        print(f"no claim marker: {b}")
    for u in unknown:
        print(f"marker names a claim evals/claims.yaml lacks: {u}")
    if bad or unknown:
        return 1
    print(f"{a.path}: every number has a claim marker")
    return 0


if __name__ == "__main__":
    sys.exit(main())

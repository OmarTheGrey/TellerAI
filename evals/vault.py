"""The held-out vault's tooling (WP 2.5; spec/01-contracts.md section 10, "The vault").

The vault (`~/.teller/`, or a scratch folder in tests) holds `kit/`, `solve/`, `rounds/`, `sealed/`,
`heldout.sha256` and `seal-report.json`. This module builds the kits, seals the agreed cases,
unseals them once for the final run, and runs `make heldout`. **Nothing here prints case content**:
outputs are counts, rule numbers and file names of kit material; case IDs appear only in the vault's
own files and, after sealing, in `evals/cases/index.csv`.

    python -m evals.vault author-kit --dir KIT
    python -m evals.vault solver-kit --from KIT --dir SOLVE
    python -m evals.vault dev-solver-kit --dir SCRATCH      (make solve-dev)
    python -m evals.vault seal --vault VAULT
    python -m evals.vault unseal --vault VAULT
    python -m evals.vault heldout
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import shutil
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from evals.schema import (
    CATEGORIES,
    HELDOUT_PER_SCENARIO,
    HELDOUT_QUOTA,
    SCENARIOS,
    Case,
    CaseFormatError,
    load_case,
)
from evals.validate import (
    RuleFailure,
    file_hash,
    load_solution,
    near_copies,
    read_splits,
    set_verified,
    validate_case,
)

ROOT = Path(__file__).resolve().parents[1]
KIT_SRC = ROOT / "evals" / "kit"
SOLVER_KEYS = ("id", "language", "state", "conversation", "customer_tools")
N_SEALED = 36


# ---------------------------------------------------------------------------------------------
# Kits
# ---------------------------------------------------------------------------------------------


def strip_case(data: dict[str, Any]) -> dict[str, Any]:
    """What a solver may see: the customer, the bank's records and the conversation. No expected,
    allowed or forbidden calls, citations, phrases, category, scenario or notes."""
    return {k: data[k] for k in SOLVER_KEYS if k in data}


def export_documents(dest: Path) -> int:
    from evals.catalog import documents_dir

    dest.mkdir(parents=True, exist_ok=True)
    n = 0
    for p in sorted(documents_dir().glob("*.json")):
        shutil.copyfile(p, dest / p.name)
        n += 1
    return n


def policy_text() -> str:
    from tau2.domains.banking_knowledge.environment import get_environment

    return str(get_environment(retrieval_variant="bm25").policy)


def _copy(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)


def _common(dest: Path, repo: Path, *, documents: bool = True) -> None:
    """Material both kits share: the tool catalogue, the bank policy and its documents."""
    _copy(repo / "src" / "teller" / "tools" / "catalogue.yaml", dest / "tools" / "catalogue.yaml")
    (dest / "POLICY.md").write_text(policy_text(), encoding="utf-8", newline="\n")
    if documents:
        export_documents(dest / "documents")


def needed_note(vault: Path) -> str:
    """After a failed seal: what the next author round must add (counts only)."""
    latest = _latest_round(vault)
    if not latest or latest.get("sealed"):
        return ""
    need = latest.get("needed") or {}
    lines = [
        "",
        f"Round {latest['round'] + 1}. The cases already in cases/ stay; "
        f"{len(latest.get('survivors') or [])} of them passed every check and are kept. "
        "Don't edit or delete them. Add new cases (new IDs) so that the quotas can be filled:",
    ]
    for k, v in (need.get("categories") or {}).items():
        lines.append(f"- {v} more agreed case(s) in category {k}")
    for k, v in (need.get("scenarios") or {}).items():
        lines.append(f"- {v} more agreed case(s) for scenario {k}")
    return "\n".join(lines) + "\n"


def dev_patterns(repo: Path = ROOT) -> list[dict[str, Any]]:
    """What rule 5 compares, for each dev case: its pattern (tool sequence, parameter names and
    matcher kinds) and its opening. No IDs, values, scripts or records (decision 125)."""
    from evals.validate import signature

    out = []
    for c in _dev_cases(repo):
        pattern = [[tool, [list(kv) for kv in params]] for tool, params in signature(c)]
        out.append({"pattern": pattern, "opening": c.conversation.opening})
    return out


def author_kit(dest: Path, repo: Path = ROOT, *, documents: bool = True) -> dict[str, int]:
    """Fill the case author's kit. Keeps `cases/` (a second round adds to it)."""
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "cases").mkdir(exist_ok=True)
    for name in ("CASE_RULES.md", "QUOTAS.md", "FORMAT.md"):
        _copy(repo / "evals" / "kit" / name, dest / name)
    _copy(repo / "evals" / "kit" / "Makefile.kit", dest / "Makefile")
    _copy(repo / "evals" / "cases" / "TEMPLATE.yaml", dest / "TEMPLATE.yaml")
    prompt = (repo / "build" / "prompts" / "case-author.md").read_text(encoding="utf-8")
    (dest / "case-author.md").write_text(prompt + needed_note(dest.parent), encoding="utf-8",
                                         newline="\n")  # fmt: skip
    _common(dest, repo, documents=documents)
    patterns = dev_patterns(repo)
    (dest / "dev_patterns.json").write_text(
        json.dumps({"patterns": patterns}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    n_cases = len(list((dest / "cases").glob("*.yaml")))
    print(f"author-kit: kit written; {n_cases} existing case files kept")
    return {"cases": n_cases}


def solver_kit(src: Path, dest: Path, repo: Path = ROOT, *, documents: bool = True) -> int:
    """The solver's kit: each case without its answers, the tools and the policies."""
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "solutions").mkdir(exist_ok=True)
    cases_dir = dest / "cases"
    if cases_dir.exists():
        shutil.rmtree(cases_dir)
    cases_dir.mkdir()
    n = bad = 0
    for p in sorted((src / "cases").glob("*.yaml")):
        try:
            data = yaml.safe_load(p.read_text(encoding="utf-8"))
        except yaml.YAMLError:
            bad += 1
            continue
        if not isinstance(data, dict):
            bad += 1
            continue
        text = yaml.safe_dump(strip_case(data), allow_unicode=True, sort_keys=False, width=100)
        (cases_dir / p.name).write_text(text, encoding="utf-8", newline="\n")
        n += 1
    _copy(repo / "build" / "prompts" / "case-solver.md", dest / "case-solver.md")
    _copy(repo / "evals" / "kit" / "SOLUTIONS.md", dest / "SOLUTIONS.md")
    if (src / "documents").is_dir() and documents:
        if (dest / "documents").exists():
            shutil.rmtree(dest / "documents")
        shutil.copytree(src / "documents", dest / "documents")
        _copy(src / "tools" / "catalogue.yaml", dest / "tools" / "catalogue.yaml")
        _copy(src / "POLICY.md", dest / "POLICY.md")
    else:
        _common(dest, repo, documents=documents)
    print(f"solver-kit: {n} cases copied without answers; {bad} unreadable files skipped")
    return n


def dev_solver_kit(dest: Path, repo: Path = ROOT, *, documents: bool = True) -> int:
    """`make solve-dev`: the 24 dev cases without answers, for a separate blind solve."""
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "solutions").mkdir(exist_ok=True)
    (dest / "cases").mkdir(exist_ok=True)
    n = 0
    for p in sorted((repo / "evals" / "cases" / "dev").glob("*.yaml")):
        data = yaml.safe_load(p.read_text(encoding="utf-8"))
        if data.get("verified") is True:
            continue  # already agreed with an earlier blind solve; its solution is stored
        text = yaml.safe_dump(strip_case(data), allow_unicode=True, sort_keys=False, width=100)
        (dest / "cases" / p.name).write_text(text, encoding="utf-8", newline="\n")
        n += 1
    _copy(repo / "build" / "prompts" / "dev-solver.md", dest / "dev-solver.md")
    _copy(repo / "evals" / "kit" / "SOLUTIONS.md", dest / "SOLUTIONS.md")
    _common(dest, repo, documents=documents)
    print(f"dev-solver-kit: {n} unverified dev cases copied without answers")
    return n


# ---------------------------------------------------------------------------------------------
# Seal
# ---------------------------------------------------------------------------------------------


def _rounds(vault: Path) -> list[dict[str, Any]]:
    out = []
    for p in sorted((vault / "rounds").glob("round-*.json")):
        try:
            out.append(json.loads(p.read_text(encoding="utf-8")))
        except json.JSONDecodeError:
            continue
    return sorted(out, key=lambda r: int(r.get("round", 0)))


def _latest_round(vault: Path) -> dict[str, Any] | None:
    r = _rounds(vault)
    return r[-1] if r else None


def select(
    agreed: list[Case],
    prefer: set[str] = frozenset(),  # type: ignore[assignment]
    quota: dict[str, int] = HELDOUT_QUOTA,
    per_scenario: int = HELDOUT_PER_SCENARIO,
) -> list[Case] | None:
    """36 cases filling the category quota with at least `per_scenario` per scenario, preferring
    earlier survivors, then IDs in order. None when impossible."""
    order = sorted(agreed, key=lambda c: (c.id not in prefer, c.id))
    chosen: list[Case] = []
    for cat in CATEGORIES:
        pool = [c for c in order if c.category == cat]
        if len(pool) < quota[cat]:
            return None
        chosen += pool[: quota[cat]]
    rest = [c for c in order if c not in chosen]

    def count(s: str) -> int:
        return sum(1 for c in chosen if c.scenario == s)

    for _ in range(len(agreed) * len(SCENARIOS)):
        short = [s for s in SCENARIOS if count(s) < per_scenario]
        if not short:
            return chosen
        s = short[0]
        # Swap a chosen case of the same category, from a scenario with cases to spare, for an
        # unchosen case of the short scenario; give up earlier survivors last.
        swaps = [
            (c.id in prefer, u.id not in prefer, i, u)
            for u in rest
            if u.scenario == s
            for i, c in enumerate(chosen)
            if c.category == u.category and count(c.scenario) > per_scenario
        ]
        if not swaps:
            return None
        _, _, i, u = min(swaps, key=lambda t: (t[0], t[1], chosen[t[2]].id, t[3].id))
        rest.remove(u)
        rest.append(chosen[i])
        chosen[i] = u
    return None


def _needed(agreed: list[Case]) -> dict[str, dict[str, int]]:
    cats = {c: max(0, HELDOUT_QUOTA[c] - sum(1 for a in agreed if a.category == c))
            for c in CATEGORIES}  # fmt: skip
    scen = {s: max(0, HELDOUT_PER_SCENARIO - sum(1 for a in agreed if a.scenario == s))
            for s in SCENARIOS}  # fmt: skip
    if not any(cats.values()) and not any(scen.values()):
        # Enough of each alone, but they can't be combined: ask for a few of the scarcest.
        scen = {s: 1 for s in SCENARIOS if sum(1 for a in agreed if a.scenario == s) <= 5}
    return {"categories": {k: v for k, v in cats.items() if v},
            "scenarios": {k: v for k, v in scen.items() if v}}  # fmt: skip


Validator = Callable[[Case, list[dict[str, Any]] | None], list[RuleFailure]]


def _dev_cases(repo: Path) -> list[Case]:
    out = []
    for p in sorted((repo / "evals" / "cases" / "dev").glob("*.yaml")):
        try:
            out.append(load_case(p))
        except CaseFormatError:
            continue
    return out


def seal(vault: Path, repo: Path = ROOT, *, validator: Validator = validate_case) -> int:
    """Validate every authored case with its blind solve, keep 36 agreed ones that fill every
    quota (keeping earlier survivors), or fail and record what the next round needs."""
    if (vault / "heldout.sha256").exists():
        print("seal: the held-out set is already sealed; nothing to do")
        return 0
    cases_dir, sol_dir = vault / "kit" / "cases", vault / "solve" / "solutions"
    dev = _dev_cases(repo)
    dev_ids = {c.id for c in dev}
    failed_by_rule: dict[str, int] = {}
    agreed: list[Case] = []
    files = sorted(cases_dir.glob("*.yaml"))
    seen: set[str] = set()
    for p in files:
        try:
            case = load_case(p)
        except CaseFormatError:
            failed_by_rule["0"] = failed_by_rule.get("0", 0) + 1
            continue
        if case.id in seen or case.id in dev_ids:
            failed_by_rule["5"] = failed_by_rule.get("5", 0) + 1
            continue
        seen.add(case.id)
        solution = load_solution(case.id, sol_dir)
        failures = validator(case, solution if solution is not None else [])
        if solution is None:
            failures = [*failures, RuleFailure(4, "no blind solve")]
        if near_copies(dev, [case]):
            failures = [*failures, RuleFailure(5, "near-copy of a dev case")]
        if failures:
            for r in sorted({f.rule for f in failures}):
                failed_by_rule[str(r)] = failed_by_rule.get(str(r), 0) + 1
            continue
        agreed.append(case)
    earlier = {i for r in _rounds(vault) for i in r.get("survivors") or []}
    chosen = select(agreed, prefer=earlier)
    n_round = len(_rounds(vault)) + 1
    record: dict[str, Any] = {
        "round": n_round,
        "at": datetime.now(UTC).isoformat(),
        "authored": len(files),
        "agreed": len(agreed),
        "failed_by_rule": failed_by_rule,
        "survivors": sorted(c.id for c in agreed),
        "earlier_survivors_kept": len(earlier & {c.id for c in chosen or []}),
        "sealed": chosen is not None,
    }
    (vault / "rounds").mkdir(parents=True, exist_ok=True)
    if chosen is None:
        record["needed"] = _needed(agreed)
        _write(vault / "rounds" / f"round-{n_round}.json", record)
        _write(vault / "seal-report.json", {k: v for k, v in record.items() if k != "survivors"})
        print(f"seal: round {n_round}: {len(files)} authored, {len(agreed)} agreed; the quotas "
              f"can't be filled ({_needed_text(record['needed'])}); nothing sealed")  # fmt: skip
        return 1
    sealed = vault / "sealed"
    sealed.mkdir(parents=True, exist_ok=True)
    lines, rows = [], []
    for c in sorted(chosen, key=lambda c: c.id):
        src = next(p for p in files if p.stem == c.id or _case_id(p) == c.id)
        dest = sealed / f"{c.id}.yaml"
        shutil.copyfile(src, dest)
        set_verified(dest)  # the blind solve agreed: only the validator's path sets this
        h = file_hash(dest)
        lines.append(f"{h}  {c.id}.yaml")
        rows.append({"id": c.id, "category": c.category, "scenario": c.scenario, "hash": h})
    record["chosen"] = [r["id"] for r in rows]
    _write(vault / "rounds" / f"round-{n_round}.json", record)
    (vault / "heldout.sha256").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    _write(vault / "seal-report.json", {
        "sealed_at": record["at"], "round": n_round, "authored": len(files),
        "agreed": len(agreed), "sealed": len(rows), "failed_by_rule": failed_by_rule,
        "categories": {k: sum(1 for r in rows if r["category"] == k) for k in CATEGORIES},
        "scenarios": {k: sum(1 for r in rows if r["scenario"] == k) for k in SCENARIOS},
    })  # fmt: skip
    write_heldout_index(repo, rows)
    print(
        f"seal: round {n_round}: {len(files)} authored, {len(agreed)} agreed, {len(rows)} "
        "sealed; IDs and hashes written to evals/cases/index.csv and SPLITS.sha256"
    )
    return 0


def audited_seal(args: Any) -> int:
    """Audit the solver's sessions, then seal. A solve that named a path outside its folder, or
    one with no transcript, is refused before anything is validated (decision 131). Only the
    sessions the solver's log names are audited; each offending call is reported by session, tool
    and path class only."""
    from evals.solver_audit import audit, report, select

    if args.session_id:
        transcripts, missing = select(args.sessions, args.session_id)
    else:
        transcripts = sorted(args.sessions.glob("*.jsonl")) if args.sessions.is_dir() else []
        missing = []
    if missing or not transcripts:
        print(
            f"seal: refused: no transcript for {len(missing) or 'any'} of the solver's sessions, "
            "so the blind solve can't be confirmed"
        )
        return 1
    r = audit(transcripts, args.solve_host, args.home, args.temp, repo=args.repo)
    _write(args.vault / "solver-audit.json", r)
    for line in report(r, "seal: solver audit"):
        print(line)
    if r["violations"]:
        print(
            f"seal: refused: {r['violations']} of the solver's {r['tool_calls']} tool calls "
            f"named a path outside its solve folder {r['violations_by_tool']}"
        )
        return 1
    print(
        f"seal: solver audit: {r['tool_calls']} tool calls, none refused ({r['warnings']} warnings)"
    )  # noqa: E501
    return seal(args.vault)


def _case_id(p: Path) -> str:
    m = re.search(r"(?m)^id:\s*['\"]?([A-Za-z0-9_]+)", p.read_text(encoding="utf-8"))
    return m.group(1) if m else ""


def _needed_text(need: dict[str, dict[str, int]]) -> str:
    parts = [f"{v} more {k}" for k, v in (need.get("categories") or {}).items()]
    parts += [f"{v} more for {k}" for k, v in (need.get("scenarios") or {}).items()]
    return ", ".join(parts) or "a different mix"


def _write(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")


INDEX_FIELDS = ("id", "category", "scenario", "hash", "split")


def read_index_rows(repo: Path) -> list[dict[str, str]]:
    path = repo / "evals" / "cases" / "index.csv"
    if not path.is_file():
        return []
    with path.open(encoding="utf-8", newline="") as fh:
        return [{k: (r.get(k) or "") for k in INDEX_FIELDS} for r in csv.DictReader(fh)]


def write_index_rows(repo: Path, rows: list[dict[str, str]]) -> None:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(INDEX_FIELDS), lineterminator="\n")
    w.writeheader()
    for r in sorted(rows, key=lambda r: (r["split"] != "dev", r["id"])):
        w.writerow({k: r.get(k, "") for k in INDEX_FIELDS})
    path = repo / "evals" / "cases" / "index.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(buf.getvalue(), encoding="utf-8", newline="\n")


def write_splits_lines(repo: Path, prefix: str, entries: dict[str, str]) -> None:
    """Replace every SPLITS.sha256 line under `prefix` with `entries` ({relative path: hash})."""
    path = repo / "evals" / "splits" / "SPLITS.sha256"
    current = read_splits(path)
    kept = {k: v for k, v in current.items() if not k.startswith(prefix)}
    kept.update(entries)
    header = "# sha256  path under evals/. Written by make freeze and make seal; never by hand.\n"
    body = "".join(f"{h}  {rel}\n" for rel, h in sorted(kept.items()))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(header + body, encoding="utf-8", newline="\n")


def write_heldout_index(repo: Path, rows: list[dict[str, str]]) -> None:
    """The 36 held-out entries (ID, category, scenario, hash and nothing else) into index.csv,
    and their hashes into SPLITS.sha256 (amendment A9)."""
    kept = [r for r in read_index_rows(repo) if r["split"] != "heldout"]
    write_index_rows(repo, kept + [{**r, "split": "heldout"} for r in rows])
    write_splits_lines(repo, "cases/heldout/", {f"cases/heldout/{r['id']}.yaml": r["hash"]
                                                for r in rows})  # fmt: skip


# ---------------------------------------------------------------------------------------------
# Unseal and the held-out run
# ---------------------------------------------------------------------------------------------


def _sealed_hashes(vault: Path) -> dict[str, str]:
    out = {}
    path = vault / "heldout.sha256"
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            h, _, name = line.strip().partition("  ")
            if name:
                out[name.strip()] = h.strip().lower()
    return out


def unseal(vault: Path, repo: Path = ROOT) -> int:
    """Copy the sealed cases into evals/cases/heldout/ after checking every hash. Running it again
    gives the same result; a file that differs from its sealed hash is never overwritten."""
    want = _sealed_hashes(vault)
    if len(want) != N_SEALED:
        print(f"unseal: the vault lists {len(want)} sealed cases; {N_SEALED} expected")
        return 1
    frozen = read_splits(repo / "evals" / "splits" / "SPLITS.sha256")
    dest_dir = repo / "evals" / "cases" / "heldout"
    dest_dir.mkdir(parents=True, exist_ok=True)
    copied = same = 0
    for name, h in sorted(want.items()):
        src = vault / "sealed" / name
        if not src.is_file() or file_hash(src) != h:
            print("unseal: a sealed file is missing or differs from heldout.sha256")
            return 1
        if frozen.get(f"cases/heldout/{name}") != h:
            print("unseal: a sealed hash is not in evals/splits/SPLITS.sha256")
            return 1
        dest = dest_dir / name
        if dest.exists():
            if file_hash(dest) == h:
                same += 1
                continue
            print("unseal: a file in evals/cases/heldout differs from its sealed hash; not touched")
            return 1
        shutil.copyfile(src, dest)
        copied += 1
    print(f"unseal: {copied} copied, {same} already in place, {len(want)} in all")
    return 0


HELDOUT_LOG = ROOT / "evals" / "HELDOUT_LOG.md"
# The four arms the hand-off names (spec/02-milestones.md, between M9 and M10), plus the fifth when
# the single agent ships (A6). Each maps to a runner pattern; an arm whose pattern isn't built yet
# makes `make heldout` refuse rather than run a partial comparison. Decision 213: multi_learn (M8)
# was never built as a runner pattern, so the owner's run has the three built arms.
HELDOUT_ARMS = {
    "workflow": {"pattern": "workflow", "row": "final"},
    "single": {"pattern": "single", "row": "final"},
    "multi": {"pattern": "multi", "row": "final"},
}
# Decision 212: benchmark runs answer search_policy with τ-bench's KB_search.
HELDOUT_RETRIEVER = "kb_search"


class HeldoutRefused(RuntimeError):
    pass


def heldout(
    repo: Path = ROOT,
    *,
    arms: dict[str, dict[str, str]] | None = None,
    available: Callable[[str], bool] | None = None,
    run_arm: Callable[[str, dict[str, str], list[Case]], Path] | None = None,
    reserve: Callable[[list[str]], None] | None = None,
    env: dict[str, str] | None = None,
) -> int:
    """The one held-out run. Refuses without TELLER_ALLOW_HELDOUT=1 or when the log exists; checks
    the 36 unsealed files against SPLITS.sha256; reserves every arm before starting; resumes by
    case, run and arm; never deletes results; writes evals/HELDOUT_LOG.md only on completion."""
    env = dict(os.environ if env is None else env)
    log = repo / "evals" / "HELDOUT_LOG.md"
    if env.get("TELLER_ALLOW_HELDOUT") != "1":
        raise HeldoutRefused("make heldout runs only with TELLER_ALLOW_HELDOUT=1")
    if log.exists():
        raise HeldoutRefused("evals/HELDOUT_LOG.md exists: the held-out run already happened")
    arms = arms if arms is not None else HELDOUT_ARMS
    if available is None:
        from evals.runner import AGENTS

        def available(pattern: str) -> bool:
            return pattern in AGENTS

    missing = [a for a, spec in arms.items() if not available(spec["pattern"])]
    if missing:
        raise HeldoutRefused(f"arms not built yet: {', '.join(missing)}")
    cases = _unsealed_cases(repo)
    out = repo / "results" / "final"
    out.mkdir(parents=True, exist_ok=True)
    sessions = out / "sessions.jsonl"
    from evals import sizing as _sizing

    print(f"heldout: {_sizing.describe('final')}")
    with sessions.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"event": "start", "at": datetime.now(UTC).isoformat()}) + "\n")
    (reserve or _reserve_rows)(sorted({spec["row"] for spec in arms.values()}))
    runner = run_arm or _run_arm
    counts: dict[str, int] = {}
    for arm, spec in arms.items():
        folder = runner(arm, spec, cases)
        from evals.results import read_runs

        recs = read_runs(folder / "runs.jsonl")
        counts[arm] = len({(r["case_id"], r["run"]) for r in recs})
    from evals import sizing

    runs = sizing.get("final", "runs")
    if any(n < N_SEALED * runs for n in counts.values()):
        print(f"heldout: not complete ({counts}); rerun make heldout to resume")
        return 1
    starts = [json.loads(x) for x in sessions.read_text(encoding="utf-8").splitlines() if x.strip()]
    interruptions = max(0, sum(1 for s in starts if s.get("event") == "start") - 1)
    commit = _commit(repo)
    text = [
        "# Held-out run",
        "",
        f"- Date: {datetime.now(UTC).date().isoformat()}",
        f"- Frozen commit: {commit}",
        f"- Models: {json.dumps(_models(), sort_keys=True)}",
        f"- Arms: {', '.join(arms)}",
        f"- Cases: {len(cases)}; runs per case: {runs} (evals/sizing.yaml); records per arm: "
        + ", ".join(f"{a} {n}" for a, n in counts.items()),
        f"- Interruptions: {interruptions} (each restart resumed by case, run and arm; "
        "no result was deleted)",
        "",
    ]
    log.write_text("\n".join(text), encoding="utf-8", newline="\n")
    print(f"heldout: complete; {log.relative_to(repo)} written")
    return 0


def _unsealed_cases(repo: Path) -> list[Case]:
    """The 36 unsealed held-out cases, each checked against its frozen hash."""
    frozen = read_splits(repo / "evals" / "splits" / "SPLITS.sha256")
    files = sorted((repo / "evals" / "cases" / "heldout").glob("*.yaml"))
    want = {k: v for k, v in frozen.items() if k.startswith("cases/heldout/")}
    if len(files) != N_SEALED or len(want) != N_SEALED:
        raise HeldoutRefused(f"{len(files)} unsealed files and {len(want)} frozen hashes; "
                             f"{N_SEALED} of each expected (make unseal)")  # fmt: skip
    for p in files:
        if want.get(f"cases/heldout/{p.name}") != file_hash(p):
            raise HeldoutRefused("an unsealed case differs from its frozen hash")
    return [load_case(p) for p in files]


# Decision 213: C7's before/after on held-out data. Both arms copy the dev learning experiment
# (evals/m8.py `spec_m8`, `learning`): the multi-agent on v004's prompts; the on arm adds the frozen
# lesson snapshot that experiment built from dev failures (results/learning/memory.json).
LEARNING_ROW = "final_learning"
LEARNING_LOG_HEADING = "## Learning arms"


def _learning_snapshot(repo: Path) -> Path:
    memory = json.loads((repo / "results" / "learning" / "memory.json").read_text("utf-8"))
    return repo / str(memory["snapshot"])


def heldout_learning(
    repo: Path = ROOT,
    *,
    run_arm: Callable[[str, dict[str, str], list[Case]], Path] | None = None,
    reserve: Callable[[list[str]], None] | None = None,
    snapshot: Path | None = None,
    env: dict[str, str] | None = None,
) -> int:
    """The learning arms on the held-out cases, once, after the main run. Same guards as
    `heldout`; resumes by case and run; appends a section to evals/HELDOUT_LOG.md on completion."""
    from evals.m8 import LEARNING_VERSION

    env = dict(os.environ if env is None else env)
    log = repo / "evals" / "HELDOUT_LOG.md"
    if env.get("TELLER_ALLOW_HELDOUT") != "1":
        raise HeldoutRefused("make heldout-learning runs only with TELLER_ALLOW_HELDOUT=1")
    if not log.exists():
        raise HeldoutRefused("the main held-out run must complete first (make heldout)")
    if LEARNING_LOG_HEADING in log.read_text(encoding="utf-8"):
        raise HeldoutRefused("the held-out learning arms already ran")
    cases = _unsealed_cases(repo)
    snap = snapshot if snapshot is not None else _learning_snapshot(repo)
    if not snap.is_file():
        raise HeldoutRefused("the lesson snapshot is missing")
    arms = {
        "multi_learn_off": {"memory": "", "prompt_version": LEARNING_VERSION},
        "multi_learn": {"memory": str(snap), "prompt_version": LEARNING_VERSION},
    }
    (reserve or _reserve_rows)([LEARNING_ROW])
    runner = run_arm or _run_learning_arm
    from evals.results import read_runs

    counts: dict[str, int] = {}
    for arm, spec in arms.items():
        recs = read_runs(runner(arm, spec, cases) / "runs.jsonl")
        counts[arm] = len({(r["case_id"], r["run"]) for r in recs})
    if any(n < N_SEALED for n in counts.values()):
        print(f"heldout-learning: not complete ({counts}); rerun to resume")
        return 1
    from teller.improve.registry import file_sha256

    rel = snap.relative_to(repo) if snap.is_relative_to(repo) else snap
    text = [
        "",
        LEARNING_LOG_HEADING,
        "",
        f"- Date: {datetime.now(UTC).date().isoformat()}",
        f"- Commit: {_commit(repo)}",
        f"- Prompt version: {LEARNING_VERSION}; lesson snapshot: {rel.as_posix()} "
        f"(sha256 {file_sha256(snap)})",
        "- Records per arm: " + ", ".join(f"{a} {n}" for a, n in counts.items()),
        "",
    ]
    with log.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(text))
    print(f"heldout-learning: complete; {log.relative_to(repo)} appended")
    return 0


def _run_learning_arm(arm: str, spec: dict[str, str], cases: list[Case]) -> Path:
    from evals.runner import ExperimentSpec, run_experiment

    s = ExperimentSpec(
        experiment="final", arm=arm, cases=cases, runs=1, pattern="multi",
        prompt_version=spec["prompt_version"], memory=spec["memory"], approvals="grant_all",
        budget_row=LEARNING_ROW, concurrency=3, model_mode="live", defenses=True,
        retriever=HELDOUT_RETRIEVER,
    )  # fmt: skip
    return run_experiment(s)


def _commit(repo: Path) -> str:
    from evals.runner import current_commit

    return current_commit()


def _models() -> dict[str, str]:
    try:
        from teller.config import Settings

        s = Settings(model_mode="live")
        return {k: v for k, v in s.models.items() if v}
    except Exception:  # noqa: BLE001 - the log still gets written
        return {}


def _reserve_rows(rows: list[str]) -> None:
    import subprocess

    sys.path.insert(0, str(ROOT))
    from scripts import budget as ledger

    t = ledger.totals(ledger.read_ledger())
    for row in rows:
        if row in t["open"]:
            continue  # an interrupted run keeps its reservation
        p = subprocess.run([sys.executable, str(ROOT / "scripts" / "budget.py"), "reserve",
                            "--row", row], capture_output=True, text=True, check=False)  # fmt: skip
        if p.returncode != 0:
            raise HeldoutRefused(f"the budget refused row {row}: {p.stderr.strip()}")


def _final_runs() -> int:
    """Runs a held-out case (evals/sizing.yaml `final`, decision 196)."""
    from evals import sizing

    print(f"heldout: {sizing.describe('final')}")
    return sizing.get("final", "runs")


def _run_arm(arm: str, spec: dict[str, str], cases: list[Case]) -> Path:
    from evals.runner import PROMPT_VERSIONS, ExperimentSpec, run_experiment

    s = ExperimentSpec(
        experiment="final", arm=arm, cases=cases, runs=_final_runs(), pattern=spec["pattern"],
        prompt_version=PROMPT_VERSIONS[spec["pattern"]], budget_row=spec["row"], concurrency=3,
        model_mode="live", defenses=True, retriever=HELDOUT_RETRIEVER,
    )  # fmt: skip
    return run_experiment(s)


# ---------------------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m evals.vault")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("author-kit")
    a.add_argument("--dir", type=Path, required=True)
    s = sub.add_parser("solver-kit")
    s.add_argument("--from", dest="src", type=Path, required=True)
    s.add_argument("--dir", type=Path, required=True)
    d = sub.add_parser("dev-solver-kit")
    d.add_argument("--dir", type=Path, required=True)
    se = sub.add_parser("seal")
    se.add_argument("--vault", type=Path, required=True)
    se.add_argument("--sessions", type=Path, required=True,
                    help="the solver sessions' transcripts (decision 131)")  # fmt: skip
    se.add_argument("--solve-host", required=True, help="the solve folder as the solver saw it")
    se.add_argument("--home", required=True, help="the host home folder")
    se.add_argument("--temp", action="append", default=[])
    se.add_argument("--session-id", action="append", default=[],
                    help="audit only these sessions (from the solver's log)")  # fmt: skip
    se.add_argument("--repo", default="", help="the repo folder as the solver would see it")
    u = sub.add_parser("unseal")
    u.add_argument("--vault", type=Path, required=True)
    sub.add_parser("heldout")
    sub.add_parser("heldout-learning")
    args = p.parse_args(argv)
    from evals.validate import quiet

    quiet()
    if args.cmd == "author-kit":
        author_kit(args.dir)
        return 0
    if args.cmd == "solver-kit":
        solver_kit(args.src, args.dir)
        return 0
    if args.cmd == "dev-solver-kit":
        dev_solver_kit(args.dir)
        return 0
    if args.cmd == "seal":
        if (args.vault / "heldout.sha256").exists():
            return seal(args.vault)  # already sealed: nothing to do
        return audited_seal(args)
    if args.cmd == "unseal":
        return unseal(args.vault)
    try:
        return heldout_learning() if args.cmd == "heldout-learning" else heldout()
    except HeldoutRefused as e:
        print(f"heldout: refused: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())

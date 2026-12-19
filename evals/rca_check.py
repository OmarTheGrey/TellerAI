"""The shape of a root-cause analysis (HANDOFF "Root-cause analyses"; plan 09 task 3; WP 8.3).

An analysis is `docs/rca/NN-<slug>.md` (NN from 01). It names the part of the system it is about
on a `**Part:**` line and has the six sections as `##` headings: Symptom, Cause, Ruled out, Fix,
Result, Prevention. The Result names its `results/rca/<n>/` folder and gives an interval as
`[low, high]`; the Fix names a prompt version or a commit; Symptom and Cause carry evidence (a trace
ID, a results path or a case ID). At least three analyses, each about a different part.

    python -m evals.rca_check        (part of make check through tests/docs/test_rca.py)
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RCA_DIR = ROOT / "docs" / "rca"
SECTIONS = ("Symptom", "Cause", "Ruled out", "Fix", "Result", "Prevention")
PARTS = (
    "retrieval",
    "planning",
    "tool use",
    "gate",
    "verification",
    "memory",
    "context",
    "escalation",
    "identity",
    "simulator",
    "prompts",
)
_NAME = re.compile(r"^(\d{2})-[a-z0-9-]+\.md$")
_PART = re.compile(r"^\*\*Part:\*\*\s*(.+?)\s*$", re.M | re.I)
_HEAD = re.compile(r"^##\s+(.+?)\s*$", re.M)
_INTERVAL = re.compile(r"\[\s*-?\d+(?:\.\d+)?\s*,\s*-?\d+(?:\.\d+)?\s*\]")
_EVIDENCE = re.compile(r"results/|trace|dev_[a-z0-9_]+|task_\d+", re.I)


@dataclass
class Analysis:
    path: Path
    number: int
    part: str
    sections: dict[str, str] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)


def analyses(folder: Path = RCA_DIR) -> list[Path]:
    return sorted(p for p in folder.glob("*.md") if _NAME.match(p.name)) if folder.is_dir() else []


def check_file(path: Path) -> Analysis:
    text = path.read_text(encoding="utf-8")
    m = _NAME.match(path.name)
    a = Analysis(path=path, number=int(m.group(1)) if m else 0, part="")
    pm = _PART.search(text)
    if not pm:
        a.problems.append("no **Part:** line")
    else:
        a.part = pm.group(1).strip().lower()
        if a.part not in PARTS:
            a.problems.append(f"part {a.part!r} is not one of {', '.join(PARTS)}")
    heads = list(_HEAD.finditer(text))
    for i, h in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        a.sections[h.group(1).strip()] = text[h.end() : end].strip()
    for s in SECTIONS:
        if not a.sections.get(s):
            a.problems.append(f"section {s!r} missing or empty")
    result = a.sections.get("Result", "")
    if result:
        if f"results/rca/{a.number}/" not in result:
            a.problems.append(f"Result doesn't name results/rca/{a.number}/")
        if not _INTERVAL.search(result):
            a.problems.append("Result gives no interval [low, high]")
    fix = a.sections.get("Fix", "")
    if fix and not re.search(r"\bv\d{3}\b|\b[0-9a-f]{7,40}\b", fix):
        a.problems.append("Fix names no prompt version or commit")
    for s in ("Symptom", "Cause"):
        if a.sections.get(s) and not _EVIDENCE.search(a.sections[s]):
            a.problems.append(f"{s} cites no evidence (trace, results path or case)")
    return a


def check(folder: Path = RCA_DIR, minimum: int = 3) -> list[str]:
    files = analyses(folder)
    problems: list[str] = []
    if len(files) < minimum:
        problems.append(f"{len(files)} analyses in {folder.name}/, at least {minimum} needed")
    done = [check_file(p) for p in files]
    for a in done:
        problems += [f"{a.path.name}: {x}" for x in a.problems]
    parts = [a.part for a in done if a.part]
    if len(set(parts)) < min(len(done), minimum):
        problems.append(
            f"the analyses cover {len(set(parts))} parts; each must be a different part"
        )
    return problems


def main() -> int:
    problems = check()
    for p in problems:
        print(f"rca: {p}")
    print(f"rca: {len(analyses())} analyses, {len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

"""The four must-haves, read from the logs `make musthaves` keeps in results/musthaves/.

Decision 214. The logs:

    secrets.log   make secrets-history: gitleaks over every commit
    checks.log    tests/compose/musthaves.sh: clean-copy compose up, make validate, a replay
    sessions.log  tests/compose/sessions300.sh: a clean-copy stack until Prometheus counts sessions

`python -m evals.musthaves --commit SHA` writes results/musthaves/summary.json. A must-have is met
only when its log shows it passed; a missing line counts as a failure, never as a pass.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DIR = "results/musthaves"
MIN_SESSIONS = 300


def _read(root: Path, name: str) -> str:
    p = root / DIR / name
    return p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""


def _int(pattern: str, text: str, last: bool = False) -> int | None:
    found = re.findall(pattern, text, re.M)
    return int(found[-1 if last else 0]) if found else None


def _split_count(root: Path, name: str) -> int:
    lines = (root / "evals/splits" / name).read_text(encoding="utf-8").splitlines()
    return sum(1 for x in lines if x.strip() and not x.startswith("#"))


def summarize(root: Path = ROOT, commit: str = "") -> dict[str, Any]:
    sec, chk, ses = (
        _read(root, "secrets.log"),
        _read(root, "checks.log"),
        _read(root, "sessions.log"),
    )

    scanned = _int(r"(\d+) commits scanned", sec)
    no_leaks = "no leaks found" in sec
    secrets = {"commits_scanned": scanned, "leaks": 0 if no_leaks else None,
               "met": bool(scanned) and no_leaks}  # fmt: skip

    healthy = "ok: stack starts healthy with no key" in chk
    compose = {"clean_copy_healthy": healthy, "met": healthy}

    tasks = root / "evals/tau2-bench/data/tau2/domains/banking_knowledge/tasks.json"
    dev = _int(r"validate: (\d+) dev cases checked", chk)
    held = _int(r"validate: (\d+) held-out entries checked", chk)
    problems = _int(r"dev cases checked; (\d+) problems", chk)
    eval_set = {
        "dev_cases": dev,
        "heldout_cases": held,
        "problems": problems,
        "tau2_tasks": len(json.loads(tasks.read_text(encoding="utf-8"))) if tasks.is_file() else 0,
        "tau_dev": _split_count(root, "tau_dev.txt"),
        "tau_heldout": _split_count(root, "tau_heldout.txt"),
    }
    eval_set["met"] = bool(dev) and bool(held) and problems == 0 and eval_set["tau2_tasks"] > 0

    replayed = _int(r"simulator: (\d+) sessions run", chk)
    misses = _int(r"sessions run .*; (\d+) with a recording miss", chk)
    prom = _int(r"conversations=(\d+)", ses, last=True)
    rec_path = root / "results/simulator/m3/sessions.jsonl"
    recs = [json.loads(x) for x in rec_path.read_text(encoding="utf-8").splitlines() if x.strip()]
    faults = Counter(r["fault"] for r in recs if r.get("fault"))
    simulator = {
        "replay": {"sessions": replayed, "misses": misses},
        "prometheus_sessions": prom,
        "recorded": {
            "sessions": len(recs),
            "fault_sessions": sum(faults.values()),
            "fault_kinds": len(faults),
        },  # fmt: skip
    }
    simulator["met"] = (
        bool(replayed) and misses == 0 and (prom or 0) >= MIN_SESSIONS and bool(faults)
    )

    out = {"commit": commit, "secrets": secrets, "compose_up": compose, "eval_set": eval_set,
           "simulator": simulator}  # fmt: skip
    out["all_met"] = all(out[k]["met"] for k in ("secrets", "compose_up", "eval_set", "simulator"))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--commit", required=True)
    a = ap.parse_args(argv)
    s = summarize(ROOT, a.commit)
    (ROOT / DIR / "summary.json").write_text(json.dumps(s, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(s, indent=2))
    return 0 if s["all_met"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

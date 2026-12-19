"""make threat-check: run every pytest test the threat model names
(docs/threat-model.controls.yaml).
Stack scripts under tests/compose/ are listed, not run: they start services (make check-compose)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    m = yaml.safe_load((ROOT / "docs" / "threat-model.controls.yaml").read_text(encoding="utf-8"))
    refs = [c["test"] for t in m["threats"] for c in t["controls"]]
    refs += [s["test"] for ch in m["chains"] for s in ch["steps"]]
    nodes = sorted({r for r in refs if "::" in r})
    scripts = sorted({r for r in refs if "::" not in r})
    for s in scripts:
        print(f"threat-check: stack test {s} (runs under make check-compose)")
    print(f"threat-check: running {len(nodes)} named tests")
    return subprocess.call([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *nodes])


if __name__ == "__main__":
    raise SystemExit(main())

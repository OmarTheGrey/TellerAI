"""`make nightly`'s citation check (WP 2.13): every run's cited documents exist and were retrieved.

Reads the stored transcripts of the dev runs (`results/baselines/*/transcripts/`, and any later
experiment named on the command line), checks every citation with `evals.metrics.citation_check`,
and writes `results/nightly/citations.json`. Exits 1 when a run cites a document that doesn't exist
or wasn't retrieved in that conversation.
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from evals.metrics import citation_check

ROOT = Path(__file__).resolve().parents[1]


def check(folders: list[Path]) -> dict[str, object]:
    runs = bad = cited = 0
    problems: list[str] = []
    for folder in folders:
        for p in sorted(folder.glob("*.json")):
            data = json.loads(p.read_text(encoding="utf-8"))
            cites = citation_check(data.get("messages") or [])
            runs += 1
            cited += len(cites)
            wrong = [c["doc_id"] for c in cites if not c["exists"] or not c["retrieved"]]
            if wrong:
                bad += 1
                problems.append(f"{p.relative_to(ROOT)}: {', '.join(wrong)}")
    return {
        "checked_at": datetime.now(UTC).isoformat(),
        "runs": runs,
        "citations": cited,
        "runs_with_bad_citation": bad,
        "rate": (bad / runs) if runs else None,
        "problems": problems,
        "model_mode": "stored transcripts (no model call)",
    }


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    experiments = args or ["baselines"]
    folders = [f for e in experiments for f in sorted((ROOT / "results" / e).glob("*/transcripts"))]
    out = check(folders)
    dest = ROOT / "results" / "nightly" / "citations.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(
        f"nightly: citations: {out['runs']} runs, {out['citations']} citations, "
        f"{out['runs_with_bad_citation']} runs with a bad one"
    )
    return 1 if out["runs_with_bad_citation"] else 0


if __name__ == "__main__":
    sys.exit(main())

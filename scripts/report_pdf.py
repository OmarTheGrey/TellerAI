"""`make docs-pdf`, first half: fill the project report's generated parts and write the page that
web/scripts/report-pdf.mjs prints to docs/teller-project-report.pdf.

Fills these in docs/report-pdf/report.html:
- `{{claim:...}}` and `{{interval:...}}`: numbers from evals/claims.yaml;
- `<!-- FIG1 -->`: the architecture drawing; `<!-- STEPS -->`: the prompt versions as bars;
- `<!-- CROP ... -->`: one part of a screenshot, large enough to read;
- `$SPENT`: the recorded spend.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

from evals.claims import load_raw
from evals.report import render_text

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "docs/report-pdf"
OUT = ROOT / "build/report-pdf"
MEDIA = ROOT / "docs/media"

CROP = re.compile(r"<!-- CROP (\S+) (\d+)x(\d+) (\d+),(\d+),(\d+),(\d+) (\d+) -->")


def crop(m: re.Match[str]) -> str:
    """One part of a screenshot: file, its size, then x,y,width,height and the width on paper."""
    x, y, w, h = (int(m[i]) for i in range(4, 8))
    return (
        f'<div class="crop" style="width:{m[8]}%;aspect-ratio:{w}/{h}">'
        f'<img src="../{m[1]}" alt="" style="width:{int(m[2]) / w:.2%};'
        f'left:{-x / w:.2%};top:{-y / h:.2%}"></div>'
    )


def spent() -> float:
    rows = (ROOT / "results/budget/ledger.jsonl").read_text(encoding="utf-8").splitlines()
    entries = [json.loads(r) for r in rows if r.strip()]
    return sum(float(e.get("usd") or 0) for e in entries if e.get("event") == "record")


def steps() -> str:
    """The shipped path of prompt versions, as bars."""
    values = {str(c["id"]): c.get("value") for c in load_raw(ROOT)["claims"]}
    path = (
        ("v001, first agent", "m2.baseline.single.pass"),
        ("v007, searches first and cites", "c212.single.pass"),
        ("v009, remembers and verifies once", "c215.single.pass"),
    )
    return '<div class="bars">' + "".join(
        f'<div><span>{name}</span><u style="width:{values[cid] * 100:.0f}%"></u>'
        f"<em>{values[cid]:.3f}</em></div>"
        for name, cid in path
    ) + "</div>"  # fmt: skip


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    page = (SRC / "report.html").read_text(encoding="utf-8")
    page = page.replace("<!-- FIG1 -->", (SRC / "figure1.svg").read_text(encoding="utf-8"))
    page = page.replace("<!-- STEPS -->", steps())
    page = page.replace("$SPENT", f"${spent():.2f}")
    # Every number with a claim is filled from evals/claims.yaml, so the PDF can't go stale.
    page = re.sub(r"<!--claim:[^>]*-->", "", render_text(page, ROOT))
    page = re.sub(r"(?<=[\s\[>])-(?=\d)", "\u2212", page)
    page = CROP.sub(crop, page)
    page = page.replace('src="../media/', 'src="media/')
    page = page.replace('src="../evidence/', 'src="../../docs/evidence/')
    (OUT / "report.html").write_text(page, encoding="utf-8")
    shutil.copy(SRC / "report.css", OUT / "report.css")
    if (OUT / "media").exists():
        shutil.rmtree(OUT / "media")
    shutil.copytree(MEDIA, OUT / "media", ignore=shutil.ignore_patterns("*.webm"))
    print(f"wrote {OUT / 'report.html'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

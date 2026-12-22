"""`make deck`, first half: fill the slide deck's numbers from evals/claims.yaml and write the page
that web/scripts/deck-pdf.mjs prints to teller-deck.pdf. The source is docs/deck/deck.html."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from evals.claims import load_raw
from evals.report import render_text

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "docs/deck"
OUT = ROOT / "build/deck"
SCENARIOS = {
    "S1": "Policy question",
    "S2": "Lost or stolen card",
    "S3": "Wrong fee",
    "S4": "Closure or transfer",
    "S5": "Must be refused",
}
VERSIONS = (("v1", "m2.baseline.single.pass"), ("v7", "c212.single"), ("v9", "c215.single"))


def bars(claims: dict[str, float]) -> str:
    out = []
    for s, name in SCENARIOS.items():
        rows = "".join(
            f'<i class="{cls}"><b style="width:{claims[f"{stem}.{s}"] * 100:.0f}%"></b>'
            f"<span>{claims[f'{stem}.{s}'] * 100:.0f}%</span></i>"
            for cls, stem in VERSIONS
        )
        out.append(f'<div class="bar"><div>{name}</div><div class="rows">{rows}</div></div>')
    return "\n".join(out)


def main() -> None:
    values = {str(c["id"]): c.get("value") for c in load_raw(ROOT)["claims"]}
    page = render_text((SRC / "deck.html").read_text(encoding="utf-8"), ROOT)
    page = page.replace("<!-- BARS -->", bars(values))
    page = re.sub(r"<!--claim:[^>]*-->", "", page)  # a marker inside a style would end it
    page = re.sub(r"(?<=[\s\[>])-(?=\d)", "−", page)  # a real minus sign before a number
    OUT.mkdir(parents=True, exist_ok=True)
    page = page.replace("../media/", "../../docs/media/")
    (OUT / "deck.html").write_text(page, encoding="utf-8", newline="\n")
    shutil.copyfile(SRC / "deck.css", OUT / "deck.css")
    print(f"wrote {OUT / 'deck.html'}")


if __name__ == "__main__":
    main()

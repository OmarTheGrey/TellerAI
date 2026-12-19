"""make exam-brief (WP 7.7): the examiner's brief holds the demo checks table, the case guide and
template, the tool names and the claim descriptions, and nothing about how the code works."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CODE = re.compile(
    r"^\s*(def |class |import |from \S+ import |async def )|```(python|py|bash|sh)\b"
    r"|\bsrc/teller\b|\bteller\.(gate|core|guards)\b|\.py\b",
    re.MULTILINE,
)


def build(tmp_path: Path) -> Path:
    out = tmp_path / "brief"
    subprocess.run(["bash", "scripts/exam_brief.sh"], cwd=ROOT, check=True,
                   env={**os.environ, "OUT": str(out)}, capture_output=True)  # fmt: skip
    return out


def test_brief_has_the_five_parts(tmp_path: Path) -> None:
    out = build(tmp_path)
    names = sorted(p.name for p in out.iterdir())
    assert names == ["README.md", "case-guide.md", "case-template.yaml", "claims.md",
                     "demo-checks.md", "tools.md"]  # fmt: skip
    checks = (out / "demo-checks.md").read_text(encoding="utf-8")
    for cmd in ("make case FILE=", "make break TOOL=", "make kb-add FILE=", "make escalate",
                "make reproduce CLAIM="):  # fmt: skip
        assert cmd in checks
    assert yaml.safe_load((out / "case-template.yaml").read_text(encoding="utf-8"))["id"]
    tools = (out / "tools.md").read_text(encoding="utf-8")
    assert "`close_bank_account_7392`" in tools and "`log_verification`" in tools
    claims = (out / "claims.md").read_text(encoding="utf-8")
    ids = re.findall(r"^  - id: (\S+)", (ROOT / "evals" / "claims.yaml").read_text(), re.M)
    assert ids and all(f"`{i}`" in claims for i in ids)


def test_brief_holds_no_source_code(tmp_path: Path) -> None:
    out = build(tmp_path)
    for p in out.iterdir():
        found = CODE.search(p.read_text(encoding="utf-8"))
        assert found is None, f"{p.name}: {found.group(0) if found else ''!r}"

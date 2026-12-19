"""evals/claims.yaml parses, and every claim has the fields contracts section 10 lists."""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def test_claims_parse_with_their_fields() -> None:
    data = yaml.safe_load((ROOT / "evals" / "claims.yaml").read_text(encoding="utf-8"))
    claims = data["claims"]
    ids = [c["id"] for c in claims]
    assert len(ids) == len(set(ids))
    for c in claims:
        for field in ("id", "sentence", "value", "sources", "computed"):
            assert field in c, (c.get("id"), field)

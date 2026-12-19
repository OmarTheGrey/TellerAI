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


def _present(c: dict, *keys: str) -> bool:
    return any(c.get(k) not in (None, "", [], {}) for k in keys)


def test_every_claim_has_interval_sample_commit_and_models() -> None:
    """Contract section 10 and plan 11: every number has an interval (or a stated reason there is
    none), a sample size, a commit and its model IDs (or a statement that no model was called)."""
    data = yaml.safe_load((ROOT / "evals" / "claims.yaml").read_text(encoding="utf-8"))
    missing = []
    for c in data["claims"]:
        for label, keys in (("interval", ("interval",)), ("cases", ("cases",)), ("runs", ("runs",)),
                            ("commit", ("commit",)), ("models", ("models",)),
                            ("compute", ("compute",))):  # fmt: skip
            if not _present(c, *keys):
                missing.append(f"{c['id']}: {label}")
    assert not missing, "\n".join(missing)


def test_first_claim_like_id_in_the_file_is_a_real_claim() -> None:
    """The acceptance check picks the first `cN.…` string in claims.yaml and reproduces it."""
    import re

    text = (ROOT / "evals" / "claims.yaml").read_text(encoding="utf-8")
    first = re.search(r"\bc[0-9]+\.[A-Za-z0-9_.-]+", text)
    assert first, "no claim ID like c9.pass.heldout.multi_learn"
    ids = {c["id"] for c in yaml.safe_load(text)["claims"]}
    assert first.group(0) in ids

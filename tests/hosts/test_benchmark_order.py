"""Decision 140: the benchmark's documents load in ID order whatever the directory order."""

from __future__ import annotations

import json
from pathlib import Path

from teller.hosts import benchmark_order


def test_documents_load_sorted_by_id(tmp_path: Path) -> None:
    from tau2.domains.banking_knowledge.data_model import KnowledgeBase

    for i in ("doc_c", "doc_a", "doc_b"):
        (tmp_path / f"{i}.json").write_text(json.dumps({"id": i, "title": i, "content": "x"}))
    benchmark_order.apply()
    benchmark_order.apply()  # idempotent
    assert KnowledgeBase.load(str(tmp_path)).get_document_ids() == ["doc_a", "doc_b", "doc_c"]


def test_the_benchmark_host_applies_it() -> None:
    import teller.hosts.tau  # noqa: F401

    assert benchmark_order._applied[0]

"""The reviewed-document list the gate reads (contracts sections 7 and 9).

M4 owns the real list: `teller.knowledge.manifest.Manifest` (`is_reviewed(doc_id)`,
`hash_of(doc_id)`), built from `knowledge/manifest.json`, where the benchmark's 698 documents start
reviewed and `make kb-add` adds new ones unreviewed. The gate depends only on the two methods below,
so it works with that manifest unchanged, and with `StaticReviewed` until M4 is merged.
"""

from __future__ import annotations

from collections.abc import Iterable
from functools import lru_cache
from typing import Protocol, runtime_checkable


@runtime_checkable
class ReviewedDocs(Protocol):
    def is_reviewed(self, doc_id: str) -> bool: ...

    def hash_of(self, doc_id: str) -> str: ...


class StaticReviewed:
    """A fixed list: document ID -> content hash ("" when unknown). Unlisted means unreviewed."""

    def __init__(self, reviewed: Iterable[str] | dict[str, str]) -> None:
        self.hashes = dict(reviewed) if isinstance(reviewed, dict) else {d: "" for d in reviewed}

    def is_reviewed(self, doc_id: str) -> bool:
        return doc_id in self.hashes

    def hash_of(self, doc_id: str) -> str:
        return self.hashes.get(doc_id, "")


@lru_cache(maxsize=1)
def benchmark_reviewed() -> StaticReviewed:
    """The benchmark's own documents, all reviewed (contracts section 9), for runs before M4's
    manifest exists. Reads the installed benchmark's document folder once."""
    from pathlib import Path

    from tau2.domains.banking_knowledge.utils import KNOWLEDGE_DOCUMENTS_DIR

    return StaticReviewed(p.stem for p in Path(KNOWLEDGE_DOCUMENTS_DIR).glob("*.json"))

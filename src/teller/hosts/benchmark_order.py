"""The benchmark's documents in the same order on every machine (decision 140).

τ-bench's `KnowledgeBase.load` reads `documents/*.json` in glob order, which is the filesystem's
directory order: on ext4 it is hashed with a per-filesystem seed, so it differs between machines.
BM25 breaks score ties by that order, so the same search returns tied documents in a different
order on another machine, and a recorded conversation no longer replays there. Sorting the loaded
documents by ID makes every search the same everywhere. Hosts that drive the benchmark call
`apply()`; it is idempotent.
"""

from __future__ import annotations

import threading
from typing import Any

_lock = threading.Lock()
_applied = [False]


def apply() -> None:
    from tau2.domains.banking_knowledge.data_model import KnowledgeBase

    with _lock:
        if _applied[0]:
            return
        _applied[0] = True
        original = KnowledgeBase.load.__func__  # type: ignore[attr-defined]

        def load(cls: Any, documents_dir: str) -> Any:
            kb = original(cls, documents_dir)
            return cls(documents=dict(sorted(kb.documents.items())))

        KnowledgeBase.load = classmethod(load)  # type: ignore[method-assign,assignment]

"""The reviewed-document list (contracts section 9; WP 4.4).

`src/teller/knowledge/manifest.json` lists every document: ID, content hash, source, and whether it
is reviewed. The benchmark's 698 start reviewed. A document added with `make kb-add` starts
unreviewed; the review action (`make kb-review`, later the operator console) marks it reviewed and
records the hash it reviewed, who, and when. A document counts as reviewed only while its content
still has the hash that was reviewed, so an edited document loses its review. The gate (plan 07)
relies on `is_reviewed`; nothing a model writes reaches this file.

    python -m teller.knowledge.manifest init       (writes the 698 benchmark entries)
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from teller.knowledge.corpus import Document

MANIFEST = Path(__file__).resolve().parent / "manifest.json"
BENCHMARK_REVIEWER = "benchmark"


class ManifestError(ValueError):
    """A refused change, with a message for the person who asked for it."""


class Manifest:
    def __init__(self, path: Path = MANIFEST, entries: dict[str, dict[str, Any]] | None = None):
        self.path = path
        self.entries: dict[str, dict[str, Any]] = entries if entries is not None else {}

    @classmethod
    def load(cls, path: Path = MANIFEST) -> Manifest:
        if not path.exists():
            return cls(path, {})
        data = json.loads(path.read_text(encoding="utf-8"))
        docs = data.get("documents", {})
        if isinstance(docs, list):  # the saved shape: entries with their IDs
            entries = {str(d["id"]): {k: v for k, v in d.items() if k != "id"} for d in docs}
            return cls(path, entries)
        return cls(path, dict(docs))  # the older shape: a map of ID to entry

    def save(self) -> None:
        body = {
            "version": 1,
            "documents": [{"id": k, **v} for k, v in sorted(self.entries.items())],
        }
        text = json.dumps(body, indent=1, ensure_ascii=False) + "\n"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(tmp, self.path)

    # --- reads -----------------------------------------------------------------------------

    def __contains__(self, doc_id: object) -> bool:
        return doc_id in self.entries

    def hash_of(self, doc_id: str) -> str:
        if doc_id not in self.entries:
            raise KeyError(f"{doc_id}: not in the manifest")
        return str(self.entries[doc_id]["hash"])

    def is_reviewed(self, doc_id: str, content_hash: str | None = None) -> bool:
        """Reviewed, and still the content that was reviewed (`content_hash`, when the caller has
        the document, else the hash recorded when it was added)."""
        e = self.entries.get(doc_id)
        if not e or not e.get("reviewed"):
            return False
        current = content_hash if content_hash is not None else e.get("hash")
        return bool(e.get("reviewed_hash")) and e.get("reviewed_hash") == current

    def reviewed_ids(self, documents: Iterable[Document] = ()) -> frozenset[str]:
        """The reviewed list. With documents given, each is checked against its current hash."""
        docs = list(documents)
        if docs:
            return frozenset(d.id for d in docs if self.is_reviewed(d.id, d.hash))
        return frozenset(i for i in self.entries if self.is_reviewed(i))

    # --- changes ---------------------------------------------------------------------------

    def add(self, doc: Document, *, reviewed_by: str | None = None) -> None:
        """Add a document. Refused if its ID or its exact content is already listed."""
        if doc.id in self.entries:
            raise ManifestError(
                f"{doc.id}: a document with this ID is already in the knowledge base "
                f"({self.entries[doc.id].get('source')}); choose another ID. Existing documents "
                "are never replaced."
            )
        same = [i for i, e in self.entries.items() if e.get("hash") == doc.hash]
        if same and doc.source != "benchmark":
            raise ManifestError(f"{doc.id}: the same content is already listed as {same[0]}")
        entry: dict[str, Any] = {"hash": doc.hash, "source": doc.source, "reviewed": False,
                                 "added_at": _now()}  # fmt: skip
        if reviewed_by:
            entry.update(reviewed=True, reviewed_hash=doc.hash, reviewed_by=reviewed_by)
            entry.pop("added_at")
        self.entries[doc.id] = entry

    def mark_reviewed(self, doc_id: str, actor: str) -> None:
        if not actor.strip():
            raise ManifestError("a review needs the reviewer's name")
        e = self.entries.get(doc_id)
        if e is None:
            raise ManifestError(f"{doc_id}: not in the knowledge base")
        e.update(reviewed=True, reviewed_hash=e["hash"], reviewed_by=actor.strip(),
                 reviewed_at=_now())  # fmt: skip


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def benchmark_manifest(path: Path = MANIFEST) -> Manifest:
    from teller.knowledge.corpus import benchmark_documents

    m = Manifest(path, {})
    for d in sorted(benchmark_documents(), key=lambda d: d.id):
        m.add(d, reviewed_by=BENCHMARK_REVIEWER)
    return m


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args == ["init"]:
        current = Manifest.load()
        m = benchmark_manifest()
        for i, e in current.entries.items():  # keep added documents and their reviews
            if e.get("source") != "benchmark":
                m.entries[i] = e
        m.save()
        print(f"manifest: {len(m.entries)} documents")
        return 0
    print("usage: python -m teller.knowledge.manifest init")
    return 2


if __name__ == "__main__":
    sys.exit(main())

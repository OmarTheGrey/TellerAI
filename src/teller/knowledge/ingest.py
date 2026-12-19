"""Index building and document intake (contracts section 9; WP 4.2, 4.4).

- `build_indexes()` embeds every passage with the configured dense model and stores the vectors
  under `.cache/kb/`, keyed by each passage's text, so adding a document embeds only its passages.
  BM25 needs no file: it is built in memory in well under a second.
- `add_document(path)` adds a policy document as **unreviewed** and makes it searchable. A JSON file
  gives `id`, `title` and `content`, as the benchmark's documents do; a `.md` or `.txt` file gives
  the content, its first line the title and its name the ID (`doc_added_<name>`). Refused, with a
  message saying why: an ID that is already used (the benchmark's 698 included), content that is
  already listed, an empty document, or an ID that a citation marker can't carry.

    python -m teller.knowledge.ingest build          (make kb-index)
    python -m teller.knowledge.ingest add FILE       (make kb-add FILE=...)
    python -m teller.knowledge.ingest review DOC ACTOR   (make kb-review DOC=... ACTOR=...)
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from teller.knowledge.corpus import ADDED_DIR, Document, benchmark_documents
from teller.knowledge.manifest import MANIFEST, Manifest, ManifestError

if TYPE_CHECKING:
    from teller.knowledge.retrievers import Corpus, Embedder

ROOT = Path(__file__).resolve().parents[3]
CACHE = ROOT / ".cache" / "kb"
_ID = re.compile(r"^doc_[A-Za-z0-9_\-]+$")


def _slug(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_").lower()


def passage_vectors(corpus: Corpus, embedder: Embedder, cache: Path = CACHE) -> np.ndarray:
    """One vector per passage of `corpus`, reusing the cached vector of any unchanged passage."""
    path = cache / f"dense-{_slug(embedder.name)}.npz"
    known: dict[str, np.ndarray] = {}
    if path.exists():
        with np.load(path, allow_pickle=False) as z:
            known = dict(zip(z["keys"].tolist(), z["vectors"], strict=True))
    keys = [p.key for p in corpus.passages]
    todo = [i for i, k in enumerate(keys) if k not in known]
    if todo:
        texts = [f"{corpus.passages[i].title}\n{corpus.passages[i].text}" for i in todo]
        for i, v in zip(todo, embedder.documents(texts), strict=True):
            known[keys[i]] = v
        try:
            cache.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp.npz")
            np.savez(tmp, keys=np.array(list(known)), vectors=np.stack(list(known.values())))
            tmp.replace(path)
        except OSError as e:  # a read-only disk (the bank server's container): keep it in memory
            print(f"kb-index: vectors not cached ({e})", file=sys.stderr)
    if not keys:
        return np.zeros((0, 1), dtype=np.float32)
    return np.stack([known[k] for k in keys]).astype(np.float32)


def build_indexes() -> None:
    """Embed every passage with the configured dense model; writes under `.cache/kb/`."""
    from teller.knowledge import models
    from teller.knowledge.retrievers import RetrievalConfig, production_corpus

    cfg = RetrievalConfig.from_config()
    corpus = production_corpus(cfg)
    passage_vectors(corpus, models.embedder(cfg.dense_model))


def read_document(path: Path) -> Document:
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        d = json.loads(text)
        if not isinstance(d, dict) or not d.get("id") or not str(d.get("content", "")).strip():
            raise ManifestError(f"{path.name}: a JSON document needs `id`, `title` and `content`")
        return Document(str(d["id"]), str(d.get("title", "")), str(d["content"]), "added")
    title, _, _ = text.strip().partition("\n")
    return Document(f"doc_added_{_slug(path.stem)}", title.lstrip("# ").strip(), text, "added")


def add_document(
    path: Path,
    *,
    manifest_path: Path = MANIFEST,
    added_dir: Path = ADDED_DIR,
    index: bool = True,
) -> str:
    """Add a document as unreviewed and make it searchable. Returns its ID."""
    doc = read_document(Path(path))
    if not _ID.match(doc.id):
        raise ManifestError(
            f"{doc.id}: an ID must start with doc_ and use only letters, digits, - and _"
        )
    if not doc.content.strip():
        raise ManifestError(f"{doc.id}: the document is empty")
    if doc.id in {d.id for d in benchmark_documents()}:
        raise ManifestError(
            f"{doc.id}: this ID belongs to one of the benchmark's documents; choose another. "
            "Existing documents are never replaced."
        )
    manifest = Manifest.load(manifest_path)
    if (added_dir / f"{doc.id}.json").exists():
        raise ManifestError(f"{doc.id}: a document with this ID was already added")
    manifest.add(doc)  # refuses a listed ID or content
    added_dir.mkdir(parents=True, exist_ok=True)
    body = {"id": doc.id, "title": doc.title, "content": doc.content}
    (added_dir / f"{doc.id}.json").write_text(
        json.dumps(body, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    manifest.save()
    if index:
        from teller.knowledge.models import ModelMissing

        try:
            build_indexes()
        except ModelMissing as e:  # BM25 finds it at once; dense waits for the models
            print(f"kb-add: {doc.id} added; dense index not updated: {e}", file=sys.stderr)
    return doc.id


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    try:
        if args == ["build"]:
            build_indexes()
            print(f"kb-index: written under {CACHE.relative_to(ROOT)}")
            return 0
        if len(args) == 2 and args[0] == "add":
            doc_id = add_document(Path(args[1]))
            print(f"kb-add: {doc_id} added as unreviewed; it is searchable now")
            return 0
        if len(args) == 3 and args[0] == "review":
            m = Manifest.load()
            m.mark_reviewed(args[1], args[2])
            m.save()
            print(f"kb-review: {args[1]} marked reviewed by {args[2]} at hash {m.hash_of(args[1])}")
            return 0
    except (ManifestError, FileNotFoundError) as e:
        print(f"refused: {e}")
        return 1
    print("usage: python -m teller.knowledge.ingest build | add FILE | review DOC ACTOR")
    return 2


if __name__ == "__main__":
    sys.exit(main())

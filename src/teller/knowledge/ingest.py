"""The dense index and document intake (contracts section 9; WP 4.2, 4.4; decision 141).

- **The dense index** is every passage's embedding from the OpenRouter embedding model, stored as
  float16 in a committed, compressed file, `src/teller/knowledge/index/<model>.npz`, keyed by each
  passage's text. A search then needs only its query's embedding. `make kb-index` (paid, budget row
  `kb_index`) embeds just the passages the file lacks: it estimates their cost from their length,
  reserves that on the row through `budget.py`, embeds, records the cost the responses report,
  and releases the rest. `load_index` refuses when passages are missing, naming the fix, rather than
  searching a partial index. BM25 needs no file.
- `add_document(path)` adds a policy document as **unreviewed** and makes it searchable by BM25 at
  once; the dense retrievers see it after `make kb-index`. A JSON file gives `id`, `title` and
  `content`, as the benchmark's documents do; a `.md` or `.txt` file gives the content, its first
  line the title and its name the ID (`doc_added_<name>`). Refused, with a message saying why: an
  ID that is already used (the benchmark's 698 included), content that is already listed, an empty
  document, or an ID that a citation marker can't carry.

    python -m teller.knowledge.ingest estimate       (make kb-index-estimate, unpaid)
    python -m teller.knowledge.ingest index          (make kb-index, paid)
    python -m teller.knowledge.ingest add FILE       (make kb-add FILE=...)
    python -m teller.knowledge.ingest review DOC ACTOR   (make kb-review DOC=... ACTOR=...)
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
import yaml

from teller.knowledge.corpus import ADDED_DIR, Document, Passage, benchmark_documents
from teller.knowledge.manifest import MANIFEST, Manifest, ManifestError

if TYPE_CHECKING:
    from teller.knowledge.retrievers import Corpus, Embedder

ROOT = Path(__file__).resolve().parents[3]
_ID = re.compile(r"^doc_[A-Za-z0-9_\-]+$")
ROW = "kb_index"
CHARS_PER_TOKEN = 3  # deliberately low for English, so the estimate runs high
ESTIMATE_MARGIN = 2.0


class IndexMissing(RuntimeError):
    """The committed index lacks passages of the current corpus."""


def _slug(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_").lower()


def index_path(model: str, folder: Path | None = None) -> Path:
    from teller.knowledge.retrievers import RetrievalConfig

    base = folder or (ROOT / RetrievalConfig.from_config().index_dir)
    return base / f"{_slug(model)}.npz"


def passage_text(p: Passage) -> str:
    return f"{p.title}\n{p.text}"


def read_index(path: Path) -> dict[str, np.ndarray]:
    if not path.exists():
        return {}
    with np.load(path, allow_pickle=False) as z:
        return dict(zip(z["keys"].tolist(), z["vectors"], strict=True))


def write_index(path: Path, known: dict[str, np.ndarray], model: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    keys = sorted(known)
    vectors = np.stack([np.asarray(known[k], dtype=np.float16) for k in keys])
    tmp = path.with_name(path.stem + ".tmp.npz")
    np.savez_compressed(tmp, keys=np.array(keys), vectors=vectors, model=np.array(model))
    tmp.replace(path)


def missing_passages(corpus: Corpus, known: dict[str, Any]) -> list[Passage]:
    return [p for p in corpus.passages if p.key not in known]


def load_index(corpus: Corpus, model: str, folder: Path | None = None) -> np.ndarray:
    """One vector per passage of `corpus`, from the committed index. Refuses if any is missing."""
    path = index_path(model, folder)
    known = read_index(path)
    missing = missing_passages(corpus, known)
    if missing:
        what = "has no index yet" if not known else f"lacks {len(missing)} passages"
        shown = path.relative_to(ROOT) if path.is_relative_to(ROOT) else path
        raise IndexMissing(
            f"the dense index for {model} {what} ({shown}); run make kb-index (paid; "
            "make kb-index-estimate shows the cost) or use bm25"
        )
    if not corpus.passages:
        return np.zeros((0, 1), dtype=np.float32)
    return np.stack([known[p.key] for p in corpus.passages]).astype(np.float32)


def estimate(passages: list[Passage], usd_per_token: float) -> dict[str, Any]:
    chars = sum(len(passage_text(p)) for p in passages)
    tokens = chars // CHARS_PER_TOKEN + 1 if passages else 0
    return {"passages": len(passages), "chars": chars, "tokens_estimate": tokens,
            "usd_estimate": round(tokens * usd_per_token * ESTIMATE_MARGIN, 6),
            "basis": f"chars / {CHARS_PER_TOKEN} tokens at the pricing.yaml price, "
                     f"times {ESTIMATE_MARGIN}"}  # fmt: skip


def build_index(corpus: Corpus, embedder: Embedder, folder: Path | None = None) -> dict[str, Any]:
    """Embed the passages the index lacks and write it. Returns what was embedded and its cost."""
    path = index_path(embedder.name, folder)
    known = read_index(path)
    todo = missing_passages(corpus, known)
    if todo:
        vectors = embedder.documents([passage_text(p) for p in todo])
        for p, v in zip(todo, vectors, strict=True):
            known[p.key] = v
        # Passages no longer in the corpus are dropped, so the file holds exactly the corpus.
        keep = {p.key for p in corpus.passages}
        write_index(path, {k: v for k, v in known.items() if k in keep}, embedder.name)
    spent = getattr(embedder, "spent", None)
    return {"embedded": len(todo), "passages": len(corpus.passages),
            "tokens": getattr(spent, "tokens", 0), "cost_usd": getattr(spent, "cost_usd", 0.0),
            "file": str(path)}  # fmt: skip


def _budget(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(ROOT / "scripts" / "budget.py"), *args],
                          capture_output=True, text=True, check=False)  # fmt: skip


def _plan() -> tuple[Corpus, Any, list[Passage], dict[str, Any]]:
    from teller.config import Settings
    from teller.knowledge.retrievers import RetrievalConfig, production_corpus

    settings = Settings(model_mode="live")
    corpus = production_corpus(RetrievalConfig.from_config())
    model = settings.embedding_model
    todo = missing_passages(corpus, read_index(index_path(model)))
    price = settings.price("openrouter/" + model)
    return corpus, settings, todo, estimate(todo, price.input if price else 0.0)


def paid_index() -> int:
    """`make kb-index`: reserve on row kb_index, embed what's missing, record the real cost."""
    from teller.knowledge.embeddings import EmbeddingsUnavailable, OpenRouterEmbedder

    corpus, settings, todo, est = _plan()
    if not todo:
        print(f"kb-index: the index already holds all {len(corpus.passages)} passages")
        return 0
    try:
        embedder = OpenRouterEmbedder(settings)  # refuses without a key, before any reservation
    except EmbeddingsUnavailable as e:
        print(f"kb-index: refused: {e}")
        return 2
    units = max(1, len(todo))
    r = _budget("reserve", "--row", ROW, "--conversations", str(units))
    print((r.stdout or r.stderr).strip())
    if r.returncode != 0:
        print(f"kb-index: refused by the budget (estimate {est})")
        return 2
    try:
        out = build_index(corpus, embedder)
    finally:
        spent = embedder.spent
        _budget("record", "--row", ROW, "--usd", f"{spent.cost_usd:.8f}", "--conversations",
                str(units), "--note", f"{spent.tokens} tokens, {spent.calls} calls")  # fmt: skip
        _budget("release", "--row", ROW)
    print(f"kb-index: embedded {out['embedded']} passages, {out['tokens']} tokens, "
          f"${out['cost_usd']:.6f}; {out['file']}")  # fmt: skip
    return 0


def read_document(path: Path) -> Document:
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        d = json.loads(text)
        if not isinstance(d, dict) or not d.get("id") or not str(d.get("content", "")).strip():
            raise ManifestError(f"{path.name}: a JSON document needs `id`, `title` and `content`")
        return Document(str(d["id"]), str(d.get("title", "")), str(d["content"]), "added")
    head: dict[str, Any] = {}
    m = re.match(r"\s*---\s*\n(.*?)\n---\s*\n", text, re.S)
    if m:  # an optional header with `id` and `title`
        try:
            data = yaml.safe_load(m.group(1))
        except yaml.YAMLError as e:
            raise ManifestError(f"{path.name}: the header between --- lines isn't YAML") from e
        head = data if isinstance(data, dict) else {}
        text = text[m.end() :].lstrip("\n")
    first, _, _ = text.strip().partition("\n")
    title = str(head.get("title") or first.lstrip("# ").strip())
    return Document(str(head.get("id") or f"doc_added_{_slug(path.stem)}"), title, text, "added")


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
        print(f"kb-add: {doc.id} is searchable by BM25 now; run make kb-index (paid) for the "
              "dense retrievers", file=sys.stderr)  # fmt: skip
    return doc.id


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    try:
        if args == ["estimate"]:
            corpus, _settings, todo, est = _plan()
            print(json.dumps({"corpus_passages": len(corpus.passages), **est}, indent=1))
            return 0
        if args == ["index"]:
            return paid_index()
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
    except (ManifestError, FileNotFoundError, IndexMissing) as e:
        print(f"refused: {e}")
        return 1
    print("usage: python -m teller.knowledge.ingest estimate | index | add FILE | review DOC ACTOR")
    return 2


if __name__ == "__main__":
    sys.exit(main())

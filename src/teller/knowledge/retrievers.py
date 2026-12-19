"""Four retrievers behind one interface (contracts section 9; WP 4.2).

`search(query, k)` returns at most k hits, best first, each with the document ID, the best-matching
passage and its span in the document's content, the score, and whether the document is on the
reviewed list. A query that matches nothing returns an empty list.

- `bm25`: the benchmark's own scoring (rank_bm25's BM25Okapi over each document's content, split
  on whitespace after lower-casing), so its ranking and scores equal `KB_search`'s. Documents with
  no query term (score 0) are dropped.
- `dense`: the passages' embeddings (computed once by `make kb-index` and committed) against the
  query's, embedded through OpenRouter (`knowledge/embeddings.py`); a document scores as its best
  passage; below `dense_min_score` counts as no match.
- `hybrid`: reciprocal-rank fusion of the BM25 and dense document rankings.
- `hybrid_rerank`: the hybrid's top candidates ordered by one call to the cheap model role
  (`knowledge/rerank.py`); the candidates it leaves out are dropped.

Settings come from `limits.yaml` `retrieval` (decision 141). The three model-backed retrievers need
a key or recorded mode and refuse without them; nothing at start-up needs either.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol

import numpy as np
from pydantic import BaseModel

from teller.knowledge.corpus import Document, Passage, all_documents, passages

Name = Literal["bm25", "dense", "hybrid", "hybrid_rerank"]
NAMES: tuple[Name, ...] = ("bm25", "dense", "hybrid", "hybrid_rerank")
LIMITS_FILE = Path(__file__).resolve().parent.parent / "limits.yaml"


class Hit(BaseModel):
    doc_id: str
    passage: str
    span: tuple[int, int]
    score: float
    reviewed: bool
    title: str = ""


class Retriever(Protocol):
    name: str

    def search(self, query: str, k: int) -> list[Hit]: ...


class Embedder(Protocol):
    name: str

    def documents(self, texts: Sequence[str]) -> np.ndarray: ...

    def query(self, text: str) -> np.ndarray: ...


class Reranker(Protocol):
    name: str

    def rank(self, query: str, candidates: Sequence[tuple[str, str]]) -> list[int]:
        """Indexes of the (title, passage) candidates that help, best first."""
        ...


@dataclass(frozen=True)
class RetrievalConfig:
    passage_chars: int = 900
    passage_min_chars: int = 200
    embedding_model: str = ""
    index_dir: str = "src/teller/knowledge/index"
    dense_min_score: float = 0.0
    hybrid_depth: int = 50
    rrf_k: int = 60
    rerank_depth: int = 10
    rerank_chars: int = 600
    default: str = "bm25"
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_config(cls, path: Path = LIMITS_FILE) -> RetrievalConfig:
        import yaml

        data = yaml.safe_load(path.read_text(encoding="utf-8")).get("retrieval") or {}
        known = {f for f in cls.__dataclass_fields__ if f != "extra"}
        return cls(**{k: v for k, v in data.items() if k in known})


def _tokens(text: str) -> list[str]:
    return text.lower().split()


class Corpus:
    """Documents, their passages and the reviewed flag, shared by the four retrievers."""

    def __init__(
        self,
        documents: Sequence[Document],
        reviewed: Callable[[Document], bool],
        cfg: RetrievalConfig,
    ) -> None:
        self.documents = list(documents)
        self.by_id = {d.id: d for d in self.documents}
        self.cfg = cfg
        self.passages: list[Passage] = []
        self.doc_passages: dict[str, list[int]] = {}
        for d in self.documents:
            for p in passages(d, cfg.passage_chars, cfg.passage_min_chars):
                self.doc_passages.setdefault(d.id, []).append(len(self.passages))
                self.passages.append(p)
        self.reviewed = {d.id: bool(reviewed(d)) for d in self.documents}

    def hit(self, doc_id: str, score: float, passage: Passage | None) -> Hit:
        d = self.by_id[doc_id]
        if passage is None:
            passage = Passage(d.id, d.title, 0, len(d.content), d.content)
        return Hit(doc_id=doc_id, passage=passage.text, span=(passage.start, passage.end),
                   score=float(score), reviewed=self.reviewed[doc_id], title=d.title)  # fmt: skip

    def best_passage_by_terms(self, doc_id: str, query: str) -> Passage | None:
        idx = self.doc_passages.get(doc_id) or []
        if not idx:
            return None
        terms = set(_tokens(query))
        best = max(idx, key=lambda i: (len(terms & set(_tokens(self.passages[i].text))), -i))
        return self.passages[best]


class BM25Retriever:
    name = "bm25"

    def __init__(self, corpus: Corpus) -> None:
        from rank_bm25 import BM25Okapi

        self.corpus = corpus
        self.ids = [d.id for d in corpus.documents]
        self.bm25 = BM25Okapi([_tokens(d.content) for d in corpus.documents])

    def ranked(self, query: str, depth: int) -> list[tuple[str, float]]:
        """(doc ID, score) as the benchmark's BM25 retriever orders them, zero scores dropped."""
        terms = _tokens(query)
        if not terms or not self.ids:
            return []
        scores = self.bm25.get_scores(terms)
        order = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:depth]
        return [(self.ids[i], float(scores[i])) for i in order if scores[i] > 0]

    def search(self, query: str, k: int) -> list[Hit]:
        return [
            self.corpus.hit(d, s, self.corpus.best_passage_by_terms(d, query))
            for d, s in self.ranked(query, k)
        ]


class DenseRetriever:
    name = "dense"

    def __init__(self, corpus: Corpus, embedder: Embedder, vectors: np.ndarray) -> None:
        self.corpus = corpus
        self.embedder = embedder
        self.vectors = _normalize(vectors)
        self.owner = [p.doc_id for p in corpus.passages]

    def ranked(self, query: str, depth: int) -> list[tuple[str, float, int]]:
        """(doc ID, best passage score, passage index), above the no-match threshold."""
        if not query.strip() or len(self.vectors) == 0:
            return []
        q = _normalize(np.asarray(self.embedder.query(query), dtype=np.float32)[None, :])[0]
        sims = self.vectors @ q
        best: dict[str, tuple[float, int]] = {}
        for i in np.argsort(-sims):
            d = self.owner[int(i)]
            if d not in best:
                best[d] = (float(sims[i]), int(i))
                if len(best) >= depth:
                    break
        out = [(d, s, i) for d, (s, i) in best.items() if s >= self.corpus.cfg.dense_min_score]
        return sorted(out, key=lambda t: -t[1])

    def search(self, query: str, k: int) -> list[Hit]:
        return [self.corpus.hit(d, s, self.corpus.passages[i]) for d, s, i in self.ranked(query, k)]


class HybridRetriever:
    name = "hybrid"

    def __init__(self, bm25: BM25Retriever, dense: DenseRetriever) -> None:
        self.bm25 = bm25
        self.dense = dense
        self.corpus = bm25.corpus

    def ranked(self, query: str) -> list[tuple[str, float, Passage | None]]:
        cfg = self.corpus.cfg
        fused: dict[str, float] = {}
        passage: dict[str, Passage | None] = {}
        dense = self.dense.ranked(query, cfg.hybrid_depth)
        if not dense:
            # Nothing is close in meaning: an off-topic query. BM25 alone would still match its
            # common words ("is", "the"), so the dense threshold decides "no match" (decision 141).
            return []
        for rank, (d, _s, i) in enumerate(dense):
            fused[d] = fused.get(d, 0.0) + 1.0 / (cfg.rrf_k + rank + 1)
            passage[d] = self.corpus.passages[i]
        for rank, (d, _s) in enumerate(self.bm25.ranked(query, cfg.hybrid_depth)):
            fused[d] = fused.get(d, 0.0) + 1.0 / (cfg.rrf_k + rank + 1)
            passage.setdefault(d, self.corpus.best_passage_by_terms(d, query))
        order = sorted(fused, key=lambda d: -fused[d])
        return [(d, fused[d], passage[d]) for d in order]

    def search(self, query: str, k: int) -> list[Hit]:
        return [self.corpus.hit(d, s, p) for d, s, p in self.ranked(query)[:k]]


class RerankRetriever:
    name = "hybrid_rerank"

    def __init__(self, hybrid: HybridRetriever, reranker: Reranker) -> None:
        self.hybrid = hybrid
        self.reranker = reranker
        self.corpus = hybrid.corpus

    def search(self, query: str, k: int) -> list[Hit]:
        cfg = self.corpus.cfg
        cands = self.hybrid.ranked(query)[: cfg.rerank_depth]
        if not cands:
            return []
        shown = []
        for d, _s, p in cands:
            text = p.text if p is not None else self.corpus.by_id[d].content
            shown.append((self.corpus.by_id[d].title, text[: cfg.rerank_chars]))
        order = self.reranker.rank(query, shown)
        # Score: the reranker's order, best highest; candidates it left out are no match.
        return [
            self.corpus.hit(cands[i][0], float(len(order) - n), cands[i][2])
            for n, i in enumerate(order)
        ][:k]


def _normalize(m: np.ndarray) -> np.ndarray:
    m = np.asarray(m, dtype=np.float32)
    if m.size == 0:
        return m.reshape(0, m.shape[-1] if m.ndim > 1 else 0)
    norms = np.linalg.norm(m, axis=-1, keepdims=True)
    return np.asarray(m / np.where(norms == 0, 1.0, norms), dtype=np.float32)


def build(
    name: str,
    corpus: Corpus,
    *,
    embedder: Embedder | None = None,
    reranker: Reranker | None = None,
    vectors: np.ndarray | None = None,
) -> Retriever:
    """One retriever over `corpus`. Dense ones need the embedder and the passage vectors."""
    bm25 = BM25Retriever(corpus)
    if name == "bm25":
        return bm25
    if embedder is None:
        raise ValueError(f"{name} needs an embedding model")
    if vectors is None:
        vectors = embedder.documents([f"{p.title}\n{p.text}" for p in corpus.passages])
    dense = DenseRetriever(corpus, embedder, vectors)
    if name == "dense":
        return dense
    hybrid = HybridRetriever(bm25, dense)
    if name == "hybrid":
        return hybrid
    if name == "hybrid_rerank":
        if reranker is None:
            raise ValueError("hybrid_rerank needs a reranker model")
        return RerankRetriever(hybrid, reranker)
    raise ValueError(f"unknown retriever {name!r}; one of {', '.join(NAMES)}")


# --- the production retrievers ----------------------------------------------------------------

_cache: dict[tuple[str, ...], Retriever] = {}


def _signature() -> str:
    from teller.knowledge.corpus import ADDED_DIR
    from teller.knowledge.manifest import MANIFEST

    parts = [f"{p.name}:{p.stat().st_mtime_ns}" for p in sorted(ADDED_DIR.glob("*.json"))]
    if MANIFEST.exists():
        parts.append(f"manifest:{MANIFEST.stat().st_mtime_ns}")
    return "|".join(parts)


def production_corpus(cfg: RetrievalConfig | None = None) -> Corpus:
    from teller.knowledge.manifest import Manifest

    cfg = cfg or RetrievalConfig.from_config()
    manifest = Manifest.load()
    return Corpus(all_documents(), lambda d: manifest.is_reviewed(d.id, d.hash), cfg)


def get_retriever(name: Name, settings: Any = None) -> Retriever:
    """The named retriever over every document (the 698 and any added), cached until a document
    is added or reviewed, per model mode and endpoint. The dense ones read the committed index
    (`knowledge/ingest.py`) and refuse, with the reason, when it is missing or stale, or when there
    is no key and no recorded mode."""
    if name not in NAMES:
        raise ValueError(f"unknown retriever {name!r}; one of {', '.join(NAMES)}")
    if settings is None and name != "bm25":
        from teller.config import Settings

        settings = Settings()
    where = ("", "") if settings is None else (str(settings.model_mode), str(settings.recorded_url))
    key = (name, _signature(), *where)
    found = _cache.get(key)
    if found is not None:
        return found
    cfg = RetrievalConfig.from_config()
    corpus = production_corpus(cfg)
    if name == "bm25":
        r: Retriever = build(name, corpus)
    else:
        from teller.knowledge import ingest
        from teller.knowledge.embeddings import OpenRouterEmbedder

        embedder = OpenRouterEmbedder(settings)
        vectors = ingest.load_index(corpus, embedder.name)
        reranker = None
        if name == "hybrid_rerank":
            from teller.knowledge.rerank import LLMReranker
            from teller.llm import LiteLLMClient

            reranker = LLMReranker(LiteLLMClient(settings), settings)
        r = build(name, corpus, embedder=embedder, reranker=reranker, vectors=vectors)
    for k in [k for k in _cache if k[0] == name]:
        del _cache[k]
    _cache[key] = r
    return r

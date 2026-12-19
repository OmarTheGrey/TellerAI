"""The four retrievers (WP 4.2; contracts section 9). Unit tests use a small corpus and stand-in
models so `make check` stays fast; one test loads the real baked models with the network refused."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pytest

from teller.knowledge import models, retrievers
from teller.knowledge.corpus import Document, passages
from teller.knowledge.retrievers import Corpus, Hit, RetrievalConfig, build

ROOT = Path(__file__).resolve().parents[2]
WORD = re.compile(r"\w+")


class HashEmbedder:
    """Bag of words hashed into 4096 dimensions: similar wording, similar vector."""

    name = "test-hash"

    def _vec(self, text: str) -> np.ndarray:
        v = np.zeros(4096, dtype=np.float32)
        for w in WORD.findall(text.lower()):
            if len(w) > 2:
                v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 4096] += 1.0
        return v

    def documents(self, texts: Sequence[str]) -> np.ndarray:
        return np.stack([self._vec(t) for t in texts])

    def query(self, text: str) -> np.ndarray:
        return self._vec(text)


class OverlapReranker:
    name = "test-overlap"

    def scores(self, query: str, texts: Sequence[str]) -> list[float]:
        q = set(WORD.findall(query.lower()))
        return [float(len(q & set(WORD.findall(t.lower())))) for t in texts]


DOCS = [
    Document("doc_a_001", "Freezing a debit card",
             "## Freeze\nA frozen debit card can be unfrozen later.\n\n## Close\nClosing is "
             "permanent and cannot be reversed."),
    Document("doc_b_001", "Wire transfer fees",
             "## Domestic wires\nOutgoing domestic wires cost $15.\n\n## International\n"
             "SWIFT wires cost $25 and SEPA wires cost $5."),
    Document("doc_c_001", "Overdraft protection",
             "Overdraft protection moves money from savings when checking goes negative."),
    Document("doc_d_001", "Lounge access", "Gold cardholders get nine airport lounge visits."),
    Document("doc_e_001", "Unreviewed note", "Debit card freeze requests are handled by phone."),
]  # fmt: skip
CFG = RetrievalConfig(passage_chars=120, passage_min_chars=20, dense_min_score=0.3,
                      hybrid_depth=10, rrf_k=60, rerank_depth=5, rerank_min_score=1.0)  # fmt: skip


def corpus() -> Corpus:
    return Corpus(DOCS, lambda d: d.id != "doc_e_001", CFG)


def all_four() -> list[retrievers.Retriever]:
    c = corpus()
    return [build(n, c, embedder=HashEmbedder(), reranker=OverlapReranker())
            for n in retrievers.NAMES]  # fmt: skip


def test_same_interface_for_all_four() -> None:
    found = all_four()
    assert [r.name for r in found] == ["bm25", "dense", "hybrid", "hybrid_rerank"]
    for r in found:
        hits = r.search("how do I freeze my debit card", 3)
        assert hits and len(hits) <= 3, r.name
        assert all(isinstance(h, Hit) for h in hits)
        assert [h.score for h in hits] == sorted((h.score for h in hits), reverse=True)
        assert hits[0].doc_id in {"doc_a_001", "doc_e_001"}, (r.name, hits[0].doc_id)
        assert set(Hit.model_fields) >= {"doc_id", "passage", "span", "score", "reviewed"}


def test_no_match_returns_empty() -> None:
    for r in all_four():
        assert r.search("zzzz qqqq xyzzy", 5) == [], r.name
        assert r.search("   ", 5) == [], r.name


def test_hit_span_opens_the_passage() -> None:
    by_id = {d.id: d for d in DOCS}
    for r in all_four():
        for q in ("SEPA wire cost", "frozen card", "lounge visits", "overdraft savings"):
            for h in r.search(q, 5):
                a, b = h.span
                assert by_id[h.doc_id].content[a:b] == h.passage, (r.name, q, h.doc_id)


def test_hits_carry_reviewed_flag() -> None:
    hits = build("bm25", corpus()).search("debit card freeze", 5)
    flags = {h.doc_id: h.reviewed for h in hits}
    assert flags["doc_e_001"] is False and flags["doc_a_001"] is True


def test_passages_cover_the_document_without_overlap() -> None:
    long = Document("doc_long_001", "Long", "\n\n".join(f"Paragraph {i} " + "x" * 150
                                                       for i in range(12)))  # fmt: skip
    ps = passages(long, max_chars=400, min_chars=100)
    assert len(ps) > 3
    assert all(p.end - p.start <= 400 for p in ps)
    assert all(a.end <= b.start for a, b in zip(ps, ps[1:], strict=False))
    assert all(long.content[p.start : p.end] == p.text for p in ps)


def test_bm25_output_format_unchanged() -> None:
    """Over the benchmark's 698 documents, BM25 ranks and scores exactly as the benchmark's own
    KB_search pipeline, and the bank server's search_policy answers in the same shape as before
    M4 (id, title, score rounded to 4 places, content); the traffic recording replays on it."""
    from tau2.domains.banking_knowledge.environment import get_knowledge_base
    from tau2.domains.banking_knowledge.retrieval import create_bm25_retrieval_pipeline

    from mcp_server.server import search_policy
    from teller.knowledge.corpus import benchmark_documents

    old = create_bm25_retrieval_pipeline(get_knowledge_base(), top_k=10)
    new = build("bm25", Corpus(benchmark_documents(), lambda d: True, RetrievalConfig()))
    for q in ("debit card dispute provisional credit", "close my savings account",
              "SWIFT wire fee World Blue", "Bluest ATM rebate"):  # fmt: skip
        found = old.retrieve(q, top_k=10)
        before = [(d, round(float(s), 4)) for d, s in (getattr(found, "results", found))]
        assert [(h.doc_id, round(h.score, 4)) for h in new.search(q, 10)] == before
        expected = [
            {"id": d, "title": old.get_document_title(d) or "", "score": s,
             "content": old.get_document_content(d) or ""}
            for d, s in before[:5]
        ]  # fmt: skip
        assert search_policy(q, 5) == expected


def test_no_network_at_run_time(monkeypatch: pytest.MonkeyPatch) -> None:
    """Models load from local files only, with the hub offline; the image bakes the configured
    models; and, when the image has them, they load and run with the network refused."""
    seen: dict[str, object] = {}

    class Fake:
        def __init__(self, name: str, **kw: object) -> None:
            seen.update(kw, name=name)

    import fastembed
    import fastembed.rerank.cross_encoder as ce

    monkeypatch.setattr(fastembed, "TextEmbedding", Fake)
    models.FastEmbedder("some/model")
    assert seen["local_files_only"] is True
    import os

    assert os.environ.get("HF_HUB_OFFLINE") == "1"
    seen.clear()
    monkeypatch.setattr(ce, "TextCrossEncoder", Fake)
    models.FastReranker("some/reranker")
    assert seen["local_files_only"] is True

    cfg = RetrievalConfig.from_config()
    for image in ("docker/dev.Dockerfile", "mcp_server/Dockerfile"):
        dockerfile = (ROOT / image).read_text(encoding="utf-8")
        for name in (cfg.dense_model, cfg.rerank_model):
            assert name in dockerfile, f"{name} is configured but not baked into {image}"


def test_baked_models_run_offline() -> None:
    cfg = RetrievalConfig.from_config()
    try:
        emb = models.FastEmbedder(cfg.dense_model)
        rr = models.FastReranker(cfg.rerank_model)
    except models.ModelMissing as e:
        pytest.skip(f"this dev image predates the model stage: {e}")
    v = emb.documents(["Freezing a debit card", "تجميد بطاقة الخصم"])
    assert v.shape[0] == 2 and float(np.dot(v[0], v[1])) > 0
    assert len(rr.scores("freeze my card", ["Freezing a debit card", "Wire fees"])) == 2


def test_missing_model_says_how_to_get_it(tmp_path: Path) -> None:
    with pytest.raises(models.ModelMissing, match="make setup"):
        models.FastEmbedder("sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
                            folder=tmp_path)  # fmt: skip


def test_default_is_the_measured_choice(monkeypatch: pytest.MonkeyPatch) -> None:
    """Settings.retriever defaults to the retriever results/retrieval/choice.json chose."""
    import json

    from teller.config import Settings

    choice = ROOT / "results" / "retrieval" / "choice.json"
    if not choice.exists():
        pytest.skip("make retrieval-eval has not run")
    chosen = json.loads(choice.read_text(encoding="utf-8"))["choice"]
    assert RetrievalConfig.from_config().default == chosen
    monkeypatch.delenv("TELLER_RETRIEVER", raising=False)
    assert Settings().retriever == chosen

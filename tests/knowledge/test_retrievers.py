"""The four retrievers (WP 4.2; contracts section 9; decision 141). A small corpus and stand-in
models: no test calls a paid API. The OpenRouter embedder, the LLM reranker, the committed index and
recorded embeddings have their own tests in test_model_backed.py."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pytest

from teller.knowledge import retrievers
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
    """Keeps the candidates sharing at least one word with the query, most shared first."""

    name = "test-overlap"

    def rank(self, query: str, candidates: Sequence[tuple[str, str]]) -> list[int]:
        q = {w for w in WORD.findall(query.lower()) if len(w) > 2}
        n = [len(q & set(WORD.findall(f"{t} {x}".lower()))) for t, x in candidates]
        return sorted((i for i in range(len(n)) if n[i] > 0), key=lambda i: (-n[i], i))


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
                      hybrid_depth=10, rrf_k=60, rerank_depth=5)  # fmt: skip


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


def test_no_network_at_run_time(monkeypatch: pytest.MonkeyPatch) -> None:
    """Searching reaches no outside service on its own (decision 141 replaced the local models with
    OpenRouter embeddings): BM25 and the in-process retrievers open no connection, and in recorded
    mode the dense embedder talks only to the recorded-reply endpoint, never to OpenRouter."""
    import socket

    from teller.config import Settings
    from teller.knowledge.embeddings import OpenRouterEmbedder

    def refuse(*a: object, **k: object) -> None:
        raise AssertionError("a search opened a network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    for r in all_four():
        r.search("monthly fee on savings", 3)
    recorded = Settings(model_mode="recorded", recorded_url="http://api:8000/recorded")
    e = OpenRouterEmbedder(recorded)
    assert e.url == "http://api:8000/recorded/v1/embeddings"
    assert "openrouter.ai" not in e.url and "Authorization" not in e.headers

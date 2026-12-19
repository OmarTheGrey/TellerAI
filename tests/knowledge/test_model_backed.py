"""The model-backed parts of retrieval (decision 141), with scripted HTTP and model fakes only: the
OpenRouter embedder, its refusal without a key, recorded embeddings through the replay endpoint and
the recording proxy, the committed index, and the LLM reranker. No test calls a paid API."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from pydantic import SecretStr

from teller.config import Settings
from teller.knowledge import ingest
from teller.knowledge.corpus import Document
from teller.knowledge.embeddings import EmbeddingsUnavailable, OpenRouterEmbedder
from teller.knowledge.rerank import LLMReranker, RerankFailed
from teller.knowledge.retrievers import Corpus, RetrievalConfig, build, get_retriever
from teller.llm import Reply
from teller.recorded.keys import request_key
from teller.recorded.store import RecordingSet

DOCS = [
    Document("doc_a_001", "Freezing a debit card", "A frozen debit card can be unfrozen later."),
    Document("doc_b_001", "Wire fees", "SWIFT wires cost $25 and SEPA wires cost $5."),
]
CFG = RetrievalConfig(passage_chars=200, passage_min_chars=20, dense_min_score=0.1)


def live(**kw: Any) -> Settings:
    return Settings(model_mode="live", openrouter_api_key=SecretStr("sk-test"), **kw)


def fake_vector(text: str) -> list[float]:
    v = [0.0] * 8
    v[0 if "freez" in text.lower() or "تجميد" in text else 1] = 1.0
    v[7] = 0.1
    return v


class FakeOpenRouter:
    """Answers the embeddings endpoint like OpenRouter, and remembers each request."""

    def __init__(self, cost: float | None = 0.00000123) -> None:
        self.seen: list[tuple[str, dict[str, str], dict[str, Any]]] = []
        self.cost = cost

    def __call__(self, url: str, headers: dict[str, str], body: dict[str, Any], t: float) -> Any:
        self.seen.append((url, headers, body))
        usage: dict[str, Any] = {"prompt_tokens": 7 * len(body["input"])}
        if self.cost is not None:
            usage["cost"] = self.cost
        return {"object": "list", "model": body["model"], "usage": usage,
                "data": [{"index": i, "embedding": fake_vector(t)}
                         for i, t in enumerate(body["input"])]}  # fmt: skip


def test_embedder_sends_the_configured_model_and_counts_cost() -> None:
    fake = FakeOpenRouter()
    emb = OpenRouterEmbedder(live(), post=fake)
    v = emb.query("freeze my card")
    url, headers, body = fake.seen[0]
    assert url == "https://openrouter.ai/api/v1/embeddings"
    assert headers["Authorization"] == "Bearer sk-test"
    assert body == {"model": "baai/bge-m3", "input": ["freeze my card"], "encoding_format": "float"}
    assert v.shape == (8,) and emb.spent.cost_usd == pytest.approx(0.00000123)
    emb.documents([f"text {i}" for i in range(130)])  # batched by embedding_batch (64)
    assert [len(b["input"]) for _, _, b in fake.seen[1:]] == [64, 64, 2]


def test_cost_falls_back_to_tokens_at_the_listed_price() -> None:
    emb = OpenRouterEmbedder(live(), post=FakeOpenRouter(cost=None))
    emb.query("x")
    assert emb.spent.tokens == 7 and emb.spent.cost_usd == pytest.approx(7 * 0.00000001)


def test_no_key_refuses_clearly() -> None:
    bare = Settings(model_mode="live", openrouter_api_key=None)
    with pytest.raises(EmbeddingsUnavailable, match="OPENROUTER_API_KEY"):
        OpenRouterEmbedder(bare)
    for name in ("dense", "hybrid", "hybrid_rerank"):
        with pytest.raises(EmbeddingsUnavailable):
            get_retriever(name, bare)  # type: ignore[arg-type]
    assert get_retriever("bm25", bare).search("debit card freeze", 3)  # BM25 needs nothing


def test_recorded_embeddings_replay_with_no_key() -> None:
    """A recorded query embedding replays through the replay endpoint; a miss never goes live."""
    from evals.record import make_app, serve

    rec = RecordingSet(Path("/nonexistent/retrieval-test.jsonl.gz"))
    body = {"model": "baai/bge-m3", "input": ["تجميد بطاقة الخصم"], "encoding_format": "float"}
    reply = FakeOpenRouter()("", {}, body, 1.0)
    rec.put(request_key(body), reply, prompt_version="", tools_hash="", profile={}, request=body)
    misses: list[dict[str, Any]] = []
    with serve(make_app(rec, misses=misses)) as url:
        settings = Settings(model_mode="recorded", recorded_url=url, openrouter_api_key=None)
        emb = OpenRouterEmbedder(settings)
        assert emb.url == url + "/v1/embeddings" and "Authorization" not in emb.headers
        assert emb.query("تجميد بطاقة الخصم").tolist()[0] == 1.0
        with pytest.raises(EmbeddingsUnavailable, match="404"):
            emb.query("a query nobody recorded")
    assert len(misses) == 1 and misses[0]["type"] == "recording_miss"


def test_replay_app_serves_embeddings_by_key(tmp_path: Path) -> None:
    from starlette.testclient import TestClient

    from teller.recorded.app import create_app

    rec = RecordingSet(tmp_path / "set.jsonl.gz")
    body = {"model": "baai/bge-m3", "input": ["hello"], "encoding_format": "float"}
    rec.put(request_key(body), {"data": [{"index": 0, "embedding": [1.0]}]}, prompt_version="",
            tools_hash="", profile={}, request=body)  # fmt: skip
    client = TestClient(create_app([rec]))
    assert client.post("/v1/embeddings", json=body).json()["data"][0]["embedding"] == [1.0]
    miss = client.post("/v1/embeddings", json={**body, "input": ["other"]})
    assert miss.status_code == 404 and miss.json()["error"]["type"] == "recording_miss"


def test_recording_proxy_records_embeddings_then_replays(tmp_path: Path) -> None:
    from evals.record import make_app, serve

    rec = RecordingSet(tmp_path / "retrieval.jsonl.gz")
    calls: list[dict[str, Any]] = []

    def upstream(body: dict[str, Any]) -> dict[str, Any]:
        calls.append(body)
        return FakeOpenRouter()("", {}, body, 1.0)

    with serve(make_app(rec, forward_embeddings=upstream)) as url:
        emb = OpenRouterEmbedder(Settings(model_mode="recorded", recorded_url=url))
        emb.query("freeze")
        emb.query("freeze")  # the second is served from the recording
    assert len(calls) == 1
    rec.save()
    again = RecordingSet(tmp_path / "retrieval.jsonl.gz")
    with serve(make_app(again)) as url:  # no forward: replay only
        emb = OpenRouterEmbedder(Settings(model_mode="recorded", recorded_url=url))
        assert emb.query("freeze").tolist()[0] == 1.0
        assert emb.spent.cost_usd == pytest.approx(0.00000123)  # the recorded usage


class FakeEmbedder:
    name = "baai/bge-m3"

    def __init__(self) -> None:
        self.batches: list[int] = []

    def documents(self, texts: Any) -> np.ndarray:
        self.batches.append(len(texts))
        return np.asarray([fake_vector(t) for t in texts], dtype=np.float32)

    def query(self, text: str) -> np.ndarray:
        return np.asarray(fake_vector(text), dtype=np.float32)


def test_index_is_built_once_committed_and_refuses_when_stale(tmp_path: Path) -> None:
    corpus = Corpus(DOCS, lambda d: True, CFG)
    with pytest.raises(ingest.IndexMissing, match="make kb-index"):
        ingest.load_index(corpus, "baai/bge-m3", tmp_path)
    emb = FakeEmbedder()
    out = ingest.build_index(corpus, emb, tmp_path)
    assert out["embedded"] == len(corpus.passages) and emb.batches == [len(corpus.passages)]
    path = ingest.index_path("baai/bge-m3", tmp_path)
    with np.load(path) as z:
        assert z["vectors"].dtype == np.float16
    assert ingest.load_index(corpus, "baai/bge-m3", tmp_path).shape[0] == len(corpus.passages)
    again = ingest.build_index(corpus, emb, tmp_path)  # nothing new: no call
    assert again["embedded"] == 0 and emb.batches == [len(corpus.passages)]
    grown = Corpus([*DOCS, Document("doc_c_001", "New", "A new policy.", "added")],
                   lambda d: True, CFG)  # fmt: skip
    with pytest.raises(ingest.IndexMissing, match="lacks 1 passages"):
        ingest.load_index(grown, "baai/bge-m3", tmp_path)
    assert ingest.build_index(grown, emb, tmp_path)["embedded"] == 1  # only the new passage


def test_estimate_runs_high() -> None:
    corpus = Corpus(DOCS, lambda d: True, CFG)
    e = ingest.estimate(corpus.passages, 0.00000001)
    chars = sum(len(ingest.passage_text(p)) for p in corpus.passages)
    assert e["tokens_estimate"] >= chars / 4 and e["usd_estimate"] > 0


def test_dense_search_with_the_index_and_a_query_embedding(tmp_path: Path) -> None:
    corpus = Corpus(DOCS, lambda d: True, CFG)
    ingest.build_index(corpus, FakeEmbedder(), tmp_path)
    vectors = ingest.load_index(corpus, "baai/bge-m3", tmp_path)
    fake = FakeOpenRouter()
    dense = build("dense", corpus, embedder=OpenRouterEmbedder(live(), post=fake), vectors=vectors)
    assert dense.search("تجميد بطاقة الخصم", 2)[0].doc_id == "doc_a_001"
    assert len(fake.seen) == 1, "a search embeds only its query"


class ScriptedLLM:
    def __init__(self, text: str, cost: float = 0.0004) -> None:
        self.text, self.cost = text, cost
        self.seen: list[tuple[str, list[dict[str, Any]]]] = []

    def complete(self, role: str, messages: list[dict[str, Any]], tools: Any = None,
                 schema: Any = None, **_: Any) -> Reply:  # fmt: skip
        self.seen.append((role, messages))
        parsed = None
        try:
            parsed = schema.model_validate_json(self.text) if schema else None
        except ValueError:
            parsed = None
        return Reply(text=self.text, parsed=parsed, cost_usd=self.cost)


def settings_with_cheap() -> Settings:
    s = live()
    return s.model_copy(update={"models": {**s.models, "cheap": "openrouter/x/cheap"}})


def test_llm_reranker_one_cheap_call_per_query() -> None:
    llm = ScriptedLLM(json.dumps({"ranking": ["c2", "c1", "c2"]}))
    rr = LLMReranker(llm, settings_with_cheap())
    assert rr.rank("q", [("A", "a"), ("B", "b"), ("C", "c")]) == [1, 0]
    role, messages = llm.seen[0]
    assert role == "cheap" and len(llm.seen) == 1
    assert "ranking" in messages[0]["content"] and "c3. C" in messages[1]["content"]
    assert rr.cost_usd == pytest.approx(0.0004)
    assert LLMReranker(ScriptedLLM('{"ranking": []}'), settings_with_cheap()).rank(
        "q", [("A", "a")]) == []  # fmt: skip


def test_llm_reranker_refuses_a_reply_that_is_not_a_ranking() -> None:
    for text in ("the second one", json.dumps({"ranking": ["c9"]})):
        with pytest.raises(RerankFailed):
            LLMReranker(ScriptedLLM(text), settings_with_cheap()).rank("q", [("A", "a")])


def test_hybrid_rerank_keeps_only_what_the_reranker_ranked(tmp_path: Path) -> None:
    corpus = Corpus(DOCS, lambda d: True, CFG)
    ingest.build_index(corpus, FakeEmbedder(), tmp_path)
    vectors = ingest.load_index(corpus, "baai/bge-m3", tmp_path)
    llm = ScriptedLLM(json.dumps({"ranking": ["c1"]}))
    r = build("hybrid_rerank", corpus, embedder=FakeEmbedder(), vectors=vectors,
              reranker=LLMReranker(llm, settings_with_cheap()))  # fmt: skip
    hits = r.search("freeze my debit card", 5)
    assert [h.doc_id for h in hits] == ["doc_a_001"]
    llm.text = '{"ranking": []}'
    assert r.search("freeze my debit card", 5) == []


def test_experiment_cost_per_query_comes_from_usage() -> None:
    from evals.retrieval import run

    corpus = Corpus(DOCS, lambda d: True, CFG)
    emb = OpenRouterEmbedder(live(), post=FakeOpenRouter(cost=0.000002))
    vectors = emb.documents([ingest.passage_text(p) for p in corpus.passages])
    llm = ScriptedLLM(json.dumps({"ranking": ["c1"]}), cost=0.0003)
    r = build("hybrid_rerank", corpus, embedder=emb, vectors=vectors,
              reranker=LLMReranker(llm, settings_with_cheap()))  # fmt: skip
    rows = run.evaluate(r, [{"id": "q", "lang": "en", "text": "freeze", "gold": ["doc_a_001"]}])
    assert rows[0]["cost_usd"] == pytest.approx(0.000302)
    assert run.summarize(rows)["cost_per_1000"]["value"] == pytest.approx(0.302)

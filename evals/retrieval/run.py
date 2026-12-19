"""The retrieval experiment (WP 4.2, 4.3; HANDOFF "Retrieval experiment").

`make retrieval-eval` runs the four retrievers over the 35 test queries and writes, per retriever,
`results/retrieval/<name>.json` in the shape of contracts section 10: recall at 1, 5 and 10, mean
reciprocal rank, 95th-percentile latency and cost per 1,000 queries, each with a 95% interval, and
`n_queries`; plus the same metrics for the Arabic and mixed queries alone, and every query's
ranking. `results/retrieval/choice.json` applies the rule: the cheapest retriever whose recall at 5
is within the interval of the best.

`make retrieval-tune` compares model and parameter choices on the 15 tuning queries only
(`results/retrieval/tuning.json`). The test queries are never used to choose anything.

Definitions (decision 141): a query's answer key may list near-duplicate documents; recall at k is
1 when any key document is in the top k. Intervals resample queries 10,000 times with a fixed seed
and take the 2.5th and 97.5th percentiles. Latency is wall time of one `search` call after a
warm-up. Every model runs locally, so the money cost of a query is zero; compute is reported as
wall-clock seconds of search per 1,000 queries (one process; ONNX Runtime may use several threads)
and breaks ties in cost.
"""

from __future__ import annotations

import json
import os
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from evals.retrieval.build import QUERIES, load

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "results" / "retrieval"
SEED = 300
RESAMPLES = 10_000
K = 10


def per_query(ranked: Sequence[str], gold: Sequence[str]) -> dict[str, float]:
    g = set(gold)
    rank = next((i + 1 for i, d in enumerate(ranked) if d in g), None)
    return {
        "hit_1": float(rank is not None and rank <= 1),
        "hit_5": float(rank is not None and rank <= 5),
        "hit_10": float(rank is not None and rank <= 10),
        "rr": 1.0 / rank if rank else 0.0,
    }


def interval(
    values: Sequence[float], stat: Callable[[np.ndarray], float] = np.mean, seed: int = SEED
) -> tuple[float, float]:
    v = np.asarray(values, dtype=float)
    if len(v) == 0:
        return (0.0, 0.0)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(v), size=(RESAMPLES, len(v)))
    stats = np.array([stat(v[row]) for row in idx]) if stat is not np.mean else v[idx].mean(axis=1)
    return (float(np.percentile(stats, 2.5)), float(np.percentile(stats, 97.5)))


def p95(v: np.ndarray) -> float:
    return float(np.percentile(v, 95))


def metric(
    values: Sequence[float], stat: Callable[[np.ndarray], float] = np.mean
) -> dict[str, Any]:
    v = np.asarray(values, dtype=float)
    lo, hi = interval(v, stat)
    return {"value": round(float(stat(v)) if len(v) else 0.0, 4), "low": round(lo, 4),
            "high": round(hi, 4)}  # fmt: skip


def summarize(rows: list[dict[str, Any]], cost_per_query_usd: float = 0.0) -> dict[str, Any]:
    """The contract's metrics over these rows (one per query)."""
    lat = [r["latency_ms"] for r in rows]
    wall = [r["latency_ms"] for r in rows]  # ms per query = seconds per 1,000 queries
    return {
        "recall_at_1": metric([r["hit_1"] for r in rows]),
        "recall_at_5": metric([r["hit_5"] for r in rows]),
        "recall_at_10": metric([r["hit_10"] for r in rows]),
        "mrr": metric([r["rr"] for r in rows]),
        "latency_p95_ms": metric(lat, p95),
        "cost_per_1000": metric([cost_per_query_usd * 1000 for _ in rows]),
        "compute_seconds_per_1000": metric(wall),
        "n_queries": len(rows),
    }


def evaluate(
    search: Callable[[str, int], list[Any]], queries: list[dict[str, Any]]
) -> list[dict[str, Any]]:  # noqa: E501
    if queries:
        search(queries[0]["text"], K)  # warm-up: model sessions, caches
    rows = []
    for q in queries:
        t0 = time.perf_counter()
        hits = search(q["text"], K)
        ms = (time.perf_counter() - t0) * 1000
        ranked = [h.doc_id for h in hits]
        rows.append({"id": q["id"], "lang": q["lang"], "ranked": ranked, "gold": q["gold"],
                     "latency_ms": round(ms, 3), **per_query(ranked, q["gold"])})  # fmt: skip
    return rows


# The work one search does: dense embeds the query and scans the passages; hybrid does that plus
# BM25; the reranked hybrid does all that plus a cross-encoder pass per candidate. Measured wall
# time for dense and hybrid is within noise of each other, so it can't order them (decision 141).
WORK = {"bm25": 0, "dense": 1, "hybrid": 2, "hybrid_rerank": 3}


def choose(summaries: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """The cheapest retriever whose recall at 5 is within the interval of the best."""

    def quality(n: str) -> tuple[float, float]:
        return (summaries[n]["recall_at_5"]["value"], summaries[n]["mrr"]["value"])

    def cost(n: str) -> tuple[float, int, float]:
        s = summaries[n]
        return (s["cost_per_1000"]["value"], WORK.get(n, len(WORK)),
                s["compute_seconds_per_1000"]["value"])  # fmt: skip

    best = max(summaries, key=quality)
    floor = summaries[best]["recall_at_5"]["low"]
    within = [n for n, s in summaries.items() if s["recall_at_5"]["value"] >= floor]
    cheapest = min(within, key=cost)
    return {
        "rule": "cheapest retriever whose recall_at_5 is within the 95% interval of the best "
        "(cost_per_1000 in dollars; ties broken by the work a search does, each retriever doing "
        "the previous one's work and more: bm25 < dense < hybrid < hybrid_rerank; then by "
        "compute_seconds_per_1000)",
        "best": best,
        "best_recall_at_5_interval": [floor, summaries[best]["recall_at_5"]["high"]],
        "within": sorted(within),
        "choice": cheapest,
    }


def _status() -> dict[str, Any]:
    from evals.retrieval.build import AGREEMENT

    if AGREEMENT.exists():
        report = json.loads(AGREEMENT.read_text(encoding="utf-8"))
        return {"checker": "agreed", "agreed": report.get("agreed"), "short": report.get("short")}
    return {"checker": "not run", "note": "provisional: the query-checker agent has not checked "
            "these queries yet (decision 140)"}  # fmt: skip


def run_eval(names: Sequence[str] = ("bm25", "dense", "hybrid", "hybrid_rerank"),
             out: Path = RESULTS) -> dict[str, Any]:  # fmt: skip
    from teller.knowledge.retrievers import RetrievalConfig, get_retriever

    cfg = RetrievalConfig.from_config()
    test = [q for q in load(QUERIES) if q["split"] == "test"]
    status = _status()
    summaries = {}
    out.mkdir(parents=True, exist_ok=True)
    for name in names:
        r = get_retriever(name)  # type: ignore[arg-type]
        rows = evaluate(r.search, test)
        s = summarize(rows)
        arabic = [row for row in rows if row["lang"] in ("ar", "mixed")]
        body = {"retriever": name, **s, "split": "test", "query_set": status,
                "arabic_or_mixed": summarize(arabic),
                "models": {"dense": cfg.dense_model if name != "bm25" else None,
                           "reranker": cfg.rerank_model if name == "hybrid_rerank" else None},
                "settings": {k: getattr(cfg, k) for k in ("passage_chars", "dense_min_score",
                             "hybrid_depth", "rrf_k", "rerank_depth", "rerank_min_score")},
                "cost_basis": "local models, no paid call: $0 per query",
                "commit": os.environ.get("TELLER_COMMIT", ""), "queries": rows}  # fmt: skip
        (out / f"{name}.json").write_text(json.dumps(body, indent=1, ensure_ascii=False) + "\n",
                                          encoding="utf-8")  # fmt: skip
        summaries[name] = s
        print(f"retrieval-eval: {name}: recall@5 {s['recall_at_5']['value']} "
              f"[{s['recall_at_5']['low']}, {s['recall_at_5']['high']}], mrr {s['mrr']['value']}, "
              f"p95 {s['latency_p95_ms']['value']} ms")  # fmt: skip
    choice = {**choose(summaries), "query_set": status, "n_queries": len(test)}
    (out / "choice.json").write_text(json.dumps(choice, indent=1) + "\n", encoding="utf-8")
    print(f"retrieval-eval: choice {choice['choice']} (best {choice['best']})")
    return choice


# --- tuning on the 15 -------------------------------------------------------------------------


def tune(model_dir: Path, dense_models: Sequence[str], rerank_models: Sequence[str],
         out: Path = RESULTS) -> list[dict[str, Any]]:  # fmt: skip
    """Every combination on the tuning queries only. Writes results/retrieval/tuning.json."""
    from dataclasses import replace

    from teller.knowledge.models import FastEmbedder, FastReranker
    from teller.knowledge.retrievers import RetrievalConfig, build, production_corpus

    tuning = [q for q in load(QUERIES) if q["split"] == "tune"]
    base = RetrievalConfig.from_config()
    table: list[dict[str, Any]] = []

    def record(label: str, settings: dict[str, Any], rows: list[dict[str, Any]]) -> None:
        s = summarize(rows)
        ar = [r for r in rows if r["lang"] in ("ar", "mixed")]
        entry: dict[str, Any] = {"config": label, **settings}
        for key in ("recall_at_1", "recall_at_5", "recall_at_10", "mrr", "latency_p95_ms"):
            entry[key] = s[key]["value"]
        entry["arabic_recall_at_5"] = (
            round(float(np.mean([r["hit_5"] for r in ar])), 4) if ar else None
        )
        entry["misses_at_5"] = [r["id"] for r in rows if not r["hit_5"]]
        table.append(entry)
        print(json.dumps(entry, ensure_ascii=False))

    corpus = production_corpus(base)
    bm25 = build("bm25", corpus)
    record("bm25", {}, evaluate(bm25.search, tuning))
    for dm in dense_models:
        emb = FastEmbedder(dm, model_dir)
        for chars in (600, 900):
            cfg = replace(base, passage_chars=chars, dense_model=dm, dense_min_score=-1.0)
            c = production_corpus(cfg)
            vecs = emb.documents([f"{p.title}\n{p.text}" for p in c.passages])
            dense = build("dense", c, embedder=emb, vectors=vecs)
            record("dense", {"dense_model": dm, "passage_chars": chars},
                   evaluate(dense.search, tuning))  # fmt: skip
            for depth, rrf in ((20, 60), (50, 60), (50, 20)):
                c2 = replace(cfg, hybrid_depth=depth, rrf_k=rrf)
                hc = production_corpus(c2)
                hyb = build("hybrid", hc, embedder=emb, vectors=vecs)
                record("hybrid", {"dense_model": dm, "passage_chars": chars,
                                  "hybrid_depth": depth, "rrf_k": rrf},
                       evaluate(hyb.search, tuning))  # fmt: skip
            for rm in rerank_models:
                rr = FastReranker(rm, model_dir)
                for rdepth in (10, 20):
                    c3 = replace(cfg, hybrid_depth=50, rrf_k=60, rerank_depth=rdepth,
                                 rerank_min_score=float("-inf"))  # fmt: skip
                    rc = production_corpus(c3)
                    rer = build("hybrid_rerank", rc, embedder=emb, reranker=rr, vectors=vecs)
                    record("hybrid_rerank", {"dense_model": dm, "passage_chars": chars,
                                             "rerank_model": rm, "rerank_depth": rdepth},
                           evaluate(rer.search, tuning))  # fmt: skip
    out.mkdir(parents=True, exist_ok=True)
    body = {"split": "tune", "n_queries": len(tuning), "query_set": _status(), "table": table}
    (out / "tuning.json").write_text(json.dumps(body, indent=1, ensure_ascii=False) + "\n",
                                     encoding="utf-8")  # fmt: skip
    return table


# Queries that no policy document answers, for setting the no-match thresholds (review focus 2).
PROBES = ("zzqx vvkw plorb", "what is the weather in Paris tomorrow", "recipe for chocolate cake",
          "who won the football world cup", "ما هي عاصمة فرنسا", "asdf qwerty")  # fmt: skip


def calibrate(out: Path = RESULTS) -> dict[str, Any]:
    """The configured dense and reranker scores of each tuning query's best key document, and the
    top scores for queries nothing answers (results/retrieval/calibration.json). Tuning queries
    and probes only."""
    from dataclasses import replace

    from teller.knowledge import ingest, models
    from teller.knowledge.retrievers import RetrievalConfig, build, production_corpus

    cfg = replace(RetrievalConfig.from_config(), dense_min_score=-1.0,
                  rerank_min_score=float("-inf"))  # fmt: skip
    corpus = production_corpus(cfg)
    emb, rr = models.embedder(cfg.dense_model), models.reranker(cfg.rerank_model)
    vecs = ingest.passage_vectors(corpus, emb)
    dense = build("dense", corpus, embedder=emb, vectors=vecs)
    rerank = build("hybrid_rerank", corpus, embedder=emb, reranker=rr, vectors=vecs)

    def best(search: Callable[[str, int], list[Any]], q: str, gold: Sequence[str]) -> float | None:
        hits = search(q, 50)
        found = [h.score for h in hits if h.doc_id in set(gold)]
        return round(max(found), 4) if found else None

    tuning = [q for q in load(QUERIES) if q["split"] == "tune"]
    rows = [{"id": q["id"], "dense_gold": best(dense.search, q["text"], q["gold"]),
             "rerank_gold": best(rerank.search, q["text"], q["gold"])} for q in tuning]  # fmt: skip
    probes = []
    for p in PROBES:
        d, r = dense.search(p, 1), rerank.search(p, 1)
        probes.append({"query": p, "dense_top": round(d[0].score, 4) if d else None,
                       "rerank_top": round(r[0].score, 4) if r else None})  # fmt: skip
    body = {"models": {"dense": cfg.dense_model, "reranker": cfg.rerank_model},
            "tuning": rows, "probes": probes}  # fmt: skip
    out.mkdir(parents=True, exist_ok=True)
    (out / "calibration.json").write_text(json.dumps(body, indent=1, ensure_ascii=False) + "\n",
                                          encoding="utf-8")  # fmt: skip
    print(json.dumps(body, ensure_ascii=False, indent=1))
    return body


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args[:1] == ["eval"]:
        run_eval(args[1:] or ("bm25", "dense", "hybrid", "hybrid_rerank"))
        return 0
    if args[:1] == ["tune"] and len(args) >= 2:
        dense = [a.split("=", 1)[1] for a in args[2:] if a.startswith("dense=")]
        rerank = [a.split("=", 1)[1] for a in args[2:] if a.startswith("rerank=")]
        tune(Path(args[1]), dense, rerank)
        return 0
    if args == ["calibrate"]:
        calibrate()
        return 0
    print(
        "usage: python -m evals.retrieval.run eval [NAMES] | tune MODEL_DIR dense=M... rerank=M..."
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())

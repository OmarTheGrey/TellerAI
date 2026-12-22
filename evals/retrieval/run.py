"""The retrieval experiment (WP 4.2, 4.3; HANDOFF "Retrieval experiment"; decisions 005 and 141).

`make retrieval-eval` (paid, budget row `retrieval_eval`) runs the four retrievers over the 35 test
queries. Every embedding and rerank request goes through the recording proxy (`evals/record.py`),
which forwards it to OpenRouter and keeps the reply in `simulator/recordings/retrieval.jsonl.gz`;
`make retrieval-replay` reruns the same experiment from that recording with no key and no money
(a request it doesn't hold is a miss, never a live call). Per retriever it writes
`results/retrieval/<name>.json` in the shape of contracts section 10: recall at 1, 5 and 10, mean
reciprocal rank, 95th-percentile latency and cost per 1,000 queries, each with a 95% interval, and
`n_queries`; plus the Arabic and mixed queries alone, and every query's ranking and cost.
`results/retrieval/choice.json` applies the rule: the cheapest retriever whose recall at 5 is within
the interval of the best.

`make retrieval-tune` and `make retrieval-calibrate` (paid, same row and recording) use the 15
tuning queries only, plus six queries nothing answers. The test queries never choose anything.

Definitions: a query's key may list near-duplicate documents; recall at k is 1 when any key document
is in the top k. Intervals resample queries 10,000 times with a fixed seed, 2.5th and 97.5th
percentiles. Cost is what each query's embedding and rerank calls cost by their responses' usage
(OpenRouter's billed `usage.cost`, else tokens at the `pricing.yaml` price); the recording keeps
those responses, so a replay reports the same cost. Latency is the wall time of one `search`; it
means something only in a live run (`latency_basis`), since a replay answers from memory.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import yaml

from evals.retrieval.build import QUERIES, load

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "results" / "retrieval"
LIMITS = ROOT / "src" / "teller" / "limits.yaml"
RECORDING = "retrieval"
ROW = "retrieval_eval"
SEED = 300
RESAMPLES = 10_000
K = 10
NAMES = ("bm25", "dense", "hybrid", "hybrid_rerank")
# Queries that no policy document answers, for the no-match thresholds (review focus 2).
PROBES = ("zzqx vvkw plorb", "what is the weather in Paris tomorrow", "recipe for chocolate cake",
          "who won the football world cup", "ما هي عاصمة فرنسا", "asdf qwerty")  # fmt: skip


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
    values: Sequence[float], stat: Callable[[np.ndarray], float] = np.mean, digits: int = 4
) -> dict[str, Any]:
    v = np.asarray(values, dtype=float)
    lo, hi = interval(v, stat)
    return {"value": round(float(stat(v)) if len(v) else 0.0, digits), "low": round(lo, digits),
            "high": round(hi, digits)}  # fmt: skip


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """The contract's metrics over these rows (one per query)."""
    lat = [r["latency_ms"] for r in rows]
    return {
        "recall_at_1": metric([r["hit_1"] for r in rows]),
        "recall_at_5": metric([r["hit_5"] for r in rows]),
        "recall_at_10": metric([r["hit_10"] for r in rows]),
        "mrr": metric([r["rr"] for r in rows]),
        "latency_p95_ms": metric(lat, p95),
        "cost_per_1000": metric([float(r.get("cost_usd", 0.0)) * 1000 for r in rows], digits=6),
        "compute_seconds_per_1000": metric(lat),  # ms per query = seconds per 1,000 queries
        "n_queries": len(rows),
    }


def spent(retriever: Any) -> float:
    """Dollars the retriever's model calls have cost so far (embeddings plus reranks)."""
    total = 0.0
    seen: set[int] = set()
    for obj in (retriever, getattr(retriever, "hybrid", None)):
        for part in (obj, getattr(obj, "dense", None)):
            emb = getattr(part, "embedder", None)
            if emb is not None and id(emb) not in seen:
                seen.add(id(emb))
                total += float(getattr(getattr(emb, "spent", None), "cost_usd", 0.0))
    rr = getattr(retriever, "reranker", None)
    if rr is not None:
        total += float(getattr(rr, "cost_usd", 0.0))
    return total


def evaluate(retriever: Any, queries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for q in queries:
        before = spent(retriever)
        t0 = time.perf_counter()
        hits = retriever.search(q["text"], K)
        ms = (time.perf_counter() - t0) * 1000
        ranked = [h.doc_id for h in hits]
        rows.append({"id": q["id"], "lang": q["lang"], "ranked": ranked, "gold": q["gold"],
                     "latency_ms": round(ms, 3), "cost_usd": round(spent(retriever) - before, 10),
                     **per_query(ranked, q["gold"])})  # fmt: skip
    return rows


# The work one search does: dense embeds the query and scans the passages; hybrid does that plus
# BM25; the reranked hybrid does all that plus a rerank call. A tie in dollars goes to less work,
# then to measured time (decision 141).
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
        "(cost_per_1000 in dollars from the calls' usage; ties broken by the work a search does: "
        "bm25 < dense < hybrid < hybrid_rerank; then by compute_seconds_per_1000)",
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


# --- model access: live through the recording proxy, or replayed from it ----------------------


def _budget(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(ROOT / "scripts" / "budget.py"), *args],
                          capture_output=True, text=True, check=False)  # fmt: skip


class Refused(RuntimeError):
    pass


@contextmanager
def model_access(mode: str, units: int, needed: bool = True) -> Iterator[Any]:
    """Settings whose model calls go to a local proxy. `live`: the proxy forwards what the
    recording lacks to OpenRouter and keeps it, on a reservation of `units` queries on row
    retrieval_eval, recording the real cost afterwards. `replay`: a miss is an error."""
    from evals.record import (
        make_app,
        openrouter_embeddings_forward,
        openrouter_forward,
        recorded_settings,
        serve,
        set_path,
    )
    from teller.config import Settings
    from teller.recorded.store import RecordingSet

    if not needed:
        yield None
        return
    rec = RecordingSet(set_path(RECORDING))
    misses: list[dict[str, Any]] = []
    if mode == "replay":
        if not rec.entries:
            raise Refused(f"no recording at {set_path(RECORDING)}: run make retrieval-eval (paid)")
        with serve(make_app(rec, misses=misses)) as url:
            yield recorded_settings(url, rec.profile)
        if misses:
            raise Refused(f"{len(misses)} requests are not in the recording; first: {misses[0]}")
        return
    live = Settings(model_mode="live")
    if live.openrouter_api_key is None or not live.model_for("cheap"):
        raise Refused("a live run needs OPENROUTER_API_KEY and TELLER_MODEL_CHEAP")
    r = _budget("reserve", "--row", ROW, "--conversations", str(max(units, 1)))
    print((r.stdout or r.stderr).strip())
    if r.returncode != 0:
        raise Refused(f"the budget refused row {ROW}")
    key = live.openrouter_api_key.get_secret_value()
    profile = {**rec.profile, "models": {**(rec.profile.get("models") or {}),
                                         "cheap": live.model_for("cheap")},
               "fallback_model": live.fallback_model,
               "embedding_model": live.embedding_model}  # fmt: skip
    before = {k: v.get("reply", {}) for k, v in rec.entries.items()}
    chat = openrouter_forward(key, live.openrouter.get("provider"))
    app = make_app(rec, forward=chat, forward_embeddings=openrouter_embeddings_forward(key),
                   profile=profile)  # fmt: skip
    try:
        with serve(app) as url:
            yield recorded_settings(url, profile)
    finally:
        rec.profile = profile
        rec.save()
        new = [e["reply"] for k, e in rec.entries.items() if k not in before]
        usd = sum(_reply_cost(x) for x in new)
        _budget("record", "--row", ROW, "--usd", f"{usd:.8f}", "--conversations",
                str(max(units, 1)), "--note", f"{len(new)} new model calls recorded")  # fmt: skip
        _budget("release", "--row", ROW)
        print(f"retrieval: {len(new)} new calls, ${usd:.6f} by their usage")


def _reply_cost(reply: dict[str, Any]) -> float:
    """OpenRouter's billed cost, else the reply's tokens at the pricing.yaml price."""
    from teller.config import Settings

    usage = reply.get("usage") or {}
    cost = usage.get("cost")
    if isinstance(cost, (int, float)) and cost >= 0:
        return float(cost)
    price = Settings().price("openrouter/" + str(reply.get("model") or ""))
    if price is None:
        return 0.0
    return (
        float(usage.get("prompt_tokens", 0) or 0) * price.input
        + float(usage.get("completion_tokens", 0) or 0) * price.output
    )


# --- the experiment ---------------------------------------------------------------------------


def _retriever(name: str, settings: Any) -> Any:
    from teller.knowledge.retrievers import get_retriever

    return get_retriever(name, settings)  # type: ignore[arg-type]


def probe(mode: str, query: str, k: int = 5) -> dict[str, int]:
    """One query through the four retrievers, k hits each. `live` records its embedding and rerank
    calls in the retrieval recording (row retrieval_eval), so the stack's recorded mode can answer
    it; `replay` checks that the recording does."""
    hits: dict[str, int] = {}
    with model_access(mode, 1) as settings:
        for name in NAMES:
            hits[name] = len(_retriever(name, settings).search(query, k))
    return hits


def run_pages(out: Path = RESULTS) -> dict[str, Any]:
    """What the live agent receives for each test query (decision 218): keyword search's best
    documents, then the pages of a product the query names. No model call. `received` is 1 when any
    key document is among them; `documents` is how many arrive."""
    from teller.knowledge.search import search_policy, with_product_pages

    k = int(yaml.safe_load(LIMITS.read_text(encoding="utf-8"))["search"]["default_k"])
    rows = []
    for q in [q for q in load(QUERIES) if q["split"] == "test"]:
        docs = with_product_pages(q["text"], search_policy(q["text"], k, "bm25"), set())
        ids = [str(d["id"]) for d in docs]
        rows.append({"id": q["id"], "lang": q["lang"], "documents": len(ids),
                     "keyword": float(bool(set(ids[:k]) & set(q["gold"]))),
                     "received": float(bool(set(ids) & set(q["gold"])))})  # fmt: skip
    english = [r for r in rows if r["lang"] == "en"]
    body = {
        "retriever": "bm25 with product pages", "split": "test", "k": k, "n_queries": len(rows),
        "keyword_alone": metric([r["keyword"] for r in rows]),
        "received": metric([r["received"] for r in rows]),
        "documents": metric([float(r["documents"]) for r in rows]),
        "english": {"n_queries": len(english),
                    "keyword_alone": metric([r["keyword"] for r in english]),
                    "received": metric([r["received"] for r in english])},
        "model_mode": "none", "queries": rows,
    }  # fmt: skip
    (out / "product_pages.json").write_text(
        json.dumps(body, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    return body


def run_eval(mode: str, names: Sequence[str] = NAMES, out: Path = RESULTS) -> dict[str, Any]:
    from teller.knowledge.retrievers import RetrievalConfig, get_retriever

    cfg = RetrievalConfig.from_config()
    test = [q for q in load(QUERIES) if q["split"] == "test"]
    status = _status()
    summaries = {}
    out.mkdir(parents=True, exist_ok=True)
    needed = any(n != "bm25" for n in names)
    with model_access(mode, len(test) * 2, needed) as settings:
        for name in names:
            r = get_retriever(name, settings)  # type: ignore[arg-type]
            rows = evaluate(r, test)
            s = summarize(rows)
            arabic = [row for row in rows if row["lang"] in ("ar", "mixed")]
            body = {
                "retriever": name, **s, "split": "test", "query_set": status,
                "arabic_or_mixed": summarize(arabic),
                "models": {"embedding": cfg.embedding_model if name != "bm25" else None,
                           "reranker": (settings.model_for("cheap") if settings is not None
                                        and name == "hybrid_rerank" else None)},
                "settings": {k: getattr(cfg, k) for k in ("passage_chars", "dense_min_score",
                             "hybrid_depth", "rrf_k", "rerank_depth", "rerank_chars")},
                "cost_basis": "the usage OpenRouter reported for each query's embedding and "
                              "rerank calls; bm25 makes none",
                "model_mode": "none" if name == "bm25" else mode,
                "latency_basis": "local" if name == "bm25" else
                                 ("OpenRouter round trips" if mode == "live" else
                                  "replayed from the recording: not a real latency"),
                "commit": os.environ.get("TELLER_COMMIT", ""), "queries": rows,
            }  # fmt: skip
            (out / f"{name}.json").write_text(json.dumps(body, indent=1, ensure_ascii=False)
                                              + "\n", encoding="utf-8")  # fmt: skip
            summaries[name] = s
            print(f"retrieval-eval: {name}: recall@5 {s['recall_at_5']['value']} "
                  f"[{s['recall_at_5']['low']}, {s['recall_at_5']['high']}], mrr "
                  f"{s['mrr']['value']}, ${s['cost_per_1000']['value']} per 1,000")  # fmt: skip
    if set(summaries) != set(NAMES):
        print("retrieval-eval: not all four retrievers ran; no choice written")
        return {}
    choice = {**choose(summaries), "query_set": status, "n_queries": len(test)}
    (out / "choice.json").write_text(json.dumps(choice, indent=1) + "\n", encoding="utf-8")
    print(f"retrieval-eval: choice {choice['choice']} (best {choice['best']}); set limits.yaml "
          "retrieval.default to it and update decision 005")  # fmt: skip
    return choice


def _model_backed(settings: Any, cfg: Any) -> tuple[Any, Any, Any, np.ndarray]:
    """One embedder, reranker and corpus, shared by every configuration tried."""
    from teller.knowledge import ingest
    from teller.knowledge.embeddings import OpenRouterEmbedder
    from teller.knowledge.rerank import LLMReranker
    from teller.knowledge.retrievers import production_corpus
    from teller.llm import LiteLLMClient

    corpus = production_corpus(cfg)
    emb = OpenRouterEmbedder(settings)
    rr = LLMReranker(LiteLLMClient(settings), settings)
    return corpus, emb, rr, ingest.load_index(corpus, emb.name)


def tune(mode: str, out: Path = RESULTS) -> list[dict[str, Any]]:
    """Fusion and rerank settings on the 15 tuning queries (results/retrieval/tuning.json)."""
    from teller.knowledge.retrievers import RetrievalConfig, build

    tuning = [q for q in load(QUERIES) if q["split"] == "tune"]
    base = replace(RetrievalConfig.from_config(), dense_min_score=-1.0)
    table: list[dict[str, Any]] = []
    with model_access(mode, len(tuning) * 4) as settings:
        corpus, emb, rr, vecs = _model_backed(settings, base)
        trials: list[tuple[str, dict[str, Any]]] = [("dense", {})]
        trials += [("hybrid", {"hybrid_depth": d, "rrf_k": k}) for d, k in ((20, 60), (50, 60))]
        trials += [("hybrid_rerank", {"rerank_depth": d}) for d in (5, 10, 20)]
        for name, change in trials:
            corpus.cfg = replace(base, **change)
            r = build(name, corpus, embedder=emb, reranker=rr, vectors=vecs)
            rows = evaluate(r, tuning)
            s = summarize(rows)
            ar = [x for x in rows if x["lang"] in ("ar", "mixed")]
            entry = {"config": name, **change,
                     **{k: s[k]["value"] for k in ("recall_at_1", "recall_at_5", "mrr",
                                                   "cost_per_1000")},
                     "arabic_recall_at_5": round(float(np.mean([x["hit_5"] for x in ar])), 4),
                     "misses_at_5": [x["id"] for x in rows if not x["hit_5"]]}  # fmt: skip
            table.append(entry)
            print(json.dumps(entry, ensure_ascii=False))
    body = {"split": "tune", "n_queries": len(tuning), "query_set": _status(), "mode": mode,
            "table": table}  # fmt: skip
    out.mkdir(parents=True, exist_ok=True)
    (out / "tuning.json").write_text(json.dumps(body, indent=1, ensure_ascii=False) + "\n",
                                     encoding="utf-8")  # fmt: skip
    return table


def calibrate(mode: str, out: Path = RESULTS) -> dict[str, Any]:
    """Key-document cosines and reranker verdicts on the tuning queries against queries nothing
    answers, for `dense_min_score` (results/retrieval/calibration.json)."""
    from teller.knowledge.retrievers import RetrievalConfig, build

    tuning = [q for q in load(QUERIES) if q["split"] == "tune"]
    cfg = replace(RetrievalConfig.from_config(), dense_min_score=-1.0)
    with model_access(mode, (len(tuning) + len(PROBES)) * 2) as settings:
        corpus, emb, rr, vecs = _model_backed(settings, cfg)
        dense = build("dense", corpus, embedder=emb, vectors=vecs)
        rerank = build("hybrid_rerank", corpus, embedder=emb, reranker=rr, vectors=vecs)
        rows = []
        for q in tuning:
            hits = dense.search(q["text"], 50)
            gold = [h.score for h in hits if h.doc_id in set(q["gold"])]
            kept = [h.doc_id for h in rerank.search(q["text"], K)]
            rows.append({"id": q["id"], "dense_gold": round(max(gold), 4) if gold else None,
                         "rerank_kept_gold": bool(set(kept) & set(q["gold"]))})  # fmt: skip
        probes = []
        for p in PROBES:
            d = dense.search(p, 1)
            probes.append({"query": p, "dense_top": round(d[0].score, 4) if d else None,
                           "rerank_kept": len(rerank.search(p, K))})  # fmt: skip
    body = {"embedding_model": emb.name, "reranker": rr.name, "mode": mode, "tuning": rows,
            "probes": probes}  # fmt: skip
    out.mkdir(parents=True, exist_ok=True)
    (out / "calibration.json").write_text(json.dumps(body, indent=1, ensure_ascii=False) + "\n",
                                          encoding="utf-8")  # fmt: skip
    print(json.dumps(body, ensure_ascii=False, indent=1))
    return body


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    try:
        if args[:1] == ["eval"] and len(args) >= 2 and args[1] in ("live", "replay"):
            run_eval(args[1], args[2:] or NAMES)
            return 0
        if args == ["pages"]:
            b = run_pages()
            print(f"retrieval: received {b['received']['value']}, keyword search alone "
                  f"{b['keyword_alone']['value']}")  # fmt: skip
            return 0
        if args == ["tune"] or args == ["tune", "replay"]:
            tune("replay" if args[-1] == "replay" else "live")
            return 0
        if args == ["calibrate"] or args == ["calibrate", "replay"]:
            calibrate("replay" if args[-1] == "replay" else "live")
            return 0
        if args[:1] == ["probe"] and len(args) == 3 and args[1] in ("live", "replay"):
            print(f"retrieval: probe hits {probe(args[1], args[2])}")
            return 0
    except Refused as e:
        print(f"retrieval: refused: {e}")
        return 2
    if args[:1] == ["probe"]:
        print("usage: python -m evals.retrieval.run probe live|replay QUERY")
        return 2
    print("usage: python -m evals.retrieval.run eval live|replay [NAMES] | pages | tune [replay] | "
          "calibrate [replay]")  # fmt: skip
    return 2


if __name__ == "__main__":
    sys.exit(main())

"""The retrieval query set and its independent check (WP 4.1; HANDOFF "Retrieval experiment").

- `evals/retrieval/queries.jsonl`: 50 queries, each with its answer key (`gold`, the documents
  that answer it), its split (15 `tune`, 35 `test`) and its language (`en`, `ar`, `mixed`).
- `evals/retrieval/spares.jsonl`: replacements, used only for a query the checker disagrees with.
- `evals/retrieval/check/queries.jsonl`: what the `query-checker` agent reads: IDs and text only,
  spares included, in a fixed shuffled order. It never sees a key.
- `evals/retrieval/check/answers.jsonl`: what the agent writes: `id`, `doc_ids`, `reason`.

A query is kept when the checker's documents include at least one of its key documents
(decision 140). `agree` swaps a disagreed query for the next agreed spare in the same split slot,
writes `check/agreement.json` and `evals/retrieval/split.csv` (which `make freeze` hashes), and
fails if fewer than 50 agree.

    python -m evals.retrieval.build prepare     (make query-prepare)
    python -m evals.retrieval.build agree       (make query-agree)
"""

from __future__ import annotations

import csv
import json
import random
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "evals" / "retrieval"
QUERIES = HERE / "queries.jsonl"
SPARES = HERE / "spares.jsonl"
CHECK_QUERIES = HERE / "check" / "queries.jsonl"
ANSWERS = HERE / "check" / "answers.jsonl"
AGREEMENT = HERE / "check" / "agreement.json"
SPLIT = HERE / "split.csv"
KB_COPY = ROOT / ".cache" / "kb" / "documents"
SEED = 404


def load(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def dump(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    path.write_text(text, encoding="utf-8")


def check_lines(queries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The checker's input: ID and text, shuffled with a fixed seed so order hints at nothing."""
    rows = [{"id": q["id"], "text": q["text"]} for q in sorted(queries, key=lambda q: q["id"])]
    random.Random(SEED).shuffle(rows)
    return rows


def agrees(query: dict[str, Any], answer: dict[str, Any]) -> bool:
    return bool(set(query["gold"]) & set(answer.get("doc_ids") or []))


def decide(
    queries: list[dict[str, Any]], spares: list[dict[str, Any]], answers: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The kept set and a report. A disagreed query takes the next agreed spare, in its slot."""
    by_id = {a["id"]: a for a in answers}

    def verdict(q: dict[str, Any]) -> bool:
        return q["id"] in by_id and agrees(q, by_id[q["id"]])

    def seen(q: dict[str, Any]) -> dict[str, Any]:
        found = list(by_id.get(q["id"], {}).get("doc_ids") or [])
        return {"agreed": verdict(q), "gold": q["gold"], "checker": found}

    pool = [s for s in spares if verdict(s)]
    final: list[dict[str, Any]] = []
    report: dict[str, Any] = {"queries": {}, "spares": {}, "needed": len(queries)}
    for q in queries:
        entry = seen(q)
        if entry["agreed"]:
            final.append(q)
        elif pool:
            spare = pool.pop(0)
            entry["replaced_by"] = spare["id"]
            final.append({**spare, "split": q["split"]})
        else:
            entry["replaced_by"] = None
        report["queries"][q["id"]] = entry
    for s in spares:
        report["spares"][s["id"]] = seen(s)
    for q in final:
        report["queries"].setdefault(q["id"], {"agreed": True})
    report["agreed"] = len(final)
    report["short"] = len(queries) - len(final)
    return final, report


def export_documents(dest: Path = KB_COPY) -> int:
    """Copy the benchmark's documents to the host-visible cache, where the checker reads them."""
    import shutil

    from evals.catalog import documents_dir

    dest.mkdir(parents=True, exist_ok=True)
    n = 0
    for p in sorted(documents_dir().glob("*.json")):
        shutil.copyfile(p, dest / p.name)
        n += 1
    return n


def prepare() -> int:
    every = load(QUERIES) + load(SPARES)
    dump(CHECK_QUERIES, check_lines(every))
    n = export_documents()
    print(f"query-prepare: {len(every)} queries written to {CHECK_QUERIES.relative_to(ROOT)}; "
          f"{n} documents copied to {KB_COPY.relative_to(ROOT)}")  # fmt: skip
    return 0


def agree() -> int:
    answers = load(ANSWERS)
    if not answers:
        print(f"query-agree: {ANSWERS.relative_to(ROOT)} is missing; run the query-checker first")
        return 2
    final, report = decide(load(QUERIES), load(SPARES), answers)
    AGREEMENT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if report["short"]:
        print(f"query-agree: only {report['agreed']} of {report['needed']} agreed; write more")
        return 1
    dump(QUERIES, final)
    with SPLIT.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["id", "split", "lang"])
        for q in final:
            w.writerow([q["id"], q["split"], q["lang"]])
    print(f"query-agree: {report['agreed']} agreed; split written; now run make freeze")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args == ["prepare"]:
        return prepare()
    if args == ["agree"]:
        return agree()
    print("usage: python -m evals.retrieval.build prepare|agree")
    return 2


if __name__ == "__main__":
    sys.exit(main())

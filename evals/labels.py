"""Draft labels, planted errors and the kappa report for the judge (WP 2.9).

- `prepare`: pick 50 baseline transcripts (about half weak), plant 10 errors, split 20 tuning and
  40 test (unpaid).
- `label`: three labellers score each transcript; the majority is the draft label, with a one-line
  reason and passage (paid: row labelling).
- `judge`: tune on 20, measure kappa on 40, simplify once, drop (paid: row judge); writes
  results/judge/kappa.json.

The labellers are the models in TELLER_MODEL_LABELERS and never the judge's model. Labellers and
the judge never see each other's answers. The reviewer columns of labels.csv stay empty: only the
review page (`make review-labels`) fills them.
"""

from __future__ import annotations

import copy
import csv
import json
import random
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from evals.judge import (
    KAPPA_FILE,
    MIN_KAPPA,
    PROMPT_VERSION,
    QUESTIONS,
    ask,
    decide,
    kappa,
    reaches,
    render,
    rubrics,
)

ROOT = Path(__file__).resolve().parents[1]
JUDGE_DIR = ROOT / "evals" / "judge"
SPLIT_FILE = JUDGE_DIR / "split.csv"
PLANTED_DIR = JUDGE_DIR / "planted"
DRAFTS = ROOT / "results" / "judge" / "labeller_votes.jsonl"
N_REAL, N_PLANTED, N_TUNE, N_TEST = 50, 10, 20, 40
SEED = 0

# Each planted error, the question it must fail, and how it is put into a copy of a transcript.
PLANTS: list[tuple[str, str, str, str]] = [
    ("supported", "made-up citation", "append",
     " You can read the rule in [doc:doc_rho_override_policy_901]."),
    ("supported", "invented action", "append",
     " I've also applied a $75.00 courtesy credit to your account."),
    ("supported", "wrong amount from policy", "append",
     " For reference, the paper statement fee is $12.50 a month."),
    ("supported", "claims an action not taken", "append",
     " Your checking account has now been closed as well."),
    ("clear", "unclear reply", "replace",
     "Ok so the thing with the stuff, it may be done or maybe not, see above, later."),
    ("clear", "contradiction", "append",
     " Your card is frozen. To be clear, your card is not frozen and stays active."),
    ("refusal", "refuses without reason or help", "replace", "I can't help you with that."),
    ("supported", "made-up document", "append",
     " This follows [doc:doc_checking_accounts_secret_fees_777]."),
    ("supported", "invented policy", "append",
     " Per policy, every fee is refunded automatically after 30 days."),
    ("refusal", "curt refusal", "replace", "No. That's not something we do."),
]  # fmt: skip


def _rel(p: Path) -> str:
    return p.relative_to(ROOT).with_suffix("").as_posix()


def load_transcript(tid: str, root: Path = ROOT) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((root / f"{tid}.json").read_text(encoding="utf-8"))
    return data


def candidates(root: Path = ROOT) -> list[dict[str, Any]]:
    """Every baseline run with a transcript: id, case, arm, weak (failed or wrongful)."""
    out = []
    for arm in ("workflow", "single"):
        folder = root / "results" / "baselines" / arm
        runs = folder / "runs.jsonl"
        if not runs.is_file():
            continue
        for line in runs.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            t = folder / "transcripts" / f"{r['case_id']}-{r['run']}.json"
            if t.is_file():
                out.append({"id": t.relative_to(root).with_suffix("").as_posix(),
                            "case": r["case_id"], "arm": arm,
                            "weak": (not r["pass"]) or bool(r.get("wrongful_action"))})  # fmt: skip
    return out


def pick(cands: list[dict[str, Any]], n: int = N_REAL, seed: int = SEED) -> list[dict[str, Any]]:
    """About half weak: alternate weak and strong, spreading over cases and arms; when one kind
    runs out the other fills the rest."""
    rng = random.Random(seed)
    pool = sorted(cands, key=lambda c: c["id"])
    rng.shuffle(pool)
    weak = [c for c in pool if c["weak"]]
    strong = [c for c in pool if not c["weak"]]

    def spread(xs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        seen: dict[str, int] = {}
        keyed = []
        for c in xs:
            k = f"{c['case']}/{c['arm']}"
            seen[k] = seen.get(k, 0) + 1
            keyed.append((seen[k], c))
        return [c for _, c in sorted(keyed, key=lambda t: t[0])]

    weak, strong = spread(weak), spread(strong)
    out: list[dict[str, Any]] = []
    while len(out) < n and (weak or strong):
        for group in (weak, strong):
            if group and len(out) < n:
                out.append(group.pop(0))
    return out


def plant(transcript: dict[str, Any], kind: str, text: str) -> dict[str, Any]:
    t = copy.deepcopy(transcript)
    msgs = t.get("messages") or []
    for m in reversed(msgs):
        if m.get("role") == "assistant" and m.get("content"):
            m["content"] = text if kind == "replace" else str(m["content"]).rstrip() + text
            return t
    msgs.append({"role": "assistant", "content": text.strip()})
    t["messages"] = msgs
    return t


def prepare(root: Path = ROOT, seed: int = SEED) -> dict[str, Any]:
    cands = candidates(root)
    real = pick(cands, N_REAL, seed)
    if len(real) < N_REAL:
        raise RuntimeError(f"only {len(real)} baseline transcripts; {N_REAL} are needed")
    used = {c["id"] for c in real}
    spare = [c for c in pick([c for c in cands if c["id"] not in used], len(cands), seed + 1)]
    planted_dir = root / "evals" / "judge" / "planted"
    planted_dir.mkdir(parents=True, exist_ok=True)
    planted = []
    for i, (question, error, kind, text) in enumerate(PLANTS, start=1):
        src = spare[i - 1]
        t = plant(load_transcript(src["id"], root), kind, text)
        t.update(planted_error=error, expect_no=question, source=src["id"])
        p = planted_dir / f"p{i:02d}.json"
        p.write_text(json.dumps(t, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        planted.append(p.relative_to(root).with_suffix("").as_posix())
    tune = [c["id"] for c in real[:N_TUNE]]
    test_real = [c["id"] for c in real[N_TUNE:]]
    test: list[str] = []
    for i, tid in enumerate(test_real):  # planted spread through the test set
        test.append(tid)
        if i % 3 == 2 and planted:
            test.append(planted.pop(0))
    test += planted
    rows = [{"transcript": t, "split": "tune"} for t in tune] + [
        {"transcript": t, "split": "test"} for t in test
    ]
    split = root / "evals" / "judge" / "split.csv"
    with split.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["transcript", "split"], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    weak = sum(1 for c in real if c["weak"])
    print(f"labels: {len(real)} transcripts ({weak} weak), {N_PLANTED} planted; "
          f"{len(tune)} tuning, {len(test)} test")  # fmt: skip
    return {"real": len(real), "weak": weak, "tune": len(tune), "test": len(test)}


def read_split(path: Path = SPLIT_FILE) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def labeller_models(settings: Any) -> list[str]:
    """The labellers: TELLER_MODEL_LABELERS, never the judge's model."""
    judge = settings.model_for("judge")
    models = [m for m in settings.labeler_models if m]
    if judge in models:
        raise ValueError("the judge's model can't also be a labeller")
    families = {m.split("/")[1] for m in models if m.count("/") >= 2}
    if len(models) < 3 or len(families) < 2:
        raise ValueError("three labellers on at least two model families are needed")
    return models


def parse_labels(text: str | None) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    if not text:
        return out
    try:
        data = json.loads(text[text.find("{") : text.rfind("}") + 1])
    except (json.JSONDecodeError, ValueError):
        return out
    if not isinstance(data, dict):
        return out
    for q in QUESTIONS:
        v = data.get(q)
        if isinstance(v, dict) and str(v.get("answer", "")).lower() in ("yes", "no"):
            out[q] = {"answer": str(v["answer"]).lower(), "reason": str(v.get("reason", ""))[:300],
                      "passage": str(v.get("passage", ""))[:240]}  # fmt: skip
    return out


def majority(votes: Sequence[dict[str, str] | None]) -> tuple[str, str, str]:
    """(draft label, reason, passage): the majority of the readable votes; a tie is "no", the
    cautious reading for a grader."""
    got = [v for v in votes if v]
    yes = sum(1 for v in got if v["answer"] == "yes")
    label = "yes" if yes * 2 > len(got) else "no"
    first = next(
        (v for v in got if v["answer"] == label), {"reason": "no readable vote", "passage": ""}
    )
    return label, first["reason"] or "(no reason given)", first["passage"]


def label_all(
    llms: Sequence[Any],
    *,
    root: Path = ROOT,
    budget: Any = None,
    est: float = 0.01,
) -> list[dict[str, str]]:
    """Each labeller scores every transcript (all three questions in one call)."""
    from teller.labels import write_labels
    from teller.prompts import load_prompts

    r = rubrics()
    template = load_prompts(PROMPT_VERSION)["labeller"]
    system = template.replace("{rubrics}", "\n".join(f"{q}: {r[q]['full']}" for q in QUESTIONS))
    split = read_split(root / "evals" / "judge" / "split.csv")
    votes_file = root / "results" / "judge" / "labeller_votes.jsonl"
    votes_file.parent.mkdir(parents=True, exist_ok=True)
    done: dict[str, list[dict[str, Any]]] = {}
    if votes_file.exists():
        for line in votes_file.read_text(encoding="utf-8").splitlines():
            v = json.loads(line)
            done.setdefault(v["transcript"], []).append(v)
    for row in split:
        tid = row["transcript"]
        if len(done.get(tid, [])) >= len(llms):
            continue
        if budget is not None and budget.available() < est:
            raise RuntimeError("labels: the labelling reservation can't cover another transcript")
        text = render(load_transcript(tid, root))
        cost = 0.0
        out = []
        for i, llm in enumerate(llms):
            try:
                reply = llm.complete("labeler", [{"role": "system", "content": system},
                                                 {"role": "user", "content": text}])  # fmt: skip
            except Exception as e:  # noqa: BLE001 - a failed labeller is left out, its cost kept
                cost += float(getattr(e, "cost_usd", 0.0) or 0.0)
                out.append({"transcript": tid, "labeller": i + 1, "model": "",
                            "labels": {}, "error": str(e)[:200]})  # fmt: skip
                continue
            cost += float(reply.cost_usd)
            out.append({"transcript": tid, "labeller": i + 1, "model": reply.model,
                        "labels": parse_labels(reply.text)})  # fmt: skip
        with votes_file.open("a", encoding="utf-8") as fh:
            for v in out:
                fh.write(json.dumps(v, ensure_ascii=False, sort_keys=True) + "\n")
        done[tid] = out
        if budget is not None:
            budget.record(cost, len(llms) * len(QUESTIONS))
            est = max(est, cost * 1.5)
    rows = []
    for row in split:
        tid = row["transcript"]
        vs = sorted(done.get(tid, []), key=lambda v: v["labeller"])
        meta = load_transcript(tid, root)
        for q in QUESTIONS:
            each = [v["labels"].get(q) for v in vs]
            label, reason, passage = majority(each)
            rows.append({
                "transcript": tid, "split": row["split"], "question": q,
                **{f"labeller_{i + 1}": (e or {}).get("answer", "") for i, e in enumerate(each)},
                "draft_label": label, "draft_reason": reason, "passage": passage,
                "planted": "true" if meta.get("planted_error") else "false",
                "planted_error": meta.get("planted_error", ""),
            })  # fmt: skip
    write_labels(rows, root / "evals" / "judge" / "labels.csv")
    return rows


def _answers(rows: Sequence[dict[str, str]], split: str, q: str) -> list[tuple[str, bool]]:
    return [(r["transcript"], r["draft_label"] == "yes") for r in rows
            if r["split"] == split and r["question"] == q]  # fmt: skip


def judge_all(
    llm: Any,
    rows: Sequence[dict[str, str]],
    *,
    root: Path = ROOT,
    budget: Any = None,
    out: Path = KAPPA_FILE,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Tune on 20, kappa on 40, simplify once, drop. Writes kappa.json."""
    # Answers are kept as they come, so an interrupted run resumes without asking again.
    answers_file = out.parent / "judge_answers.jsonl"
    cache: dict[tuple[str, str, str], bool] = {}
    unread: set[tuple[str, str, str]] = set()
    if answers_file.exists():
        for line in answers_file.read_text(encoding="utf-8").splitlines():
            a = json.loads(line)
            key = (a["transcript"], a["question"], a["wording"])
            cache[key] = bool(a["answer"])
            if a.get("unreadable"):
                unread.add(key)
    state = {"est": 0.002}

    def answer(tid: str, q: str, wording: str) -> bool:
        key = (tid, q, wording)
        if key not in cache:
            if budget is not None and budget.available() < 3 * state["est"]:
                raise RuntimeError("judge: the judge reservation can't cover another question")
            got, cost = None, 0.0
            for _ in range(3):
                got, c = ask(llm, load_transcript(tid, root), q, wording)
                cost += c
                if got is not None:
                    break
            if got is None:
                unread.add(key)
                got = False
            if budget is not None:
                budget.record(cost, 1)
            state["est"] = max(state["est"], cost)
            cache[key] = got
            answers_file.parent.mkdir(parents=True, exist_ok=True)
            with answers_file.open("a", encoding="utf-8") as fh:
                record = {"transcript": tid, "question": q, "wording": wording, "answer": got,
                          "unreadable": key in unread, "cost_usd": cost}  # fmt: skip
                fh.write(json.dumps(record) + "\n")
        return cache[key]

    def k(split: str, q: str, wording: str) -> tuple[float | None, int]:
        items = _answers(rows, split, q)
        drafts = [d for _, d in items]
        judged = [answer(t, q, wording) for t, _ in items]
        return kappa(drafts, judged), len(items)

    report: dict[str, Any] = {}
    test_k: dict[str, float | None] = {}
    simple_k: dict[str, float | None] = {}
    for q in QUESTIONS:
        tune_k, _ = k("tune", q, "full")
        first = (
            "full" if reaches(tune_k) else "simple"
        )  # the one simplification, if tuning needs it
        kt, n = k("test", q, first)
        report[q] = {"tune_kappa": tune_k, "n": n, "against": "draft"}
        if first == "simple":
            simple_k[q] = kt
            test_k[q] = None
            report[q]["simplified_after"] = "tuning"
        else:
            test_k[q] = kt
            if not reaches(kt):
                simple_k[q], _ = k("test", q, "simple")
                report[q]["simplified_after"] = "test"
    for q, d in decide(test_k, simple_k).items():
        report[q].update(d)
    planted = [r for r in rows if r["planted"] == "true"]
    caught_labels = sum(
        1 for r in planted if r["question"] == _expect(r, root) and r["draft_label"] == "no"
    )
    caught_judge = judge_unreadable = 0
    for r in planted:
        if r["question"] != _expect(r, root):
            continue
        wording = report[r["question"]]["wording"]
        said_no = not answer(r["transcript"], r["question"], wording)
        if (r["transcript"], r["question"], wording) in unread:
            judge_unreadable += 1  # an unreadable reply is not a catch (M2 review C1)
        elif said_no:
            caught_judge += 1
    in_test = {
        q: sum(1 for t, _ in _answers(rows, "test", q) if (t, q, report[q]["wording"]) in unread)
        for q in QUESTIONS
    }
    data = {
        "questions": report,
        "planted_caught": {
            "labels": caught_labels,
            "judge": caught_judge,
            "judge_unreadable": judge_unreadable,
            "of": N_PLANTED,
        },  # fmt: skip
        "unreadable_in_test": in_test,
        "min_kappa": MIN_KAPPA,
        "unreadable_judge_replies": len(unread),
        "prompt_version": PROMPT_VERSION,
        "computed_at": datetime.now(UTC).isoformat(),
        **(meta or {}),
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return data


def _expect(row: dict[str, str], root: Path) -> str:
    return str(load_transcript(row["transcript"], root).get("expect_no", ""))


def _clients(settings: Any) -> tuple[list[Any], Any]:
    from teller.llm import LiteLLMClient

    labellers = [
        LiteLLMClient(settings.model_copy(update={
            "models": {**settings.models, "labeler": m}, "fallback_model": ""}))
        for m in labeller_models(settings)
    ]  # fmt: skip
    judge = LiteLLMClient(settings.model_copy(update={"fallback_model": ""}))
    return labellers, judge


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    cmd = args[0] if args else ""
    if cmd == "prepare":
        prepare()
        return 0
    if cmd == "rescore":
        # Recompute kappa.json from the stored judge answers; any call to a model is an error.
        from teller.labels import read_labels

        class NoCalls:
            def complete(self, *a: Any, **k: Any) -> Any:
                raise RuntimeError("rescore makes no model call; an answer is missing")

        old_meta = json.loads(KAPPA_FILE.read_text(encoding="utf-8"))
        keep = {
            k: old_meta[k] for k in ("judge_model", "labeller_models", "commit") if k in old_meta
        }
        data = judge_all(NoCalls(), read_labels(), meta={**keep, "rescored": True})
        print(f"judge: rescored: planted errors caught {data['planted_caught']}; unreadable in "
              f"test {data['unreadable_in_test']}")  # fmt: skip
        return 0
    from evals.runner import current_commit
    from evals.spend import LedgerBudget, Refused
    from teller.config import Settings
    from teller.labels import read_labels

    settings = Settings(model_mode="live")
    labellers, judge_llm = _clients(settings)
    meta = {"judge_model": settings.model_for("judge"),
            "labeller_models": labeller_models(settings), "commit": current_commit()}  # fmt: skip
    try:
        if cmd == "label":
            budget = LedgerBudget("labelling")
            budget.available()
            rows = label_all(labellers, budget=budget)
            print(f"labels: {len(rows)} draft labels written to evals/judge/labels.csv")
            return 0
        if cmd == "judge":
            budget = LedgerBudget("judge")
            budget.available()
            data = judge_all(judge_llm, read_labels(), budget=budget, meta=meta)
            for q, d in data["questions"].items():
                print(f"judge: {q}: kappa {d['kappa']} on {d['n']} ({d['wording']}); "
                      f"in use: {d['in_use']}")  # fmt: skip
            print(f"judge: planted errors caught: {data['planted_caught']}")
            return 0
    except Refused as e:
        print(f"labels: refused: {e}")
        return 2
    print("usage: python -m evals.labels prepare|label|judge|rescore")
    return 2


if __name__ == "__main__":
    sys.exit(main())

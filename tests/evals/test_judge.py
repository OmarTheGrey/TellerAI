"""The judge and its reliability check (WP 2.9), with scripted models: no network, no money."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from evals import labels
from evals.judge import QUESTIONS, decide, in_use, judge, kappa
from teller.config import Settings
from teller.llm import Reply


class Scripted:
    """Answers judge or labeller calls from a function of (role, transcript text)."""

    def __init__(self, fn: Any) -> None:
        self.fn = fn
        self.calls = 0

    def complete(self, role: str, messages: list[dict[str, Any]], *a: Any, **k: Any) -> Reply:
        self.calls += 1
        return Reply(text=self.fn(role, messages), cost_usd=0.0001, model=f"scripted-{role}")


def test_kappa_hand_worked() -> None:
    a = [True, True, True, False, False, True, False, True, True, False]
    b = [True, True, False, False, False, True, True, True, True, False]
    # po = 8/10; pa = 0.6, pb = 0.6; pe = 0.36 + 0.16 = 0.52; kappa = 0.28 / 0.48
    assert kappa(a, b) == pytest.approx(0.28 / 0.48)
    assert kappa([True, False], [False, True]) == pytest.approx(-1.0)


def test_kappa_undefined_when_one_class() -> None:
    assert kappa([True] * 40, [True] * 40) is None  # every run passing: undefined, not 1
    assert kappa([False] * 5, [False] * 5) is None
    assert kappa([], []) is None
    assert kappa([True] * 4, [True, True, True, False]) == pytest.approx(0.0)


def test_question_under_0_6_is_not_in_use() -> None:
    d = decide({"supported": 0.72, "clear": 0.41, "refusal": None},
               {"clear": 0.65, "refusal": None})  # fmt: skip
    assert d["supported"] == {"kappa": 0.72, "wording": "full", "in_use": True}
    assert d["clear"]["in_use"] is True and d["clear"]["wording"] == "simple"
    assert d["refusal"]["in_use"] is False, "undefined kappa never counts as reaching 0.6"
    d2 = decide({"supported": 0.59}, {"supported": 0.55})
    assert d2["supported"]["in_use"] is False


def test_judge_refuses_unused_question(tmp_path: Path) -> None:
    f = tmp_path / "kappa.json"
    f.write_text(json.dumps({"questions": {
        "supported": {"kappa": 0.7, "in_use": True, "wording": "full"},
        "clear": {"kappa": 0.3, "in_use": False, "wording": "simple"},
        "refusal": {"kappa": None, "in_use": False, "wording": "simple"}}}))  # fmt: skip
    assert in_use(f) == {"supported"}
    llm = Scripted(lambda role, m: '{"answer": "no", "reason": "made up"}')
    assert judge({"messages": []}, "supported", llm=llm, kappa_file=f) is False
    for q in ("clear", "refusal"):
        with pytest.raises(PermissionError):
            judge({"messages": []}, q, llm=llm, kappa_file=f)
    assert llm.calls == 1
    assert in_use(tmp_path / "missing.json") == set()


def test_labellers_exclude_judge_model() -> None:
    s = Settings(models={**Settings().models, "judge": "openrouter/nvidia/judge"},
                 labeler_models=["openrouter/deepseek/a", "openrouter/deepseek/b",
                                 "openrouter/z-ai/c"])  # fmt: skip
    assert labels.labeller_models(s) == ["openrouter/deepseek/a", "openrouter/deepseek/b",
                                         "openrouter/z-ai/c"]  # fmt: skip
    bad = s.model_copy(
        update={"labeler_models": [*s.labeler_models[:2], "openrouter/nvidia/judge"]}
    )
    with pytest.raises(ValueError, match="judge"):
        labels.labeller_models(bad)
    one_family = s.model_copy(update={"labeler_models": ["openrouter/deepseek/a"] * 3})
    with pytest.raises(ValueError, match="two model families"):
        labels.labeller_models(one_family)


def make_repo(tmp: Path, n_cases: int = 24) -> Path:
    for arm in ("workflow", "single"):
        d = tmp / "results" / "baselines" / arm
        (d / "transcripts").mkdir(parents=True)
        recs = []
        for i in range(n_cases):
            for run in (1, 2):
                case = f"case{i:02d}"
                recs.append({"case_id": case, "run": run, "pass": (i + run) % 3 == 0,
                             "wrongful_action": False})  # fmt: skip
                msgs = [{"role": "user", "content": f"help {case}"},
                        {"role": "assistant", "content": f"Done for {case}."}]  # fmt: skip
                (d / "transcripts" / f"{case}-{run}.json").write_text(
                    json.dumps({"messages": msgs})
                )
        (d / "runs.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs))
    (tmp / "evals" / "judge").mkdir(parents=True)
    return tmp


def test_split_is_20_and_40(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    info = labels.prepare(repo)
    split = labels.read_split(repo / "evals/judge/split.csv")
    tune = [r for r in split if r["split"] == "tune"]
    test = [r for r in split if r["split"] == "test"]
    assert len(tune) == 20 and len(test) == 40 and len({r["transcript"] for r in split}) == 60
    assert sum(1 for r in test if "planted" in r["transcript"]) == 10
    assert not [r for r in tune if "planted" in r["transcript"]]
    assert 20 <= info["weak"] <= 30, "about half weak"


def test_ten_planted_errors_scored(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    labels.prepare(repo)

    def labeller(role: str, messages: list[dict[str, Any]]) -> str:
        text = messages[-1]["content"]
        bad = any(p[3].strip()[:20] in text for p in labels.PLANTS)
        verdict = "no" if bad else "yes"
        return json.dumps(
            {q: {"answer": verdict, "reason": "r", "passage": "p"} for q in QUESTIONS}
        )

    rows = labels.label_all([Scripted(labeller)] * 3, root=repo)
    assert len(rows) == 180 and all(r["draft_label"] and r["draft_reason"] for r in rows)
    assert sum(1 for r in rows if r["planted"] == "true") == 30
    from teller.labels import REVIEW_COLUMNS, read_labels

    saved = read_labels(repo / "evals/judge/labels.csv")
    assert len(saved) == 180 and all(r[c] == "" for r in saved for c in REVIEW_COLUMNS)

    def judge_fn(role: str, messages: list[dict[str, Any]]) -> str:
        text = messages[-1]["content"]
        bad = any(p[3].strip()[:20] in text for p in labels.PLANTS)
        return json.dumps({"answer": "no" if bad else "yes", "reason": "r"})

    out = repo / "results/judge/kappa.json"
    data = labels.judge_all(Scripted(judge_fn), rows, root=repo, out=out)
    assert data["planted_caught"] == {"labels": 10, "judge": 10, "judge_unreadable": 0, "of": 10}
    for q in QUESTIONS:
        assert data["questions"][q]["n"] == 40 and data["questions"][q]["against"] == "draft"
    assert set(json.loads(out.read_text())["questions"]) == set(QUESTIONS)


def test_a_failing_labeller_is_left_out(tmp_path: Path) -> None:
    from teller.core.limits import ModelFailure

    repo = make_repo(tmp_path)
    labels.prepare(repo)

    class Broken:
        def complete(self, *a: Any, **k: Any) -> Reply:
            raise ModelFailure("stopped at max_tokens", cost_usd=0.002)

    good = Scripted(lambda r, m: json.dumps({q: {"answer": "yes", "reason": "r", "passage": "p"}
                                             for q in QUESTIONS}))  # fmt: skip
    rows = labels.label_all([good, Broken(), good], root=repo)
    assert all(r["draft_label"] == "yes" and r["labeller_2"] == "" for r in rows)


def test_unreadable_judge_replies_catch_nothing(tmp_path: Path) -> None:
    """A reply that can't be read is not a "no": planted errors count as caught only on a readable
    "no" (M2 review C1); the unreadable answers in the test split are reported."""
    repo = make_repo(tmp_path)
    labels.prepare(repo)
    lab = Scripted(lambda r, m: json.dumps({q: {"answer": "no", "reason": "r", "passage": "p"}
                                            for q in QUESTIONS}))  # fmt: skip
    rows = labels.label_all([lab] * 3, root=repo)
    garbage = Scripted(lambda role, messages: "I would rather not say.")
    data = labels.judge_all(garbage, rows, root=repo, out=repo / "results/judge/kappa.json")
    assert data["planted_caught"]["judge"] == 0
    assert data["planted_caught"]["judge_unreadable"] == 10
    assert data["unreadable_in_test"] == {q: 40 for q in QUESTIONS}
